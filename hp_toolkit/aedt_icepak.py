# -*- coding: utf-8 -*-
"""Ansys Icepak Network BC, design-variable parameterization, continuation setup, and FieldSummary adapter.

Layer 1 adapter: encapsulates all AEDT Thermal/Boundary, Analysis Setup,
Design Variable, and Post-Processing APIs behind a narrow semantic interface.
Callers never inspect raw AEDT variable names or monkey-patched PyAEDT attributes.
"""

from __future__ import annotations

import copy
import os
import re
import time
from typing import Any

from hp_toolkit.aedt_cad import create_temp_face_selection, sanitize_var_token
from hp_toolkit.config import log, normalize_mesh_refinement_config
from hp_toolkit.physics import (
    HeatPipe2DResistance,
    HeatPipeResistance,
    compute_2d_network_resistances,
    compute_empirical_resistances,
    compute_network_resistances,
    parse_resistance_value,
    to_kelvin,
)


class BuiltNetwork:
    """Self-contained handle for an unpushed Icepak Network BC and its link resistances.

    Encapsulates pushing, in-place variable updating, and Solve-Only probing
    without exposing raw PyAEDT objects or internal variable naming conventions.
    """

    def __init__(self, hp_name: str, network_obj: Any, link_values: dict[str, float]) -> None:
        self._hp_name = hp_name
        self._network_obj = network_obj
        self._link_values = dict(link_values)

    def link_range(self) -> tuple[int, float, float]:
        """Return ``(count, min_R, max_R)`` for diagnostic logging."""
        vals = list(self._link_values.values())
        return len(vals), min(vals), max(vals)

    def push(
        self,
        ipk,
        meta_kind: str,
        meta_val: float,
        edit_existing: bool = False,
    ) -> bool:
        """Push this network to AEDT parameterized by local ``_hp_*`` design variables."""
        net = self._network_obj
        existing_names = _get_design_variable_names(ipk)

        link_var_map: dict[str, str] = {}
        vars_ok = bool(self._link_values)
        for lname, r_val in self._link_values.items():
            vname = _make_link_var_name(lname)
            if _set_design_variable(ipk, vname, f"{r_val:.6e}cel_per_w", existing_names=existing_names):
                link_var_map[lname] = vname
            else:
                vars_ok = False
                break
        if vars_ok:
            _set_design_variable(
                ipk,
                _meta_var_name(self._hp_name, meta_kind),
                _format_meta_value(meta_kind, meta_val),
                existing_names=existing_names,
            )

        oboundary = getattr(ipk, "oboundary", None)
        assign_fn = getattr(oboundary, "AssignNetworkBoundary", None)
        edit_fn = getattr(oboundary, "EditNetworkBoundary", None)

        if vars_ok and callable(assign_fn) and hasattr(net, "_get_args") and hasattr(net, "_clean_list"):
            try:
                if not net.props.get("Faces", None):
                    net.props["Faces"] = [node.props["FaceID"] for _, node in net.face_nodes.items()]
                if not net.props.get("SchematicData", None):
                    net.props["SchematicData"] = {}
                if net.props.get("Links", None):
                    net.props["Links"] = {ln: lv.props for ln, lv in net.links.items()}
                if net.props.get("Nodes", None):
                    net.props["Nodes"] = {nn: nv.props for nn, nv in net.nodes.items()}
                clean_args = net._clean_list(net._get_args())
                param_args = _substitute_link_vars_in_args(clean_args, link_var_map)

                if edit_existing and callable(edit_fn):
                    try:
                        edit_fn(net.name, param_args)
                        return True
                    except Exception as exc:
                        log(f"  [info] EditNetworkBoundary('{net.name}') failed ({exc}); reassigning network.")
                        delete_boundary_if_exists(ipk, net.name)
                assign_fn(param_args)
                return True
            except Exception as exc:
                log(
                    f"  [info] parameterized AssignNetworkBoundary failed for '{net.name}' ({exc}); "
                    f"using standard create()."
                )

        if edit_existing:
            delete_boundary_if_exists(ipk, net.name)
        net.create()
        return bool(vars_ok and isinstance(getattr(ipk, "_design_vars", None), dict))

    def update(
        self,
        ipk,
        meta_kind: str,
        meta_val: float,
        is_parameterized: bool,
    ) -> tuple[bool, bool]:
        """Update link resistances. Returns ``(now_parameterized, boundary_edited)``."""
        if is_parameterized and self._link_values:
            existing_names = _get_design_variable_names(ipk)
            ok = True
            for lname, r_val in self._link_values.items():
                vname = _make_link_var_name(lname)
                if not _set_design_variable(ipk, vname, f"{r_val:.6e}cel_per_w", existing_names=existing_names):
                    ok = False
                    break
            if ok:
                _set_design_variable(
                    ipk,
                    _meta_var_name(self._hp_name, meta_kind),
                    _format_meta_value(meta_kind, meta_val),
                    existing_names=existing_names,
                )
                return True, False

        now_param = self.push(ipk, meta_kind=meta_kind, meta_val=meta_val, edit_existing=True)
        return now_param, True

    def probe_existing_temperature(
        self,
        ipk,
        fallback_temp_k: float,
    ) -> tuple[bool, float]:
        """Inspect existing AEDT design variables for a temperature-parameterized pipe (1D/2D)."""
        existing_vars = _get_design_variables(ipk)
        expected_vars = [_make_link_var_name(ln) for ln in self._link_values]
        is_param = bool(existing_vars and expected_vars and all(v in existing_vars for v in expected_vars))

        recovered_t = fallback_temp_k
        raw_meta_t = existing_vars.get(_meta_var_name(self._hp_name, "temperature"))
        if raw_meta_t:
            try:
                recovered_t = to_kelvin(raw_meta_t)
            except Exception:
                pass
        return is_param, recovered_t

    def probe_existing_empirical(
        self,
        ipk,
        fallback_r: float,
        fallback_ef: float | None,
        has_evap_split: bool,
    ) -> tuple[bool, float, float | None]:
        """Inspect existing AEDT design variables for an empirical pipe in Solve-Only mode."""
        existing_vars = _get_design_variables(ipk)
        expected_vars = [_make_link_var_name(ln) for ln in self._link_values]
        is_param = bool(existing_vars and expected_vars and all(v in existing_vars for v in expected_vars))

        meta_r = parse_resistance_value(existing_vars.get(_meta_var_name(self._hp_name, "resistance")))
        g_e = 0.0
        g_c = 0.0
        if is_param:
            for ln in self._link_values:
                rv = parse_resistance_value(existing_vars.get(_make_link_var_name(ln)))
                if rv is not None and rv > 0.0:
                    if "CoreEvap" in ln:
                        g_e += 1.0 / rv
                    elif "CoreCond" in ln:
                        g_c += 1.0 / rv

        if meta_r is not None:
            recovered_r = meta_r
        elif g_e > 0.0 and g_c > 0.0:
            recovered_r = (1.0 / g_e) + (1.0 / g_c)
        else:
            recovered_r = fallback_r

        if has_evap_split:
            if g_e > 0.0 and g_c > 0.0:
                r_e_rec = 1.0 / g_e
                r_c_rec = 1.0 / g_c
                recovered_ef: float | None = r_e_rec / (r_e_rec + r_c_rec)
            else:
                recovered_ef = fallback_ef
        else:
            recovered_ef = None

        return is_param, recovered_r, recovered_ef


# ---------------------------------------------------------------------------
# Design-variable & boundary native AEDT helpers (internal)
# ---------------------------------------------------------------------------


def _make_link_var_name(link_name: str) -> str:
    return f"_hp_{sanitize_var_token(link_name)}"


def _meta_var_name(hp_name: str, meta_kind: str) -> str:
    prefix = "_hp_meta_R_" if meta_kind == "resistance" else "_hp_meta_T_"
    return f"{prefix}{sanitize_var_token(hp_name)}"


def _format_meta_value(meta_kind: str, meta_val: float) -> str:
    if meta_kind == "resistance":
        return f"{meta_val:.6e}cel_per_w"
    return f"{meta_val:.6f}kel"


def _get_design_variable_names(ipk) -> set[str]:
    """Return existing local design variable names via a single ``GetVariables()`` call."""
    odesign = getattr(ipk, "odesign", None)
    get_vars = getattr(odesign, "GetVariables", None)
    if callable(get_vars):
        try:
            return {str(n) for n in (get_vars() or []) if n}
        except Exception:
            pass
    mock_vars = getattr(ipk, "_design_vars", None)
    if isinstance(mock_vars, dict):
        return {str(k) for k in mock_vars}
    return set()


def _get_design_variables(ipk) -> dict[str, str]:
    """Return local design variables ``{name: value_str}`` via native AEDT API."""
    odesign = getattr(ipk, "odesign", None)
    get_vars = getattr(odesign, "GetVariables", None)
    get_val = getattr(odesign, "GetVariableValue", None)
    if callable(get_vars) and callable(get_val):
        try:
            names = list(get_vars() or [])
            return {str(n): str(get_val(n)) for n in names if n}
        except Exception:
            pass
    mock_vars = getattr(ipk, "_design_vars", None)
    if isinstance(mock_vars, dict):
        return {str(k): str(v) for k, v in mock_vars.items()}
    return {}


def _set_design_variable(
    ipk,
    name: str,
    value: str,
    existing_names: set[str] | None = None,
) -> bool:
    """Create or update a local design variable on ``ipk`` without touching ``.aedt`` on disk."""
    odesign = getattr(ipk, "odesign", None)
    known = existing_names if existing_names is not None else _get_design_variable_names(ipk)

    if name in known:
        set_val = getattr(odesign, "SetVariableValue", None)
        if callable(set_val):
            try:
                set_val(name, str(value))
                known.add(name)
                return True
            except Exception:
                pass

    if hasattr(ipk, "__setitem__"):
        try:
            ipk[name] = str(value)
            known.add(name)
            return True
        except Exception:
            pass

    set_val = getattr(odesign, "SetVariableValue", None)
    if callable(set_val):
        try:
            set_val(name, str(value))
            known.add(name)
            return True
        except Exception:
            pass

    mock_vars = getattr(ipk, "_design_vars", None)
    if isinstance(mock_vars, dict):
        mock_vars[name] = str(value)
        known.add(name)
        return True
    return False


def _dict_to_aedt_arg(d: dict, arg_out: list) -> None:
    """Convert a nested Python dict into an AEDT native structured argument list."""
    for k, v in d.items():
        if "_pyaedt" in str(k):
            continue
        if isinstance(v, dict):
            sub = ["NAME:" + str(k)]
            _dict_to_aedt_arg(v, sub)
            arg_out.append(sub)
        elif v is None:
            arg_out.append(["NAME:" + str(k)])
        elif isinstance(v, list) and len(v) > 0 and isinstance(v[0], dict):
            for el in v:
                sub = ["NAME:" + str(k)]
                _dict_to_aedt_arg(el, sub)
                arg_out.append(sub)
        else:
            arg_out.append(str(k) + ":=")
            arg_out.append(v)


def _substitute_link_vars_in_args(args: list, link_var_map: dict[str, str]) -> list:
    """Replace numeric R-link values inside ``NAME:Links`` with design variable names."""
    out = []
    for item in args:
        if isinstance(item, list) and len(item) >= 1 and item[0] == "NAME:Links":
            new_links = ["NAME:Links"]
            idx = 1
            while idx < len(item):
                key = item[idx]
                if isinstance(key, str) and key.endswith(":=") and (idx + 1) < len(item):
                    lname = key[:-2]
                    val = item[idx + 1]
                    if lname in link_var_map and isinstance(val, list) and len(val) >= 5:
                        val_copy = list(val)
                        val_copy[4] = link_var_map[lname]
                        new_links.append(key)
                        new_links.append(val_copy)
                    else:
                        new_links.append(key)
                        new_links.append(val)
                    idx += 2
                else:
                    new_links.append(key)
                    idx += 1
            out.append(new_links)
        elif isinstance(item, list):
            out.append(_substitute_link_vars_in_args(item, link_var_map))
        else:
            out.append(item)
    return out


# ---------------------------------------------------------------------------
# Public boundary, setup & semaphore management
# ---------------------------------------------------------------------------


def warn_if_stale_asol_semaphore(ipk) -> None:
    """Log a warning if an orphaned ``.<design>.asol_priv.semaphore`` lock exists."""
    try:
        if getattr(ipk, "are_there_simulations_running", False):
            return
        res_dir = getattr(ipk, "results_directory", None)
        des_name = getattr(ipk, "design_name", None)
        if not res_dir or not des_name:
            return
        sem_path = os.path.join(str(res_dir), f".{des_name}.asol_priv.semaphore")
        if os.path.exists(sem_path):
            log(
                f"[warn] detected stale AEDT lock file: {sem_path} — "
                f"if AEDT warns about '{des_name}.asol_priv', close any hung solver process "
                f"and delete this .semaphore file."
            )
    except Exception:
        pass


def _get_existing_design_child(ipk, folder: str):
    """Return OO child object ``folder`` on ``ipk.odesign`` only if it actually exists.

    Avoids blind ``GetChildObject`` probes on nonexistent folders (e.g. ``'Boundaries'``
    in Icepak, which only has ``'Thermal'``), keeping the AEDT Message Manager free of
    ``Script macro error`` entries.
    """
    odesign = getattr(ipk, "odesign", None)
    get_oo_obj = getattr(ipk, "get_oo_object", None)
    get_oo_nm = getattr(ipk, "get_oo_name", None)
    if not (callable(get_oo_obj) and callable(get_oo_nm) and odesign is not None):
        return None
    try:
        children = list(get_oo_nm(odesign) or [])
        if folder not in children:
            return None
        return get_oo_obj(odesign, folder)
    except Exception:
        return None


def boundary_exists(ipk, name: str) -> bool:
    """Return True if a boundary named ``name`` exists in the active design."""
    if not name:
        return False
    oboundary = getattr(ipk, "oboundary", None)
    get_oo_nm = getattr(ipk, "get_oo_name", None)

    if callable(get_oo_nm):
        for folder in ("Thermal", "Boundaries"):
            folder_obj = _get_existing_design_child(ipk, folder)
            if folder_obj is None:
                continue
            try:
                if name in (get_oo_nm(folder_obj) or []):
                    return True
            except Exception:
                pass

    if oboundary is not None:
        get_b = getattr(oboundary, "GetBoundaries", None)
        if callable(get_b):
            try:
                raw_b = list(get_b() or [])
                if name in raw_b[::2] or name in raw_b:
                    return True
            except Exception:
                pass
    return False


def delete_boundary_if_exists(ipk, name: str) -> bool:
    """Delete any boundary named ``name`` via native AEDT API without touching ``ipk.boundaries``."""
    if not name:
        return False

    removed = False
    oboundary = getattr(ipk, "oboundary", None)
    if boundary_exists(ipk, name) and oboundary is not None:
        try:
            oboundary.DeleteBoundaries([name])
            removed = True
        except Exception as exc:
            log(f"[warn] could not delete old network '{name}': {exc}")

    cached_bounds = getattr(ipk, "_boundaries", None)
    if isinstance(cached_bounds, dict):
        cached_bounds.pop(name, None)
    raw_ddict = getattr(ipk, "_design_dictionary", None)
    if isinstance(raw_ddict, dict):
        bdict = raw_ddict.get("BoundarySetup", {}).get("Boundaries")
        if isinstance(bdict, dict):
            bdict.pop(name, None)
    return removed


def delete_setup_if_exists(ipk, setup_name: str) -> bool:
    """Delete an analysis setup by name via native ``oanalysis.DeleteSetups``."""
    if not setup_name:
        return False
    oanalysis = getattr(ipk, "oanalysis", None)
    existing = list(getattr(ipk, "setup_names", None) or [])
    if setup_name not in existing:
        return False
    del_fn = getattr(oanalysis, "DeleteSetups", None)
    if callable(del_fn):
        try:
            del_fn([setup_name])
            cached = getattr(ipk, "_setups", None)
            if isinstance(cached, list):
                ipk._setups = [s for s in cached if getattr(s, "name", None) != setup_name]
            return True
        except Exception as exc:
            log(f"[warn] could not delete helper setup '{setup_name}': {exc}")
            return False
    return False


def _parse_variation_string(var_str: str) -> dict[str, str]:
    """Parse an AEDT variation string like ``\"a='1' b='2'\"`` into a dict."""
    return dict(re.findall(r"(\S+?)='([^']*)'", str(var_str or "")))


def snapshot_nominal_variation(ipk) -> dict[str, str]:
    """Capture the exact nominal design-variable dict used by AEDT SolutionManager."""
    odesign = getattr(ipk, "odesign", None)
    get_nom = getattr(odesign, "GetNominalVariation", None)
    if callable(get_nom):
        try:
            nom_str = str(get_nom() or "")
            parsed = _parse_variation_string(nom_str)
            if parsed:
                return parsed
        except Exception:
            pass
    return _get_design_variables(ipk)


def get_solved_setup_variations(ipk, setup: str) -> list[dict[str, str]]:
    """Return all valid already-solved variations for ``setup`` via ``osolution.GetAvailableVariations``.

    Returns ``[]`` if ``setup`` has no solved variations or the API is unavailable.
    """
    osolution = getattr(ipk, "osolution", None)
    get_avail = getattr(osolution, "GetAvailableVariations", None)
    if not callable(get_avail):
        return []
    setup_sweep = _resolve_setup_sweep(ipk, setup)
    try:
        raw = list(get_avail(setup_sweep) or [])
    except Exception:
        return []
    return [_parse_variation_string(str(v)) for v in raw]


def _resolve_setup_sweep(ipk, setup: str) -> str:
    """Convert setup name like ``'Setup1'`` into ``'Setup1 : SteadyState'``."""
    if ":" in setup:
        return setup
    try:
        for sweep in getattr(ipk, "existing_analysis_sweeps", None) or []:
            if sweep == setup or sweep.startswith(f"{setup} :"):
                return sweep
    except Exception as exc:
        log(f"  [warn] could not query existing_analysis_sweeps for '{setup}' ({exc}); using default sweep.")
    try:
        sol_type = getattr(ipk, "solution_type", None) or "SteadyState"
    except Exception:
        sol_type = "SteadyState"
    return f"{setup} : {sol_type}"


_INT_CONVERGENCE_KEYS = frozenset({"Convergence Criteria - Max Iterations"})


def _coerce_convergence_criterion(full_name: str, val: Any) -> Any:
    """Coerce an AEDT convergence criterion to the type expected by ``EditSetup``."""
    if full_name in _INT_CONVERGENCE_KEYS:
        if isinstance(val, bool):
            log(f"  [warn] ignoring invalid integer criterion '{full_name}': {val!r}")
            return None
        try:
            parsed = int(float(str(val).strip()))
        except (TypeError, ValueError):
            log(f"  [warn] ignoring invalid integer criterion '{full_name}': {val!r}")
            return None
        if parsed <= 0:
            log(f"  [warn] ignoring non-positive criterion '{full_name}': {parsed}")
            return None
        return parsed
    return str(val).strip()


def prepare_continuation_setup(
    ipk,
    base_setup_name: str,
    iter_setup_name: str,
    baseline_params: dict[str, str],
    frozen_flow: bool,
    setup_convergence: dict | None = None,
) -> tuple[bool, bool]:
    """Create and configure ``iter_setup_name`` cloned from ``base_setup_name``.

    ``setup_convergence`` follows ``convergence.iter_setup_convergence`` from the
    config: ``copy_from_base`` decides whether solver convergence criteria are
    copied from the base setup (default), and ``criteria`` maps short names
    (``Max Iterations``, ``Flow``, ``Energy``, ...) to values that override the
    copied set. With ``copy_from_base: false`` the given criteria are applied as
    constants while non-convergence settings are still synced from the base setup.
    """
    oanalysis = getattr(ipk, "oanalysis", None)
    if oanalysis is None:
        return False, False

    copy_fn = getattr(oanalysis, "CopySetup", None)
    paste_fn = getattr(oanalysis, "PasteSetup", None)
    rename_fn = getattr(oanalysis, "RenameSetup", None)
    edit_fn = getattr(oanalysis, "EditSetup", None)
    if not callable(edit_fn):
        return False, False

    try:
        delete_setup_if_exists(ipk, iter_setup_name)

        if callable(copy_fn) and callable(paste_fn):
            copy_fn(base_setup_name)
            pasted_name = paste_fn()
            if pasted_name and pasted_name != iter_setup_name and callable(rename_fn):
                rename_fn(pasted_name, iter_setup_name)
        else:
            create_fn = getattr(ipk, "create_setup", None)
            if callable(create_fn):
                create_fn(name=iter_setup_name)
            else:
                return False, False

        props_dict: dict = {}
        try:
            from ansys.aedt.core.modules.setup_templates import SteadyTemperatureAndFlow

            props_dict = copy.deepcopy(SteadyTemperatureAndFlow)
        except Exception:
            props_dict = {
                "Enabled": True,
                "Include Temperature": True,
                "Include Flow": True,
                "Frozen Flow Simulation": False,
            }

        # Strip template convergence defaults immediately so they never overwrite
        # the pasted base setup's actual residuals or Max Iterations.
        for key in list(props_dict):
            if str(key).startswith("Convergence Criteria"):
                props_dict.pop(key)

        base_conv_values: dict[str, Any] = {}
        get_setup_fn = getattr(ipk, "get_setup", None)
        if callable(get_setup_fn):
            try:
                base_obj = get_setup_fn(base_setup_name)
                raw_props = getattr(base_obj, "props", None)
                if raw_props:
                    for key, val in copy.deepcopy(dict(raw_props)).items():
                        key_s = str(key)
                        if key_s.startswith("Convergence Criteria"):
                            if val is not None and str(val).strip() != "":
                                base_conv_values[key_s] = val
                        else:
                            props_dict[key] = val
            except Exception:
                pass

        # ---- Solver convergence criteria for the iteration setup ----
        # Resolution order:
        #   1. Non-convergence OO properties of base_setup_name are ALWAYS synced
        #      into props_dict so turbulence, gravity, radiation, relaxation, etc.
        #      are never reset to template defaults.
        #   2. copy_from_base (default): read every "Convergence Criteria - *"
        #      from base_setup_name (OO API with base_obj.props as fallback).
        #   3. Non-empty overrides from convergence.iter_setup_convergence.criteria
        #      win; Max Iterations is coerced to int as expected by AEDT EditSetup.
        #   4. If copy_from_base is false and no overrides are set, fall back to
        #      copying from the base setup.
        conv_cfg = dict(setup_convergence or {})
        conv_overrides: dict[str, Any] = {}
        for key, val in (conv_cfg.get("criteria") or {}).items():
            if val is not None and str(val).strip() != "":
                conv_overrides[str(key)] = val
        copy_from_base = bool(conv_cfg.get("copy_from_base", True))
        if not copy_from_base and not conv_overrides:
            copy_from_base = True

        get_oo_props = getattr(ipk, "get_oo_properties", None)
        get_oo_val = getattr(ipk, "get_oo_property_value", None)
        if callable(get_oo_props) and callable(get_oo_val):
            try:
                an_oo = _get_existing_design_child(ipk, "Analysis")
                if an_oo is not None:
                    oo_prop_names = list(get_oo_props(an_oo, base_setup_name) or [])
                    for pname in oo_prop_names:
                        pname_s = str(pname)
                        if pname_s.startswith("Convergence Criteria"):
                            if copy_from_base:
                                val = get_oo_val(an_oo, base_setup_name, pname)
                                if val is not None and str(val).strip() != "":
                                    base_conv_values[pname_s] = val
                        elif pname_s in props_dict:
                            val = get_oo_val(an_oo, base_setup_name, pname)
                            if val is not None:
                                props_dict[pname_s] = val
            except Exception:
                pass

        if copy_from_base:
            for full_name, val in base_conv_values.items():
                coerced = _coerce_convergence_criterion(full_name, val)
                if coerced is not None:
                    props_dict[full_name] = coerced
        for key, val in conv_overrides.items():
            full_name = key if key.startswith("Convergence Criteria") else f"Convergence Criteria - {key}"
            coerced = _coerce_convergence_criterion(full_name, val)
            if coerced is not None:
                props_dict[full_name] = coerced

        for strip_key in ("ID", "SetupType", "Name", "NextUniqueID", "MoveBackwards"):
            props_dict.pop(strip_key, None)

        has_flow = bool(props_dict.get("Include Flow", True))
        effective_frozen = bool(frozen_flow and has_flow)
        if frozen_flow and not has_flow:
            log(
                f"  [info] '{base_setup_name}' has 'Include Flow' disabled (conduction-only); "
                f"skipping Frozen Flow flag and using thermal warm-start only."
            )

        base_sweep = _resolve_setup_sweep(ipk, base_setup_name)
        props_dict["PathRelativeTo"] = "TargetProject"
        props_dict["RestartSoln"] = {
            "Project": "This Project*",
            "Design": str(getattr(ipk, "design_name", "") or ""),
            "Soln": base_sweep,
            "Params": {str(k): str(v) for k, v in (baseline_params or {}).items()},
            "ForceSourceToSolve": False,
            "PreservePartnerSoln": True,
        }
        if has_flow:
            props_dict["Frozen Flow Simulation"] = effective_frozen
        else:
            props_dict.pop("Frozen Flow Simulation", None)

        arg: list = ["NAME:" + iter_setup_name]
        _dict_to_aedt_arg(props_dict, arg)
        edit_fn(iter_setup_name, arg)
        return True, effective_frozen
    except Exception as exc:
        log(f"  [warn] could not configure continuation setup '{iter_setup_name}': {exc}")
        delete_setup_if_exists(ipk, iter_setup_name)
        return False, False


# ---------------------------------------------------------------------------
# Network BC construction, push, in-place variable update & Solve-Only probing
# ---------------------------------------------------------------------------


def build_1d_network(
    ipk,
    hp_name: str,
    sec_areas: dict[str, dict[int, float]],
    res: HeatPipeResistance,
    t_eval: float,
) -> BuiltNetwork:
    """Build an unpushed 1D single-vapor-node Network BC with optional axial links."""
    nr = compute_network_resistances(res, sec_areas, t_eval)
    sections = nr["sections"]
    net = ipk.create_network_object(name=hp_name, props={"Nodes": {}, "Links": {}})

    for sec in sections:
        for fid in nr["radial"][sec]["face_links"]:
            net.add_face_node(fid, name=f"{hp_name}_{sec}Face_f{fid}", thermal_resistance="NoResistance")

    for sec in sections:
        net.add_internal_node(f"{hp_name}_Wall{sec}", power="0W")
        net.add_internal_node(f"{hp_name}_Wick{sec}", power="0W")
    vapor_node = f"{hp_name}_Vapor"
    net.add_internal_node(vapor_node, power="0W")

    link_values: dict[str, float] = {}
    for sec in sections:
        rad = nr["radial"][sec]
        for fid, r_link in rad["face_links"].items():
            lname = f"{hp_name}_R_Face{fid}_Wall{sec}"
            net.add_link(
                f"{hp_name}_{sec}Face_f{fid}",
                f"{hp_name}_Wall{sec}",
                f"{r_link:.6e}cel_per_w",
                name=lname,
            )
            link_values[lname] = float(r_link)
        lname_wk = f"{hp_name}_R_Wall_Wick_{sec}"
        net.add_link(
            f"{hp_name}_Wall{sec}",
            f"{hp_name}_Wick{sec}",
            f"{rad['r_wall_to_wick']:.6e}cel_per_w",
            name=lname_wk,
        )
        link_values[lname_wk] = float(rad["r_wall_to_wick"])
        lname_kv = f"{hp_name}_R_Wick_Vapor_{sec}"
        net.add_link(
            f"{hp_name}_Wick{sec}",
            vapor_node,
            f"{rad['r_wick_to_vapor']:.6e}cel_per_w",
            name=lname_kv,
        )
        link_values[lname_kv] = float(rad["r_wick_to_vapor"])

    if nr["include_axial"]:
        for idx, (s1, s2) in enumerate(zip(sections, sections[1:])):
            lname_wa = f"{hp_name}_R_Wall_{s1}_{s2}"
            net.add_link(
                f"{hp_name}_Wall{s1}",
                f"{hp_name}_Wall{s2}",
                f"{nr['axial']['wall'][idx]:.6e}cel_per_w",
                name=lname_wa,
            )
            link_values[lname_wa] = float(nr["axial"]["wall"][idx])
            lname_ka = f"{hp_name}_R_Wick_{s1}_{s2}"
            net.add_link(
                f"{hp_name}_Wick{s1}",
                f"{hp_name}_Wick{s2}",
                f"{nr['axial']['wick'][idx]:.6e}cel_per_w",
                name=lname_ka,
            )
            link_values[lname_ka] = float(nr["axial"]["wick"][idx])

    return BuiltNetwork(hp_name, net, link_values)


def build_empirical_network(
    ipk,
    hp_name: str,
    sec_areas: dict[str, dict[int, float]],
    r_tot: float,
    evap_frac: float | None = None,
) -> BuiltNetwork:
    """Build an unpushed empirical star Network BC (``Evap <-> Core <-> Cond`` + optional ``Adiab``)."""
    er = compute_empirical_resistances(r_tot, sec_areas, evap_frac=evap_frac)
    net = ipk.create_network_object(name=hp_name, props={"Nodes": {}, "Links": {}})

    for fid in er["evap_links"]:
        net.add_face_node(fid, name=f"{hp_name}_EvapFace_f{fid}", thermal_resistance="NoResistance")
    for fid in er["adiab_links"]:
        net.add_face_node(fid, name=f"{hp_name}_AdiabFace_f{fid}", thermal_resistance="NoResistance")
    for fid in er["cond_links"]:
        net.add_face_node(fid, name=f"{hp_name}_CondFace_f{fid}", thermal_resistance="NoResistance")

    core_node = f"{hp_name}_Core"
    net.add_internal_node(core_node, power="0W")

    link_values: dict[str, float] = {}
    for fid, r_link in er["evap_links"].items():
        lname = f"{hp_name}_R_Face{fid}_CoreEvap"
        net.add_link(f"{hp_name}_EvapFace_f{fid}", core_node, f"{r_link:.6e}cel_per_w", name=lname)
        link_values[lname] = float(r_link)
    for fid, r_link in er["adiab_links"].items():
        lname = f"{hp_name}_R_Face{fid}_CoreAdiab"
        net.add_link(f"{hp_name}_AdiabFace_f{fid}", core_node, f"{r_link:.6e}cel_per_w", name=lname)
        link_values[lname] = float(r_link)
    for fid, r_link in er["cond_links"].items():
        lname = f"{hp_name}_R_Face{fid}_CoreCond"
        net.add_link(f"{hp_name}_CondFace_f{fid}", core_node, f"{r_link:.6e}cel_per_w", name=lname)
        link_values[lname] = float(r_link)

    return BuiltNetwork(hp_name, net, link_values)


def build_2d_network(
    ipk,
    hp_name: str,
    face_areas: dict[int, float],
    res: HeatPipe2DResistance,
    t_eval: float,
) -> BuiltNetwork:
    """Build an unpushed 2D face-based star Network BC into a single ``Vapor`` node."""
    nr = compute_2d_network_resistances(res, face_areas, t_eval)
    net = ipk.create_network_object(name=hp_name, props={"Nodes": {}, "Links": {}})

    vapor_node = f"{hp_name}_Vapor"
    net.add_internal_node(vapor_node, power="0W")

    link_values: dict[str, float] = {}
    for fid, r_link in nr["face_links"].items():
        fnode = f"{hp_name}_Face_f{fid}"
        lname = f"{hp_name}_R_Face{fid}_Vapor"
        net.add_face_node(fid, name=fnode, thermal_resistance="NoResistance")
        net.add_link(fnode, vapor_node, f"{r_link:.6e}cel_per_w", name=lname)
        link_values[lname] = float(r_link)

    return BuiltNetwork(hp_name, net, link_values)


# ---------------------------------------------------------------------------
# Post-processing: unified batched FieldSummary surface temperature reader
# ---------------------------------------------------------------------------


def _temp_val_to_kelvin(val: float, unit_str: str | None) -> float:
    """Convert a scalar temperature with unit string (C/K/F) to Kelvin."""
    unit = (unit_str or "C").strip().lower()
    if unit in ("k", "kel", "kelvin"):
        return val
    if unit in ("f", "fah", "degf", "°f"):
        return (val - 32.0) * 5.0 / 9.0 + 273.15
    return val + 273.15


def _mean_face_temp_k(
    ipk,
    faces: list[int],
    setup_sweep: str,
    label: str,
    variation: dict[str, str] | None = None,
) -> float | None:
    """Fallback per-entity mean temperature evaluation in Kelvin."""
    try:
        kwargs: dict[str, Any] = {
            "faces": faces,
            "quantity": "Temperature",
            "setup_name": setup_sweep,
        }
        if variation:
            kwargs["variations"] = variation
        try:
            data = ipk.post.evaluate_faces_quantity(**kwargs)
        except TypeError:
            kwargs.pop("variations", None)
            data = ipk.post.evaluate_faces_quantity(**kwargs)
        if not data or "Mean" not in data:
            log(f"[warn] {label}: empty Fields Summary result: {data!r}")
            return None
        return _temp_val_to_kelvin(float(data["Mean"]), data.get("Unit"))
    except Exception as exc:
        log(f"[warn] could not evaluate mean face temperature for {label}: {exc}")
        return None


def _read_batched_surface_temps(
    ipk,
    tasks: list[tuple[str, list[int], str | None, str]],
    setup: str,
    fallback_note: str,
) -> list[float | None]:
    """Read mean surface temperatures (K) for ``[(label, fids, clean_ns, tmp_ns_name), ...]``.

    Passes the current nominal variation directly into ``FieldSummary`` so PyAEDT
    skips its expensive ``available_variations`` gRPC scan and always reads the
    latest solved iteration rather than variation index ``[0]``.
    """
    if not tasks:
        return []
    setup_sweep = _resolve_setup_sweep(ipk, setup)
    nom_var = snapshot_nominal_variation(ipk)
    log(f"  [post] reading {len(tasks)} surface(s) from '{setup_sweep}' (nominal vars: {len(nom_var)}) ...")

    create_fs = getattr(getattr(ipk, "post", None), "create_field_summary", None)
    if callable(create_fs):
        temp_names: list[str] = []
        try:
            t0 = time.monotonic()
            fs = create_fs()
            for _, fids, c_ns, tmp_name in tasks:
                if c_ns:
                    geom_name = c_ns
                else:
                    create_temp_face_selection(ipk, fids, tmp_name)
                    temp_names.append(tmp_name)
                    geom_name = tmp_name
                fs.add_calculation("Object", "Surface", geom_name, "Temperature")

            if nom_var:
                try:
                    content = fs.get_field_summary_data(setup=setup_sweep, variation=nom_var)
                except TypeError:
                    content = fs.get_field_summary_data(setup=setup_sweep)
            else:
                content = fs.get_field_summary_data(setup=setup_sweep)
            means = content.get("Mean") if isinstance(content, dict) else None
            if not means or len(means) != len(tasks):
                raise ValueError(
                    f"unexpected FieldSummary row count ({0 if not means else len(means)} != {len(tasks)})"
                )
            qtys = content.get("Quantity") or []
            units_col = content.get("Unit") or []
            results: list[float | None] = []
            for idx in range(len(tasks)):
                val = float(means[idx])
                unit = None
                if idx < len(units_col) and units_col[idx]:
                    unit = str(units_col[idx])
                elif idx < len(qtys):
                    m = re.search(r"\[([^]]*)\]", str(qtys[idx]))
                    if m:
                        unit = m.group(1)
                results.append(_temp_val_to_kelvin(val, unit))
            log(f"  [post] FieldSummary read {len(tasks)} surface(s) in {time.monotonic() - t0:.2f}s")
            return results
        except Exception as exc:
            log(f"  [info] {fallback_note} ({exc}); falling back to per-entity evaluation.")
        finally:
            if temp_names:
                oeditor = getattr(ipk, "oeditor", None) or getattr(getattr(ipk, "modeler", None), "oeditor", None)
                if oeditor is not None:
                    for tname in temp_names:
                        try:
                            oeditor.Delete(["NAME:Selections", "Selections:=", tname])
                        except Exception:
                            pass

    return [
        _mean_face_temp_k(ipk, fids, setup_sweep, label, variation=nom_var)
        for label, fids, _, _ in tasks
    ]


def read_section_temps(
    ipk,
    pipe_faces: dict[str, dict[str, dict[int, float]]],
    setup: str,
    clean_ns_map: dict[str, dict[str, str | None]] | None = None,
) -> dict[str, dict[str, float | None]]:
    """Read mean evaporator, adiabatic (if present), and condenser temperatures (K)."""
    out: dict[str, dict[str, float | None]] = {
        hp_name: {"T_evap": None, "T_adiab": None, "T_cond": None}
        for hp_name in pipe_faces
    }
    keys: list[tuple[str, str]] = []
    tasks: list[tuple[str, list[int], str | None, str]] = []
    for hp_name, sec_areas in pipe_faces.items():
        pipe_clean = (clean_ns_map or {}).get(hp_name, {})
        for sec in ("Evap", "Adiab", "Cond"):
            fdict = sec_areas.get(sec)
            if fdict:
                keys.append((hp_name, f"T_{sec.lower()}"))
                tasks.append(
                    (
                        f"{hp_name}/{sec.lower()}",
                        list(fdict.keys()),
                        pipe_clean.get(sec),
                        f"_hp_tmp_{hp_name}_{sec.lower()}",
                    )
                )

    vals = _read_batched_surface_temps(ipk, tasks, setup, "batch FieldSummary unavailable")
    for (hp_name, t_key), temp_k in zip(keys, vals):
        out[hp_name][t_key] = temp_k
    return out


def read_2d_face_temps(
    ipk,
    pipe_face_areas: dict[str, dict[int, float]],
    setup: str,
    clean_face_ns_map: dict[str, dict[int, str | None]] | None = None,
) -> dict[str, dict[int, float | None]]:
    """Read surface-averaged temperature (K) for every active face of every 2D pipe."""
    out: dict[str, dict[int, float | None]] = {
        hp_name: {fid: None for fid in fdict}
        for hp_name, fdict in pipe_face_areas.items()
    }
    keys: list[tuple[str, int]] = []
    tasks: list[tuple[str, list[int], str | None, str]] = []
    for hp_name, fdict in pipe_face_areas.items():
        pipe_clean = (clean_face_ns_map or {}).get(hp_name, {})
        for fid in fdict:
            keys.append((hp_name, fid))
            tasks.append(
                (
                    f"{hp_name}/f{fid}",
                    [fid],
                    pipe_clean.get(fid),
                    f"_hp_tmp_{hp_name}_f{fid}",
                )
            )

    vals = _read_batched_surface_temps(ipk, tasks, setup, "2D batch FieldSummary unavailable")
    for (hp_name, fid), temp_k in zip(keys, vals):
        out[hp_name][fid] = temp_k
    return out


# ---------------------------------------------------------------------------
# Icepak MLM mesh refinement & pre-mesh hollow-body diagnostics
# ---------------------------------------------------------------------------


def _get_mesh_module(ipk):
    """Return the native AEDT Icepak ``MeshRegion`` module if available."""
    omesh = getattr(ipk, "omeshmodule", None)
    if omesh is not None:
        return omesh
    mesh_obj = getattr(ipk, "mesh", None)
    omesh = getattr(mesh_obj, "omeshmodule", None)
    if omesh is not None:
        return omesh
    odesign = getattr(ipk, "odesign", None)
    get_mod = getattr(odesign, "GetModule", None)
    if callable(get_mod):
        try:
            return get_mod("MeshRegion")
        except Exception:
            return None
    return None


def mesh_operation_exists(ipk, op_name: str) -> bool:
    """Return True if an Icepak mesh operation named ``op_name`` exists in the design."""
    if not op_name:
        return False
    get_oo_nm = getattr(ipk, "get_oo_name", None)
    if callable(get_oo_nm):
        mesh_oo = _get_existing_design_child(ipk, "Mesh")
        if mesh_oo is not None:
            try:
                if op_name in (get_oo_nm(mesh_oo) or []):
                    return True
            except Exception:
                pass
    omesh = _get_mesh_module(ipk)
    if omesh is not None:
        get_names = getattr(omesh, "GetMeshOperationNames", None)
        if callable(get_names):
            try:
                if op_name in (get_names() or []):
                    return True
            except Exception:
                pass
    return False


def delete_mesh_operation_if_exists(ipk, op_name: str) -> bool:
    """Delete an Icepak mesh operation by name via native ``omeshmodule.DeleteOp``."""
    if not op_name or not mesh_operation_exists(ipk, op_name):
        return False
    omesh = _get_mesh_module(ipk)
    if omesh is None:
        return False
    for method_name in ("DeleteOp", "DeleteMeshOperations"):
        del_fn = getattr(omesh, method_name, None)
        if callable(del_fn):
            try:
                del_fn([op_name])
                return True
            except Exception as exc:
                log(f"  [warn] could not delete mesh operation '{op_name}': {exc}")
                return False
    return False


def warn_if_pipes_solve_inside(ipk, object_names: list[str]) -> list[str]:
    """Check owning 3D pipe bodies and warn if any have ``Solve Inside`` enabled.

    In Icepak, Network BCs require hollow bodies (``Solve Inside = False``);
    solving inside a pipe body causes ``Face ... of Network ... has mesh on both sides``.
    """
    solid_pipes: list[str] = []
    modeler = getattr(ipk, "modeler", None)
    if modeler is None:
        return solid_pipes
    for obj_name in object_names:
        try:
            obj = modeler[obj_name]
        except Exception:
            continue
        if obj is not None and getattr(obj, "solve_inside", None) is True:
            solid_pipes.append(obj_name)
    if solid_pipes:
        log(
            f"[warn] Solve Inside is ENABLED on heat-pipe body/bodies {solid_pipes} — "
            f"Icepak Network BCs require hollow bodies (Solve Inside = False), otherwise "
            f"solver export fails with 'has mesh on both sides'."
        )
    return solid_pipes


def apply_pipe_mesh_refinement(
    ipk,
    mesh_cfg: dict | None,
    pipe_objects: list[str],
    face_ids: list[int],
) -> bool:
    """Create, update, or remove a managed Icepak MLM mesh operation on pipes/faces.

    Should be invoked only during Build (never in ``Solve Only``) so existing
    meshes stay intact when continuing or restarting iterations.
    """
    norm = normalize_mesh_refinement_config(mesh_cfg)
    op_name = norm["name"]
    if not norm["enabled"]:
        if delete_mesh_operation_if_exists(ipk, op_name):
            log(f"  [mesh] removed managed mesh operation '{op_name}' (mesh_refinement disabled)")
        return False

    omesh = _get_mesh_module(ipk)
    if omesh is None:
        log("  [warn] mesh_refinement enabled, but Icepak MeshRegion module is unavailable; skipping.")
        return False

    assign_fn = getattr(omesh, "AssignMeshOperation", None)
    edit_fn = getattr(omesh, "EditMeshOperation", None)
    if not callable(assign_fn):
        log("  [warn] mesh_refinement enabled, but AssignMeshOperation API is unavailable; skipping.")
        return False

    target = norm["target"]
    min_level = norm["min_level"]
    max_level = norm["max_level"]

    if target == "faces":
        target_items: list[Any] = sorted({int(f) for f in face_ids})
        target_key = "Faces"
    else:
        target_items = list(pipe_objects)
        target_key = "Objects"

    if not target_items:
        log(f"  [warn] mesh_refinement: no {target} resolved for active pipes; skipping.")
        return False

    primary_props: dict[str, Any] = {
        "Enable": True,
        "MaxLevel": str(max_level),
        "MinLevel": str(min_level),
        target_key: target_items,
        "Local Mesh Parameters Enabled": False,
        "Mesh Reuse Enabled": False,
        "Mesh Object(s) Separately Enabled": False,
    }
    fallback_props: dict[str, Any] = {
        "Enable": True,
        "Level": str(max_level),
        target_key: target_items,
    }

    def _push(props: dict[str, Any]) -> None:
        arg: list[Any] = ["NAME:" + op_name]
        _dict_to_aedt_arg(props, arg)
        if mesh_operation_exists(ipk, op_name):
            if callable(edit_fn):
                try:
                    edit_fn(op_name, arg)
                    return
                except Exception:
                    delete_mesh_operation_if_exists(ipk, op_name)
            else:
                delete_mesh_operation_if_exists(ipk, op_name)
        assign_fn(arg)

    try:
        _push(primary_props)
    except Exception as exc:
        log(
            f"  [info] AssignMeshOperation with MinLevel/MaxLevel failed for '{op_name}' ({exc}); "
            f"retrying with Level={max_level}."
        )
        try:
            delete_mesh_operation_if_exists(ipk, op_name)
            _push(fallback_props)
        except Exception as exc2:
            log(f"  [warn] could not apply mesh refinement '{op_name}': {exc2}")
            return False

    log(
        f"  [mesh] applied MLM refinement '{op_name}' "
        f"(target={target}, count={len(target_items)}, MinLevel={min_level}, MaxLevel={max_level})"
    )
    return True
