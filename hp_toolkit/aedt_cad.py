# -*- coding: utf-8 -*-
"""Ansys AEDT / Icepak CAD geometry, Named Selections, and design inspection adapter.

Layer 1 adapter: imports PyAEDT lazily inside runtime attachment helpers so
pure physics and config code can run without an AEDT installation.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from typing import Iterator

from hp_toolkit.config import log
from hp_toolkit.physics import HeatPipeResistance, LEN_SI


ITER_SETUP_SUFFIX = "_HP_Iter"


def sanitize_var_token(text: str) -> str:
    """Convert an arbitrary identifier into an AEDT-safe variable token."""
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", str(text or ""))
    return cleaned or "x"


def _natural_sort_key(name: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", str(name))]


@contextmanager
def attach_icepak(
    project: str | None = None,
    design: str | None = None,
) -> Iterator:
    """Attach to the active AEDT Icepak session and release handle cleanly on exit."""
    from ansys.aedt.core import Icepak

    ipk = Icepak(
        project=project,
        design=design,
        new_desktop=False,
        close_on_exit=False,
    )
    try:
        yield ipk
    finally:
        ipk.release_desktop(close_projects=False, close_desktop=False)


# ---------------------------------------------------------------------------
# Named Selection / FaceList resolution (AEDT 2026.1+ native & legacy fallbacks)
# ---------------------------------------------------------------------------


def _coerce_face_id_list(raw) -> list[int]:
    """Convert an AEDT/PyAEDT entity return value into a clean list of integer face IDs."""
    if raw is None or isinstance(raw, bool):
        return []
    if isinstance(raw, str):
        tokens = [t.strip() for t in re.split(r"[\s,;]+", raw.strip("[]() ")) if t.strip()]
        if tokens and all(re.match(r"^-?\d+$", t) for t in tokens):
            return [int(t) for t in tokens]
        return []
    out: list[int] = []
    try:
        seq = list(raw)
    except TypeError:
        return []
    for x in seq:
        if isinstance(x, bool):
            return []
        if isinstance(x, int):
            out.append(x)
        elif isinstance(x, str) and re.match(r"^\s*-?\d+\s*$", x):
            out.append(int(x.strip()))
        else:
            fid = getattr(x, "id", None)
            if isinstance(fid, int) and not isinstance(fid, bool):
                out.append(fid)
            else:
                return []
    return out


def list_named_selections(ipk) -> list[str]:
    """Return sorted list of all Named Selection / FaceList names in the active design.

    Avoids blind AEDT gRPC probes so no spurious ``Script macro error`` lines
    appear in the AEDT Message Manager.
    """
    ns_names: set[str] = set()
    aedt_ver = str(
        getattr(ipk, "_aedt_version", "")
        or getattr(getattr(ipk, "desktop_class", None), "aedt_version_id", "")
        or ""
    ).strip()
    supports_get_all_ns = (not aedt_ver) or (aedt_ver >= "2027.1")

    if supports_get_all_ns:
        get_ns = getattr(ipk.modeler, "get_named_selections", None)
        if callable(get_ns):
            try:
                for n in get_ns() or []:
                    if n:
                        ns_names.add(str(n))
            except Exception:
                pass

    oeditor = getattr(ipk, "oeditor", None) or getattr(getattr(ipk, "modeler", None), "oeditor", None)
    if oeditor is not None:
        if supports_get_all_ns:
            get_all = getattr(oeditor, "GetAllNamedSelections", None)
            if callable(get_all):
                try:
                    for n in get_all() or []:
                        if n:
                            ns_names.add(str(n))
                except Exception:
                    pass

        get_types = getattr(oeditor, "GetChildTypes", None)
        get_child_names = getattr(oeditor, "GetChildNames", None)
        if callable(get_types) and callable(get_child_names):
            try:
                valid_types = [
                    str(ct)
                    for ct in (get_types() or [])
                    if any(k in str(ct).lower() for k in ("named", "selection", "list"))
                ]
            except Exception:
                valid_types = []
            for ctype in valid_types:
                try:
                    for n in get_child_names(ctype) or []:
                        if n:
                            ns_names.add(str(n))
                except Exception:
                    pass

    try:
        for sel in getattr(ipk.modeler, "user_lists", None) or []:
            name = getattr(sel, "name", None)
            if name:
                ns_names.add(str(name))
    except Exception:
        pass

    if not ns_names:
        try:
            dp = getattr(ipk, "design_properties", None) or {}
            geom_ops = dp.get("ModelSetup", {}).get("GeometryCore", {}).get("GeometryOperations", {})
            if isinstance(geom_ops, dict):
                for grp_key, op_key in (
                    ("NamedSelections", "NamedSelectionOperation"),
                    ("GeometryEntityLists", "GeometryEntityListOperation"),
                ):
                    grp = geom_ops.get(grp_key)
                    if isinstance(grp, dict):
                        entries = grp.get(op_key)
                        if isinstance(entries, dict):
                            entries = [entries]
                        if isinstance(entries, list):
                            for entry in entries:
                                nm = (entry.get("Attributes") or {}).get("Name") if isinstance(entry, dict) else None
                                if nm:
                                    ns_names.add(str(nm))
        except Exception:
            pass

    ns_names.discard("AllObjects")
    return sorted(ns_names)


def create_temp_face_selection(ipk, faces: list[int], name: str) -> None:
    """Create a face Named Selection (AEDT >= 2026.1) or FaceList (< 2026.1)."""
    face_ints = [int(x) for x in faces]
    creator_ns = getattr(ipk.modeler, "create_named_selection", None)
    if callable(creator_ns):
        try:
            res = creator_ns(name=name, assignment=face_ints)
            if res:
                return
        except Exception:
            pass

    oeditor = getattr(ipk, "oeditor", None) or getattr(getattr(ipk, "modeler", None), "oeditor", None)
    create_ns_native = getattr(oeditor, "CreateNamedSelection", None)
    if callable(create_ns_native):
        try:
            params = ["NAME:NamedSelectionParameters", "Type:=", "Face", "Selection:=", face_ints]
            attr = ["NAME:Attributes", "Name:=", str(name), "UDM ID:=", -1]
            create_ns_native(params, attr)
            return
        except Exception:
            pass

    creator_fl = getattr(ipk.modeler, "create_face_list", None)
    if callable(creator_fl):
        res = creator_fl(face_ints, name)
        if res:
            return
    raise RuntimeError("no face selection creation API available on modeler")


def _ensure_named_selection(
    ipk,
    name: str,
    face_ids: list[int],
    existing_ns: set[str] | None = None,
) -> None:
    """Create a face Named Selection in AEDT, skipping edits if it already matches ``face_ids``."""
    known = existing_ns if existing_ns is not None else set(list_named_selections(ipk))
    desired_ids = [int(x) for x in face_ids]
    if name in known:
        try:
            current_ids = resolve_named_selection_faces(ipk, name)
            if set(current_ids) == set(desired_ids):
                return
        except Exception:
            pass

    oeditor = getattr(ipk, "oeditor", None) or getattr(getattr(ipk, "modeler", None), "oeditor", None)

    def _delete_existing() -> None:
        if oeditor is not None and hasattr(oeditor, "Delete"):
            try:
                oeditor.Delete(["NAME:Selections", "Selections:=", name])
            except Exception:
                pass
        cached_lists = getattr(ipk.modeler, "_user_lists", None)
        if isinstance(cached_lists, list):
            ipk.modeler._user_lists = [s for s in cached_lists if getattr(s, "name", None) != name]
        known.discard(name)

    if name in known:
        _delete_existing()

    try:
        create_temp_face_selection(ipk, desired_ids, name)
    except Exception:
        _delete_existing()
        create_temp_face_selection(ipk, desired_ids, name)
    known.add(name)


def resolve_named_selection_faces(ipk, ns_name) -> list[int]:
    """Resolve a named selection (or a raw list of face ids) to integer face IDs."""
    if isinstance(ns_name, list):
        return [int(x) for x in ns_name]
    if isinstance(ns_name, str):
        s_trim = ns_name.strip()
        if s_trim.startswith("[") and s_trim.endswith("]"):
            parsed = _coerce_face_id_list(s_trim)
            if parsed:
                return parsed
        ns_name = s_trim

    getter = getattr(ipk.modeler, "get_named_selection_objects", None)
    if callable(getter):
        try:
            fids = _coerce_face_id_list(getter(ns_name))
            if fids:
                return fids
        except Exception:
            pass

    oeditor = getattr(ipk, "oeditor", None) or getattr(getattr(ipk, "modeler", None), "oeditor", None)
    if oeditor is not None:
        get_ent = getattr(oeditor, "GetEntityIDsContainedByNamedSelection", None)
        if callable(get_ent):
            try:
                fids = _coerce_face_id_list(get_ent(ns_name))
                if fids:
                    return fids
            except Exception:
                pass

        get_types = getattr(oeditor, "GetChildTypes", None)
        get_names = getattr(oeditor, "GetChildNames", None)
        get_obj = getattr(oeditor, "GetChildObject", None)
        if callable(get_types) and callable(get_names) and callable(get_obj):
            try:
                valid_types = [
                    str(ct)
                    for ct in (get_types() or [])
                    if any(k in str(ct).lower() for k in ("named", "selection", "list"))
                ]
                in_oo = any(ns_name in [str(n) for n in (get_names(ct) or [])] for ct in valid_types)
                if in_oo:
                    child = get_obj(ns_name)
                    if child is not None and hasattr(child, "GetPropNames") and hasattr(child, "GetPropValue"):
                        pnames = [str(p) for p in (child.GetPropNames() or [])]
                        for cand in ("List", "Selection", "Entities", "EntityList", "Faces"):
                            if cand in pnames:
                                fids = _coerce_face_id_list(child.GetPropValue(cand))
                                if fids:
                                    return fids
            except Exception:
                pass

    try:
        for sel in getattr(ipk.modeler, "user_lists", None) or []:
            if getattr(sel, "name", None) != ns_name:
                continue
            lst = sel.props.get("List") if isinstance(sel.props, dict) else None
            fids = _coerce_face_id_list(lst)
            if fids:
                return fids
    except Exception:
        pass

    try:
        dp = getattr(ipk, "design_properties", None) or {}
        geom_ops = dp.get("ModelSetup", {}).get("GeometryCore", {}).get("GeometryOperations", {})
        if isinstance(geom_ops, dict):
            for grp_key, op_key, p_key, l_key in (
                ("GeometryEntityLists", "GeometryEntityListOperation", "GeometryEntityListParameters", "EntityList"),
                ("NamedSelections", "NamedSelectionOperation", "NamedSelectionParameters", "Selection"),
            ):
                grp = geom_ops.get(grp_key)
                if not isinstance(grp, dict):
                    continue
                entries = grp.get(op_key)
                if isinstance(entries, dict):
                    entries = [entries]
                if not isinstance(entries, list):
                    continue
                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    if (entry.get("Attributes") or {}).get("Name") == ns_name:
                        raw_list = (entry.get(p_key) or {}).get(l_key)
                        fids = _coerce_face_id_list(raw_list)
                        if fids:
                            return fids
    except Exception:
        pass

    raise ValueError(f"Could not resolve face named selection: {ns_name!r}")


def _resolve_valid_face_areas(ipk, face_ids: list[int], hp_name: str, section: str) -> dict[int, float]:
    """Validate face ids against current geometry and return ``{face_id: area_m2}`` in SI m^2."""
    unit_str = (getattr(ipk.modeler, "model_units", None) or "mm").strip().lower()
    unit_m = LEN_SI.get(unit_str, 1e-3)
    area_scale = unit_m ** 2

    areas: dict[int, float] = {}
    bad: list[int] = []
    for fid in face_ids:
        try:
            area = ipk.modeler.get_face_area(fid)
        except Exception:
            area = False
        if isinstance(area, bool) or area is None or float(area) <= 0.0:
            bad.append(fid)
        else:
            areas[fid] = float(area) * area_scale
    if bad:
        log(
            f"[warn] {hp_name}/{section}: face ids not present in the model are SKIPPED: {bad}. "
            f"Rebuild the named selection if these faces are expected."
        )
    return areas


def resolve_pipe_geometry(
    ipk,
    hp_name: str,
    cfg: dict,
    res: HeatPipeResistance | None = None,
    claimed_faces: dict[int, str] | None = None,
    existing_ns: set[str] | None = None,
) -> tuple[dict[str, dict[int, float]], dict[str, str | None]]:
    """Resolve and validate 1D/empirical face IDs and areas [m^2] once per pipe."""
    ns = cfg["named_selections"]
    auto_adiab = bool(cfg.get("_auto_adiab", False))

    evap_ids = resolve_named_selection_faces(ipk, ns["evap"])
    cond_ids = resolve_named_selection_faces(ipk, ns["cond"])
    adiab_ids: list[int] = []
    adiab_spec = ns.get("adiab")
    if adiab_spec:
        skip_missing_auto = (
            auto_adiab
            and isinstance(adiab_spec, str)
            and existing_ns is not None
            and adiab_spec.strip() not in existing_ns
        )
        if not skip_missing_auto:
            try:
                adiab_ids = resolve_named_selection_faces(ipk, adiab_spec)
            except ValueError:
                if auto_adiab:
                    adiab_ids = []
                else:
                    raise

    evap_areas = _resolve_valid_face_areas(ipk, evap_ids, hp_name, "evap")
    cond_areas = _resolve_valid_face_areas(ipk, cond_ids, hp_name, "cond")
    adiab_areas = _resolve_valid_face_areas(ipk, adiab_ids, hp_name, "adiab")

    overlap_ec = set(evap_areas) & set(cond_areas)
    if overlap_ec:
        raise ValueError(
            f"{hp_name}: face IDs {sorted(overlap_ec)} appear in both evap and cond named selections."
        )

    taken = set(evap_areas) | set(cond_areas)
    dropped_adiab = [fid for fid in adiab_areas if fid in taken]
    if dropped_adiab:
        log(f"[warn] {hp_name}/adiab: faces overlapping evap/cond are SKIPPED: {dropped_adiab}.")
    adiab_areas = {fid: a for fid, a in adiab_areas.items() if fid not in taken}

    if not evap_areas or not cond_areas:
        raise ValueError(
            f"{hp_name}: evaporator/condenser face list is empty after validation "
            f"(evap={len(evap_areas)}, cond={len(cond_areas)}). Check the named selections."
        )

    sec_areas = {"Evap": evap_areas, "Adiab": adiab_areas, "Cond": cond_areas}

    if claimed_faces is not None:
        for sec in ("Evap", "Adiab", "Cond"):
            for fid in sec_areas[sec]:
                if fid in claimed_faces:
                    raise ValueError(
                        f"Face ID {fid} is shared by multiple pipes: "
                        f"{claimed_faces[fid]} and {hp_name}/{sec.lower()}."
                    )
                claimed_faces[fid] = f"{hp_name}/{sec.lower()}"

    raw_ids_by_sec = {"Evap": evap_ids, "Adiab": adiab_ids, "Cond": cond_ids}
    clean_ns: dict[str, str | None] = {}
    for sec in ("Evap", "Adiab", "Cond"):
        raw_spec = ns.get(sec.lower())
        if (
            isinstance(raw_spec, str)
            and sec_areas[sec]
            and set(sec_areas[sec].keys()) == set(raw_ids_by_sec[sec])
        ):
            clean_ns[sec] = raw_spec
        else:
            clean_ns[sec] = None

    log(f"  {hp_name}: faces evap={list(evap_areas)} cond={list(cond_areas)} adiab={list(adiab_areas)}")

    if res is not None:
        for sec in ("Evap", "Adiab", "Cond"):
            areas = sec_areas[sec]
            if not areas or res.section_length(sec) <= 0.0:
                continue
            a_ns = sum(areas.values())
            a_expected = res.expected_lateral_area(sec)
            if a_expected <= 0.0:
                continue
            if a_ns > 1.05 * a_expected:
                log(
                    f"[warn] {hp_name}/{sec.lower()}: CAD face area ({a_ns * 1e6:.1f} mm^2) "
                    f"exceeds expected full lateral area ({a_expected * 1e6:.1f} mm^2) "
                    f"by {(a_ns / a_expected - 1.0) * 100.0:.1f}% — check dims or endcap faces."
                )
            elif a_ns < 0.95 * a_expected:
                log(
                    f"  [info] {hp_name}/{sec.lower()}: partial perimeter selected "
                    f"({a_ns / a_expected * 100.0:.1f}% of lateral area; wall spreading active)."
                )

    return sec_areas, clean_ns


def _resolve_2d_face_spec(ipk, spec) -> list[tuple[int, str | None]]:
    """Resolve a 2D face specification into ``[(fid, single_face_ns_or_None), ...]``."""
    if isinstance(spec, str):
        fids = resolve_named_selection_faces(ipk, spec)
        single_ns = spec if len(fids) == 1 else None
        return [(fid, single_ns) for fid in fids]
    if isinstance(spec, (list, tuple)):
        if not spec:
            return []
        if all(isinstance(x, int) or (isinstance(x, str) and x.strip().isdigit()) for x in spec):
            return [(int(x), None) for x in spec]
        out: list[tuple[int, str | None]] = []
        for item in spec:
            if isinstance(item, str) and item.strip():
                fids = resolve_named_selection_faces(ipk, item.strip())
                single_ns = item.strip() if len(fids) == 1 else None
                out.extend((fid, single_ns) for fid in fids)
            elif isinstance(item, int):
                out.append((int(item), None))
        return out
    fids = resolve_named_selection_faces(ipk, spec)
    return [(fid, None) for fid in fids]


def resolve_2d_pipe_geometry(
    ipk,
    hp_name: str,
    cfg: dict,
    claimed_faces: dict[int, str] | None = None,
    create_face_ns: bool = True,
    existing_ns: set[str] | None = None,
) -> tuple[dict[int, float], dict[int, str | None]]:
    """Resolve and validate active CAD faces and areas [m^2] for a 2D pipe."""
    ns = cfg.get("named_selections") or {}
    pairs: list[tuple[int, str | None]] = []

    ns_cache = existing_ns if existing_ns is not None else set(list_named_selections(ipk))
    if ns.get("faces") is not None and ns.get("faces") != "" and ns.get("faces") != []:
        pairs.extend(_resolve_2d_face_spec(ipk, ns["faces"]))
    else:
        for sec in ("evap", "adiab", "cond"):
            raw_sec = ns.get(sec)
            if raw_sec is None or raw_sec == "" or raw_sec == []:
                continue
            if (
                sec == "adiab"
                and bool(cfg.get("_auto_adiab", False))
                and isinstance(raw_sec, str)
                and raw_sec.strip() not in ns_cache
            ):
                continue
            try:
                pairs.extend(_resolve_2d_face_spec(ipk, raw_sec))
            except ValueError:
                if sec == "adiab" and bool(cfg.get("_auto_adiab", False)):
                    continue
                raise

    ordered_fids: list[int] = []
    single_ns_by_fid: dict[int, str | None] = {}
    for fid, s_ns in pairs:
        if fid not in single_ns_by_fid:
            ordered_fids.append(fid)
            single_ns_by_fid[fid] = s_ns
        elif single_ns_by_fid[fid] is None and s_ns is not None:
            single_ns_by_fid[fid] = s_ns

    face_areas = _resolve_valid_face_areas(ipk, ordered_fids, hp_name, "2d_faces")
    if len(face_areas) < 2:
        raise ValueError(
            f"{hp_name}: 2D mode requires at least 2 valid heat-exchange CAD faces per pipe "
            f"(e.g. bottom + top), got {len(face_areas)}. Check named_selections."
        )

    if claimed_faces is not None:
        for fid in face_areas:
            if fid in claimed_faces:
                raise ValueError(
                    f"Face ID {fid} is shared by multiple pipes: "
                    f"{claimed_faces[fid]} and {hp_name}/2d_faces."
                )
            claimed_faces[fid] = f"{hp_name}/2d_faces"

    clean_face_ns: dict[int, str | None] = {}
    hp_tok = sanitize_var_token(hp_name)
    for fid in face_areas:
        s_ns = single_ns_by_fid.get(fid)
        if s_ns:
            clean_face_ns[fid] = s_ns
            continue
        auto_ns = f"_hp_f_{hp_tok}_{fid}"
        if auto_ns in ns_cache:
            clean_face_ns[fid] = auto_ns
        elif create_face_ns:
            try:
                _ensure_named_selection(ipk, auto_ns, [fid], existing_ns=ns_cache)
                clean_face_ns[fid] = auto_ns
            except Exception as exc:
                log(f"  [info] {hp_name}/f{fid}: could not create per-face NS '{auto_ns}' ({exc})")
                clean_face_ns[fid] = None
        else:
            clean_face_ns[fid] = None

    total_mm2 = sum(face_areas.values()) * 1e6
    log(
        f"  {hp_name} (2D): {len(face_areas)} active face(s) {list(face_areas)} "
        f"(total area={total_mm2:.1f} mm^2)"
    )
    return face_areas, clean_face_ns


# ---------------------------------------------------------------------------
# Bulk Named Selection splitting & active design inspection
# ---------------------------------------------------------------------------


def _get_object_name_by_face_id(ipk, face_id: int) -> str:
    """Return the owning 3D body/object name for ``face_id`` in the Icepak modeler."""
    fid = int(face_id)
    for ed in (getattr(ipk, "oeditor", None), getattr(getattr(ipk, "modeler", None), "oeditor", None)):
        get_obj = getattr(ed, "GetObjectNameByFaceID", None)
        if callable(get_obj):
            try:
                name = get_obj(fid)
                if name:
                    return str(name)
            except Exception:
                pass

    get_from_face = getattr(getattr(ipk, "modeler", None), "get_object_from_face", None)
    if callable(get_from_face):
        try:
            obj = get_from_face(fid)
            if isinstance(obj, str) and obj:
                return obj
            nm = getattr(obj, "name", None)
            if nm:
                return str(nm)
        except Exception:
            pass

    raise ValueError(f"Could not determine owning body/object name for face ID {fid}.")


def resolve_owning_objects(ipk, face_ids: list[int]) -> list[str]:
    """Return naturally sorted unique 3D body names owning ``face_ids`` (best-effort)."""
    seen: set[str] = set()
    for fid in face_ids:
        try:
            name = _get_object_name_by_face_id(ipk, int(fid))
            if name:
                seen.add(name)
        except Exception:
            continue
    return sorted(seen, key=_natural_sort_key)


def split_bulk_named_selections(
    ipk,
    evap_ns: str,
    cond_ns: str,
    adiab_ns: str | None = None,
    ns_pattern: str = "NS_{SEC}_{PIPE}",
    create_ns_in_aedt: bool = True,
) -> dict:
    """Split bulk Named Selections into per-pipe sections grouped by owning 3D body."""
    if not evap_ns or not str(evap_ns).strip():
        raise ValueError("Bulk evaporator Named Selection is required.")
    if not cond_ns or not str(cond_ns).strip():
        raise ValueError("Bulk condenser Named Selection is required.")

    sec_inputs: list[tuple[str, str]] = [
        ("evap", str(evap_ns).strip()),
        ("cond", str(cond_ns).strip()),
    ]
    if adiab_ns and str(adiab_ns).strip():
        sec_inputs.append(("adiab", str(adiab_ns).strip()))

    grouped: dict[str, dict[str, list[int]]] = {}
    for sec, ns_name in sec_inputs:
        face_ids = resolve_named_selection_faces(ipk, ns_name)
        for fid in face_ids:
            obj_name = _get_object_name_by_face_id(ipk, fid)
            sec_list = grouped.setdefault(obj_name, {}).setdefault(sec, [])
            if fid not in sec_list:
                sec_list.append(fid)

    if not grouped:
        raise ValueError(
            f"No faces resolved from bulk Named Selections (evap={evap_ns!r}, cond={cond_ns!r})."
        )

    complete_faces: dict[str, dict[str, list[int]]] = {}
    incomplete_bodies: dict[str, list[str]] = {}

    for obj_name in sorted(grouped, key=_natural_sort_key):
        secs = grouped[obj_name]
        evap_list = list(secs.get("evap") or [])
        cond_list = list(secs.get("cond") or [])
        adiab_list = list(secs.get("adiab") or [])

        overlap_ec = set(evap_list) & set(cond_list)
        if overlap_ec:
            raise ValueError(
                f"Body {obj_name!r}: face IDs {sorted(overlap_ec)} appear in both bulk evap ({evap_ns!r}) "
                f"and bulk cond ({cond_ns!r}) Named Selections."
            )

        if not evap_list or not cond_list:
            present = [s for s in ("evap", "adiab", "cond") if secs.get(s)]
            incomplete_bodies[obj_name] = present
            continue

        taken = set(evap_list) | set(cond_list)
        if adiab_list:
            dropped = [f for f in adiab_list if f in taken]
            if dropped:
                log(f"[warn] bulk split {obj_name}/adiab: faces overlapping evap/cond skipped: {dropped}")
            adiab_list = [f for f in adiab_list if f not in taken]

        entry: dict[str, list[int]] = {"evap": evap_list, "cond": cond_list}
        if adiab_list:
            entry["adiab"] = adiab_list
        complete_faces[obj_name] = entry

    if not complete_faces:
        details = ", ".join(f"{b}({','.join(s)})" for b, s in incomplete_bodies.items())
        raise ValueError(
            f"No heat pipe body had both evap and cond faces across {evap_ns!r} and {cond_ns!r}. "
            f"Incomplete bodies found: {details or 'none'}."
        )

    use_pattern = (
        ns_pattern
        if ("{SEC}" in ns_pattern or "{sec}" in ns_pattern)
        and ("{PIPE}" in ns_pattern or "{pipe}" in ns_pattern)
        else "NS_{SEC}_{PIPE}"
    )

    existing_ns = set(list_named_selections(ipk))
    pipes_ns: dict[str, dict[str, str | list[int]]] = {}
    created_ns: list[str] = []

    for pipe_name, sec_map in complete_faces.items():
        pipes_ns[pipe_name] = {}
        for sec, fids in sec_map.items():
            if create_ns_in_aedt:
                target_ns = use_pattern.format(
                    PIPE=pipe_name,
                    pipe=pipe_name.lower(),
                    SEC=sec.upper(),
                    sec=sec.lower(),
                )
                _ensure_named_selection(ipk, target_ns, fids, existing_ns=existing_ns)
                pipes_ns[pipe_name][sec] = target_ns
                created_ns.append(target_ns)
            else:
                pipes_ns[pipe_name][sec] = list(fids)

    return {
        "pipes": pipes_ns,
        "face_counts": {p: {s: len(fids) for s, fids in smap.items()} for p, smap in complete_faces.items()},
        "incomplete_bodies": incomplete_bodies,
        "created_ns": created_ns,
        "named_selections": sorted(existing_ns) if create_ns_in_aedt else list_named_selections(ipk),
    }


def split_bulk_2d_named_selections(
    ipk,
    faces_ns: str,
    ns_pattern: str = "NS_{PIPE}",
    create_ns_in_aedt: bool = True,
) -> dict:
    """Split a single 2D bulk Named Selection of active faces by owning 3D pipe body."""
    if not faces_ns or not str(faces_ns).strip():
        raise ValueError("Bulk active faces Named Selection is required for 2D mode.")

    face_ids = resolve_named_selection_faces(ipk, str(faces_ns).strip())
    grouped: dict[str, list[int]] = {}
    for fid in face_ids:
        obj_name = _get_object_name_by_face_id(ipk, fid)
        flist = grouped.setdefault(obj_name, [])
        if fid not in flist:
            flist.append(fid)

    if not grouped:
        raise ValueError(f"No faces resolved from bulk Named Selection {faces_ns!r}.")

    complete_faces: dict[str, list[int]] = {}
    incomplete_bodies: dict[str, list[str]] = {}
    for obj_name in sorted(grouped, key=_natural_sort_key):
        fids = grouped[obj_name]
        if len(fids) < 2:
            incomplete_bodies[obj_name] = [f"{len(fids)} face (need >= 2)"]
            continue
        complete_faces[obj_name] = fids

    if not complete_faces:
        details = ", ".join(f"{b}({','.join(s)})" for b, s in incomplete_bodies.items())
        raise ValueError(
            f"No heat pipe body had at least 2 active faces in {faces_ns!r}. "
            f"Incomplete bodies found: {details or 'none'}."
        )

    use_pattern = ns_pattern if ("{PIPE}" in ns_pattern or "{pipe}" in ns_pattern) else "NS_{PIPE}"
    existing_ns = set(list_named_selections(ipk))
    pipes_ns: dict[str, dict[str, str | list[int]]] = {}
    created_ns: list[str] = []

    for pipe_name, fids in complete_faces.items():
        if create_ns_in_aedt:
            target_ns = use_pattern.format(PIPE=pipe_name, pipe=pipe_name.lower())
            _ensure_named_selection(ipk, target_ns, fids, existing_ns=existing_ns)
            pipes_ns[pipe_name] = {"faces": target_ns}
            created_ns.append(target_ns)
        else:
            pipes_ns[pipe_name] = {"faces": list(fids)}

    return {
        "pipes": pipes_ns,
        "face_counts": {p: {"faces": len(fids)} for p, fids in complete_faces.items()},
        "incomplete_bodies": incomplete_bodies,
        "created_ns": created_ns,
        "named_selections": sorted(existing_ns) if create_ns_in_aedt else list_named_selections(ipk),
    }


def inspect_and_split_bulk_ns(
    evap_ns: str,
    cond_ns: str,
    adiab_ns: str | None = None,
    ns_pattern: str = "NS_{SEC}_{PIPE}",
    create_ns_in_aedt: bool = True,
    project: str | None = None,
    design: str | None = None,
) -> dict:
    """Attach to the active AEDT Icepak design, split bulk NS by body, and release handle."""
    with attach_icepak(project=project, design=design) as ipk:
        res = split_bulk_named_selections(
            ipk,
            evap_ns=evap_ns,
            cond_ns=cond_ns,
            adiab_ns=adiab_ns,
            ns_pattern=ns_pattern,
            create_ns_in_aedt=create_ns_in_aedt,
        )
        res["project"] = getattr(ipk, "project_name", None) or ""
        res["design"] = getattr(ipk, "design_name", None) or ""
        return res


def inspect_and_split_bulk_2d_ns(
    faces_ns: str,
    ns_pattern: str = "NS_{PIPE}",
    create_ns_in_aedt: bool = True,
    project: str | None = None,
    design: str | None = None,
) -> dict:
    """Attach to the active AEDT Icepak design, split a 2D bulk NS by body, and release handle."""
    with attach_icepak(project=project, design=design) as ipk:
        res = split_bulk_2d_named_selections(
            ipk,
            faces_ns=faces_ns,
            ns_pattern=ns_pattern,
            create_ns_in_aedt=create_ns_in_aedt,
        )
        res["project"] = getattr(ipk, "project_name", None) or ""
        res["design"] = getattr(ipk, "design_name", None) or ""
        return res


def inspect_active_design(project: str | None = None, design: str | None = None) -> dict:
    """Query the active AEDT Icepak design for setups and Named Selections."""
    with attach_icepak(project=project, design=design) as ipk:
        proj_name = getattr(ipk, "project_name", None) or ""
        des_name = getattr(ipk, "design_name", None) or ""
        all_setups = [str(s) for s in (getattr(ipk, "setup_names", None) or []) if s]
        base_setups = [s for s in all_setups if not s.endswith(ITER_SETUP_SUFFIX)]
        setups = base_setups if base_setups else all_setups

        return {
            "project": proj_name,
            "design": des_name,
            "setups": setups,
            "named_selections": list_named_selections(ipk),
        }
