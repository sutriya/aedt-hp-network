#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
hp_network.py
=============
Coupled iterative solver and Ansys AEDT / CLI entrypoint for HP-Toolkit.

Layer 2 orchestrator: composes pure thermal physics (``hp_toolkit.physics``),
configuration normalization (``hp_toolkit.config``), CAD/NS resolution
(``hp_toolkit.aedt_cad``), and Icepak Network/Setup/FieldSummary adapters
(``hp_toolkit.aedt_icepak``) through mode-specific strategy handlers
(``analytical``, ``2d``, and ``empirical``).
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time
import traceback
from typing import Any, Callable


def _script_dir() -> str:
    """Directory of this script, robust to exec/runpy inside AEDT's Python window."""
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:
        return os.getcwd()


_SCRIPT_DIR = _script_dir()
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from hp_toolkit.aedt_cad import (  # noqa: E402
    ITER_SETUP_SUFFIX,
    attach_icepak,
    list_named_selections,
    resolve_2d_pipe_geometry,
    resolve_owning_objects,
    resolve_pipe_geometry,
    split_bulk_2d_named_selections,
    split_bulk_named_selections,
)
from hp_toolkit.aedt_icepak import (  # noqa: E402
    apply_pipe_mesh_refinement,
    boundary_exists,
    build_1d_network,
    build_2d_network,
    build_empirical_network,
    delete_boundary_if_exists,
    delete_setup_if_exists,
    get_solved_setup_variations,
    prepare_continuation_setup,
    read_2d_face_temps,
    read_section_temps,
    snapshot_nominal_variation,
    warn_if_pipes_solve_inside,
    warn_if_stale_asol_semaphore,
)
from hp_toolkit.config import (  # noqa: E402
    get_calc_mode,
    get_logger,
    load_config,
    log,
    normalize_mesh_refinement_config,
    normalize_pipe_configs,
    resolve_out_path,
    resolve_write_dir,
    write_csv,
)
from hp_toolkit.physics import (  # noqa: E402
    EmpiricalHeatPipeCurve,
    HeatPipe2DResistance,
    HeatPipeResistance,
    compute_2d_pipe_state,
    compute_empirical_pipe_state,
    compute_empirical_resistances,
    compute_pipe_state,
)


# ---------------------------------------------------------------------------
# Public config & physics validation (shared by headless runs and GUI)
# ---------------------------------------------------------------------------


def validate_config(cfg: dict) -> tuple[str, dict[str, dict], list[str]]:
    """Validate config structure and physics models before attaching to AEDT."""
    mode = get_calc_mode(cfg)
    normalize_mesh_refinement_config(cfg.get("mesh_refinement"))
    active_pipes, disabled_pipes = normalize_pipe_configs(cfg)
    for pcfg in active_pipes.values():
        if mode == "empirical":
            EmpiricalHeatPipeCurve(pcfg)
        elif mode == "2d":
            HeatPipe2DResistance(pcfg)
        else:
            HeatPipeResistance(pcfg)
    return mode, active_pipes, disabled_pipes


# ---------------------------------------------------------------------------
# Polymorphic mode strategies (analytical 1D / 2D face-based / empirical)
# ---------------------------------------------------------------------------


def _fmt_k(val: float | None) -> str:
    return f"{val:.2f} K" if val is not None else "N/A"


def _fmt_tol(val: float | None) -> str:
    return f"{val:.3f}" if val is not None else "-"


class _TempDrivenModeBase:
    """Shared convergence, selective rebuild, and logging logic for temperature-driven modes (1D & 2D)."""

    def __init__(self, active_pipes: dict[str, dict]) -> None:
        self._active_pipes = active_pipes
        self._built_temps: dict[str, float] = {
            hp_name: float(pcfg["initial_temperature"])
            for hp_name, pcfg in active_pipes.items()
        }
        self._is_parameterized: dict[str, bool] = {}

    def _build_net(self, ipk, hp_name: str, t_eval: float):
        raise NotImplementedError

    def _evaluate_raw(self, hp_name: str, raw_temps: dict, t_ref: float) -> tuple[dict, float | None, float | None, float | None, float | None, float | None, float | None]:
        raise NotImplementedError

    def _log_iter_pipe(self, hp_name: str, state: dict, dT_val: float | None, dQ_val: float | None) -> None:
        raise NotImplementedError

    def probe_existing(self, ipk) -> tuple[list[str], list[str]]:
        param_pipes: list[str] = []
        legacy_pipes: list[str] = []
        for hp_name in self._active_pipes:
            net_probe = self._build_net(ipk, hp_name, self._built_temps[hp_name])
            is_param, rec_t = net_probe.probe_existing_temperature(ipk, self._built_temps[hp_name])
            self._is_parameterized[hp_name] = is_param
            self._built_temps[hp_name] = rec_t
            (param_pipes if is_param else legacy_pipes).append(hp_name)
        return param_pipes, legacy_pipes

    def evaluate_pipe(
        self,
        hp_name: str,
        raw_temps: dict,
        prev: dict | None,
        relaxation: float,
        dT_tol: float,
        dQ_tol: float,
    ) -> tuple[dict, dict, float | None, bool, bool]:
        t_ref = self._built_temps[hp_name]
        state, t_e, t_a, t_c, r_evap_log, r_cond_log, k_eff_log = self._evaluate_raw(hp_name, raw_temps, t_ref)
        t_vapor = float(state["T_vapor"])
        q_evap = float(state["Q_evap"])
        q_adiab = float(state["Q_adiab"])
        q_cond = float(state["Q_cond"])
        measured = bool(state["measured"])

        next_target: float | None = None
        if not measured:
            dT_val: float | None = None
            dQ_val: float | None = None
            pipe_converged = False
            t_next = t_ref
        else:
            if prev is not None and prev.get("measured"):
                dT_val = abs(t_vapor - prev["T_vapor"])
                dQ_val = max(abs(q_evap - prev["Q_evap"]), abs(q_cond - prev["Q_cond"]))
                pipe_converged = (dT_val < dT_tol) and (dQ_val < dQ_tol)
                t_base = prev["T_eval_next"]
            else:
                dT_val = abs(t_vapor - t_ref)
                dQ_val = None
                pipe_converged = False
                t_base = t_ref
            t_next = relaxation * t_vapor + (1.0 - relaxation) * t_base
            next_target = t_next

        record: dict[str, Any] = {
            "T_evap": t_e,
            "T_adiab": t_a,
            "T_cond": t_c,
            "T_vapor": t_vapor,
            "Q_evap": q_evap,
            "Q_adiab": q_adiab,
            "Q_cond": q_cond,
            "T_eval_next": t_next,
            "measured": measured,
            "converged": pipe_converged,
        }
        if "R_evap" in state:
            record["R_evap"] = state["R_evap"]
            record["R_cond"] = state["R_cond"]
            record["face_states"] = state.get("face_states")

        log_row = {
            "pipe": hp_name,
            "measured": measured,
            "converged": pipe_converged,
            "T_evap_K": t_e,
            "T_adiab_K": t_a,
            "T_cond_K": t_c,
            "T_vapor_K": t_vapor,
            "T_vapor_C": t_vapor - 273.15,
            "Q_evap_W": q_evap,
            "Q_adiab_W": q_adiab,
            "Q_cond_W": q_cond,
            "R_evap_KW": r_evap_log,
            "R_cond_KW": r_cond_log,
            "k_eff": k_eff_log,
            "dT_K": dT_val,
            "dQ_W": dQ_val,
        }
        self._log_iter_pipe(hp_name, record, dT_val, dQ_val)
        return record, log_row, next_target, measured, pipe_converged

    def plan_updates(
        self,
        next_targets: dict[str, Any],
        prev_state: dict[str, dict],
        rebuild_dT_min: float,
    ) -> tuple[list[tuple[str, Any]], list[str]]:
        to_rebuild = [
            (hp_name, t_next)
            for hp_name, t_next in next_targets.items()
            if abs(t_next - self._built_temps[hp_name]) >= rebuild_dT_min
        ]
        unchanged = [
            hp_name
            for hp_name, t_next in next_targets.items()
            if abs(t_next - self._built_temps[hp_name]) < rebuild_dT_min
        ]
        return to_rebuild, unchanged

    def is_stationary_converged(self, hp_name: str, st: dict, dT_tol: float) -> bool:
        return bool(st.get("measured") and abs(float(st["T_vapor"]) - self._built_temps[hp_name]) < dT_tol)

    def apply_update(self, ipk, hp_name: str, target: float) -> bool:
        net = self._build_net(ipk, hp_name, target)
        now_param, bnd_edited = net.update(
            ipk,
            meta_kind="temperature",
            meta_val=target,
            is_parameterized=bool(self._is_parameterized.get(hp_name, False)),
        )
        self._is_parameterized[hp_name] = now_param
        self._built_temps[hp_name] = target
        return bnd_edited

    def fallback_vapor_temp(self, hp_name: str) -> float:
        return self._built_temps[hp_name]


class _Analytical1DMode(_TempDrivenModeBase):
    """Analytical 1D single-vapor-node mode (Zuo & Faghri / Guo et al.)."""

    def __init__(self, active_pipes: dict[str, dict]) -> None:
        super().__init__(active_pipes)
        self._models: dict[str, HeatPipeResistance] = {
            hp_name: HeatPipeResistance(pcfg) for hp_name, pcfg in active_pipes.items()
        }
        self._pipe_faces: dict[str, dict[str, dict[int, float]]] = {}
        self._clean_ns_map: dict[str, dict[str, str | None]] = {}

    def resolve_geometry(self, ipk, solve_only: bool) -> None:
        claimed: dict[int, str] = {}
        ns_cache = set(list_named_selections(ipk))
        for hp_name, pcfg in self._active_pipes.items():
            sec_areas, c_ns = resolve_pipe_geometry(
                ipk,
                hp_name,
                pcfg,
                res=self._models[hp_name],
                claimed_faces=claimed,
                existing_ns=ns_cache,
            )
            self._pipe_faces[hp_name] = sec_areas
            self._clean_ns_map[hp_name] = c_ns

    def all_active_face_ids(self) -> list[int]:
        out: list[int] = []
        for sec_areas in self._pipe_faces.values():
            for fdict in sec_areas.values():
                out.extend(int(fid) for fid in fdict)
        return out

    def _build_net(self, ipk, hp_name: str, t_eval: float):
        return build_1d_network(ipk, hp_name, self._pipe_faces[hp_name], self._models[hp_name], t_eval)

    def build_initial(self, ipk) -> None:
        for hp_name in self._active_pipes:
            if delete_boundary_if_exists(ipk, hp_name):
                log(f"  [build] removed stale network '{hp_name}' before rebuilding")
            t_init = self._built_temps[hp_name]
            net = self._build_net(ipk, hp_name, t_init)
            self._is_parameterized[hp_name] = net.push(
                ipk, meta_kind="temperature", meta_val=t_init, edit_existing=False
            )
            r = self._models[hp_name].summary(t_init)
            r_wax_str = f"{r['R_wall_ax']:.2f} K/W" if r["R_wall_ax"] is not None else "off"
            r_kax_str = f"{r['R_wick_ax']:.1f} K/W" if r["R_wick_ax"] is not None else "off"
            log(
                f"  {hp_name} ({r['shape']}, T0={t_init:.1f} K): "
                f"R_evap={r['R_evap']:.3e} K/W, R_cond={r['R_cond']:.3e} K/W, "
                f"R_wall_ax={r_wax_str}, R_wick_ax={r_kax_str}, "
                f"P_real={r['P_real'] * 1e3:.2f} mm (CAD={r['P_cad'] * 1e3:.2f} mm)"
            )

    def read_temperatures(self, ipk, setup_name: str) -> dict:
        return read_section_temps(ipk, self._pipe_faces, setup_name, clean_ns_map=self._clean_ns_map)

    def _evaluate_raw(self, hp_name: str, raw_temps: dict, t_ref: float):
        sec_t = raw_temps.get(hp_name, {})
        res = self._models[hp_name]
        state = compute_pipe_state(sec_t, self._pipe_faces[hp_name], res, t_ref)
        r = res.summary(float(state["T_vapor"]))
        return (
            state,
            sec_t.get("T_evap"),
            sec_t.get("T_adiab"),
            sec_t.get("T_cond"),
            r["R_evap"],
            r["R_cond"],
            r["k_eff"],
        )

    def _log_iter_pipe(self, hp_name: str, st: dict, dT_val: float | None, dQ_val: float | None) -> None:
        log(
            f"  {hp_name}: T_evap={_fmt_k(st['T_evap'])}, T_adiab={_fmt_k(st['T_adiab'])}, "
            f"T_cond={_fmt_k(st['T_cond'])}, T_vapor={st['T_vapor']:.2f} K, "
            f"Q_evap={st['Q_evap']:.2f} W, Q_adiab={st['Q_adiab']:+.2f} W, "
            f"Q_cond={st['Q_cond']:.2f} W (dT={_fmt_tol(dT_val)}, dQ={_fmt_tol(dQ_val)})"
        )

    def summary_fields(self, hp_name: str, st: dict, t_v: float, qe: float, measured: bool) -> dict:
        r = self._models[hp_name].summary(t_v)
        return {
            "shape": r["shape"],
            "over_qmax": False,
            "R_evap_KW": r["R_evap"],
            "R_cond_KW": r["R_cond"],
            "R_wall_ax_KW": r["R_wall_ax"],
            "R_wick_ax_KW": r["R_wick_ax"],
            "k_eff": r["k_eff"],
            "Q_max_W": None,
        }


class _Face2DMode(_TempDrivenModeBase):
    """2D face-based star network mode (single massless Vapor node)."""

    def __init__(self, active_pipes: dict[str, dict]) -> None:
        super().__init__(active_pipes)
        self._models: dict[str, HeatPipe2DResistance] = {
            hp_name: HeatPipe2DResistance(pcfg) for hp_name, pcfg in active_pipes.items()
        }
        self._pipe_faces: dict[str, dict[int, float]] = {}
        self._clean_ns_map: dict[str, dict[int, str | None]] = {}

    def resolve_geometry(self, ipk, solve_only: bool) -> None:
        claimed: dict[int, str] = {}
        ns_cache = set(list_named_selections(ipk))
        for hp_name, pcfg in self._active_pipes.items():
            f_areas, c_fns = resolve_2d_pipe_geometry(
                ipk,
                hp_name,
                pcfg,
                claimed_faces=claimed,
                create_face_ns=not solve_only,
                existing_ns=ns_cache,
            )
            self._pipe_faces[hp_name] = f_areas
            self._clean_ns_map[hp_name] = c_fns

    def all_active_face_ids(self) -> list[int]:
        out: list[int] = []
        for fdict in self._pipe_faces.values():
            out.extend(int(fid) for fid in fdict)
        return out

    def _build_net(self, ipk, hp_name: str, t_eval: float):
        return build_2d_network(ipk, hp_name, self._pipe_faces[hp_name], self._models[hp_name], t_eval)

    def build_initial(self, ipk) -> None:
        for hp_name in self._active_pipes:
            if delete_boundary_if_exists(ipk, hp_name):
                log(f"  [build] removed stale network '{hp_name}' before rebuilding")
            t_init = self._built_temps[hp_name]
            net = self._build_net(ipk, hp_name, t_init)
            self._is_parameterized[hp_name] = net.push(
                ipk, meta_kind="temperature", meta_val=t_init, edit_existing=False
            )
            r2d = self._models[hp_name].summary(t_init)
            n_links, r_min, r_max = net.link_range()
            log(
                f"  {hp_name} ({r2d['shape']}, T0={t_init:.1f} K, {n_links} faces -> Vapor): "
                f"r''_tot={r2d['r_spec_total'] * 1e4:.4f} cm^2*K/W "
                f"(k_eff={r2d['k_eff']:.3f} W/mK), "
                f"R_face=[{r_min:.3e}..{r_max:.3e}] K/W"
            )

    def read_temperatures(self, ipk, setup_name: str) -> dict:
        return read_2d_face_temps(ipk, self._pipe_faces, setup_name, clean_face_ns_map=self._clean_ns_map)

    def _evaluate_raw(self, hp_name: str, raw_temps: dict, t_ref: float):
        res_2d = self._models[hp_name]
        state = compute_2d_pipe_state(raw_temps.get(hp_name, {}), self._pipe_faces[hp_name], res_2d, t_ref)
        r2d = res_2d.summary(float(state["T_vapor"]))
        return (
            state,
            state["T_evap"],
            None,
            state["T_cond"],
            state["R_evap"],
            state["R_cond"],
            r2d["k_eff"],
        )

    def _log_iter_pipe(self, hp_name: str, st: dict, dT_val: float | None, dQ_val: float | None) -> None:
        fstates = st.get("face_states") or {}
        f_brief = ", ".join(f"f{fid}({fs['Q_W']:+.2f}W,{fs['T_K']:.1f}K)" for fid, fs in fstates.items())
        log(
            f"  {hp_name} (2D): T_evap={_fmt_k(st['T_evap'])}, T_cond={_fmt_k(st['T_cond'])}, "
            f"T_vapor={st['T_vapor']:.2f} K, Q={st['Q_evap']:.2f} W "
            f"(dT={_fmt_tol(dT_val)}, dQ={_fmt_tol(dQ_val)})"
            + (f" [{f_brief}]" if f_brief else "")
        )

    def summary_fields(self, hp_name: str, st: dict, t_v: float, qe: float, measured: bool) -> dict:
        r2d = self._models[hp_name].summary(t_v)
        return {
            "shape": r2d["shape"],
            "over_qmax": False,
            "R_evap_KW": st.get("R_evap"),
            "R_cond_KW": st.get("R_cond"),
            "R_wall_ax_KW": None,
            "R_wick_ax_KW": None,
            "k_eff": r2d["k_eff"],
            "Q_max_W": None,
        }


class _EmpiricalMode:
    """Empirical dT(Q) characteristic curve mode (Evap <-> Core <-> Cond + optional Adiab)."""

    def __init__(self, active_pipes: dict[str, dict]) -> None:
        self._active_pipes = active_pipes
        self._models: dict[str, EmpiricalHeatPipeCurve] = {
            hp_name: EmpiricalHeatPipeCurve(pcfg) for hp_name, pcfg in active_pipes.items()
        }
        self._fallback_temps: dict[str, float] = {
            hp_name: float(pcfg["initial_temperature"])
            for hp_name, pcfg in active_pipes.items()
        }
        self._pipe_faces: dict[str, dict[str, dict[int, float]]] = {}
        self._clean_ns_map: dict[str, dict[str, str | None]] = {}
        self._built_r: dict[str, float] = {}
        self._built_ef: dict[str, float | None] = {}
        self._is_parameterized: dict[str, bool] = {}

    def resolve_geometry(self, ipk, solve_only: bool) -> None:
        claimed: dict[int, str] = {}
        ns_cache = set(list_named_selections(ipk))
        for hp_name, pcfg in self._active_pipes.items():
            sec_areas, c_ns = resolve_pipe_geometry(
                ipk,
                hp_name,
                pcfg,
                res=None,
                claimed_faces=claimed,
                existing_ns=ns_cache,
            )
            self._pipe_faces[hp_name] = sec_areas
            self._clean_ns_map[hp_name] = c_ns

    def all_active_face_ids(self) -> list[int]:
        out: list[int] = []
        for sec_areas in self._pipe_faces.values():
            for fdict in sec_areas.values():
                out.extend(int(fid) for fid in fdict)
        return out

    def probe_existing(self, ipk) -> tuple[list[str], list[str]]:
        param_pipes: list[str] = []
        legacy_pipes: list[str] = []
        for hp_name in self._active_pipes:
            curve = self._models[hp_name]
            q0 = curve.initial_power_w()
            r_probe = curve.r_total(q0)
            ef_probe = curve.evap_fraction(q0)
            net_probe = build_empirical_network(ipk, hp_name, self._pipe_faces[hp_name], r_probe, evap_frac=ef_probe)
            is_param, rec_r, rec_ef = net_probe.probe_existing_empirical(
                ipk, r_probe, ef_probe, curve.has_evap_split_curve()
            )
            self._is_parameterized[hp_name] = is_param
            self._built_r[hp_name] = rec_r
            self._built_ef[hp_name] = rec_ef
            (param_pipes if is_param else legacy_pipes).append(hp_name)
        return param_pipes, legacy_pipes

    def build_initial(self, ipk) -> None:
        for hp_name in self._active_pipes:
            if delete_boundary_if_exists(ipk, hp_name):
                log(f"  [build] removed stale network '{hp_name}' before rebuilding")
            curve = self._models[hp_name]
            q_init = curve.initial_power_w()
            r_init = curve.r_total(q_init)
            ef_init = curve.evap_fraction(q_init)
            self._built_r[hp_name] = r_init
            self._built_ef[hp_name] = ef_init
            net = build_empirical_network(ipk, hp_name, self._pipe_faces[hp_name], r_init, evap_frac=ef_init)
            self._is_parameterized[hp_name] = net.push(
                ipk, meta_kind="resistance", meta_val=r_init, edit_existing=False
            )
            er = compute_empirical_resistances(r_init, self._pipe_faces[hp_name], evap_frac=ef_init)
            q_min, q_max = curve.q_bounds()
            r_adiab_log = f", R_adiab={er['R_adiab']:.3e}" if er["R_adiab"] is not None else ""
            split_log = f", split={er['evap_frac'] * 100:.0f}%/{(1.0 - er['evap_frac']) * 100:.0f}%"
            log(
                f"  {hp_name} (empirical, {curve.point_count()} pts "
                f"[{q_min:.1f}..{q_max:.1f} W], Q0={q_init:.1f} W): "
                f"R_tot={er['R_tot']:.3e} K/W "
                f"(R_evap={er['R_evap']:.3e}{r_adiab_log}, R_cond={er['R_cond']:.3e}{split_log})"
            )

    def read_temperatures(self, ipk, setup_name: str) -> dict:
        return read_section_temps(ipk, self._pipe_faces, setup_name, clean_ns_map=self._clean_ns_map)

    def evaluate_pipe(
        self,
        hp_name: str,
        raw_temps: dict,
        prev: dict | None,
        relaxation: float,
        dT_tol: float,
        dQ_tol: float,
    ) -> tuple[dict, dict, tuple[float, float | None] | None, bool, bool]:
        sec_t = raw_temps.get(hp_name, {})
        t_e = sec_t.get("T_evap")
        t_a = sec_t.get("T_adiab")
        t_c = sec_t.get("T_cond")
        curve = self._models[hp_name]
        r_cur = self._built_r[hp_name]
        ef_cur = self._built_ef.get(hp_name)
        state = compute_empirical_pipe_state(
            sec_t,
            self._pipe_faces[hp_name],
            r_cur,
            t_fallback=self._fallback_temps[hp_name],
            evap_frac=ef_cur,
        )
        t_vapor = float(state["T_vapor"])
        q_evap = float(state["Q_evap"])
        q_adiab = float(state["Q_adiab"])
        q_cond = float(state["Q_cond"])
        q_pipe = float(state["Q_pipe"])
        measured = bool(state["measured"])

        curve_err_k = 0.0
        step_dr_k = 0.0
        r_next = r_cur
        ef_next = ef_cur
        next_target: tuple[float, float | None] | None = None

        if not measured:
            dT_val: float | None = None
            dQ_val: float | None = None
            pipe_converged = False
        else:
            dt_cfd = abs(t_e - t_c)
            prev_q = prev["Q_pipe"] if (prev is not None and prev.get("measured")) else None
            prev_dt = (
                abs(prev["T_evap"] - prev["T_cond"])
                if (prev is not None and prev.get("measured"))
                else None
            )
            r_raw, q_star = curve.target_operating_point(q_pipe, dt_cfd, prev_q=prev_q, prev_dt=prev_dt)
            r_next = (r_cur ** (1.0 - relaxation)) * (r_raw ** relaxation)
            q_min, _ = curve.q_bounds()
            q_scale = max(abs(q_pipe), q_min)
            ef_err_k = 0.0
            ef_step_k = 0.0
            if curve.has_evap_split_curve():
                ef_raw = curve.evap_fraction(q_star)
                if ef_cur is not None and ef_raw is not None:
                    ef_next = (1.0 - relaxation) * ef_cur + relaxation * ef_raw
                    ef_err_k = q_scale * r_cur * abs(ef_raw - ef_cur)
                    ef_step_k = q_scale * r_cur * abs(ef_next - ef_cur)
                else:
                    ef_next = ef_raw
            curve_err_k = max(q_scale * abs(r_raw - r_cur), ef_err_k)
            step_dr_k = max(q_scale * abs(r_next - r_cur), ef_step_k)
            if prev is not None and prev.get("measured"):
                dT_val = abs(t_vapor - prev["T_vapor"])
                dQ_val = max(abs(q_evap - prev["Q_evap"]), abs(q_cond - prev["Q_cond"]))
                pipe_converged = (dT_val < dT_tol) and (dQ_val < dQ_tol) and (curve_err_k < dT_tol)
            else:
                dT_val = curve_err_k
                dQ_val = None
                pipe_converged = False
            next_target = (r_next, ef_next)

        record = {
            "T_evap": t_e,
            "T_adiab": t_a,
            "T_cond": t_c,
            "T_vapor": t_vapor,
            "Q_evap": q_evap,
            "Q_adiab": q_adiab,
            "Q_cond": q_cond,
            "Q_pipe": q_pipe,
            "R_built": r_cur,
            "R_next": r_next,
            "evap_frac_built": ef_cur,
            "evap_frac_next": ef_next,
            "curve_err_K": curve_err_k,
            "step_dR_K": step_dr_k,
            "measured": measured,
            "converged": pipe_converged,
        }
        er = compute_empirical_resistances(r_cur, self._pipe_faces[hp_name], evap_frac=ef_cur)
        log_row = {
            "pipe": hp_name,
            "measured": measured,
            "converged": pipe_converged,
            "T_evap_K": t_e,
            "T_adiab_K": t_a,
            "T_cond_K": t_c,
            "T_vapor_K": t_vapor,
            "T_vapor_C": t_vapor - 273.15,
            "Q_evap_W": q_evap,
            "Q_adiab_W": q_adiab,
            "Q_cond_W": q_cond,
            "R_evap_KW": er["R_evap"],
            "R_cond_KW": er["R_cond"],
            "k_eff": None,
            "dT_K": dT_val,
            "dQ_W": dQ_val,
        }
        log(
            f"  {hp_name}: T_evap={_fmt_k(t_e)}, T_adiab={_fmt_k(t_a)}, T_cond={_fmt_k(t_c)}, "
            f"T_core={t_vapor:.2f} K, Q_evap={q_evap:.2f} W, Q_adiab={q_adiab:+.2f} W, "
            f"Q_cond={q_cond:.2f} W, R_tot={r_cur:.4e} K/W "
            f"(dT={_fmt_tol(dT_val)}, dQ={_fmt_tol(dQ_val)})"
        )
        return record, log_row, next_target, measured, pipe_converged

    def plan_updates(
        self,
        next_targets: dict[str, Any],
        prev_state: dict[str, dict],
        rebuild_dT_min: float,
    ) -> tuple[list[tuple[str, Any]], list[str]]:
        to_rebuild = [
            (hp_name, target)
            for hp_name, target in next_targets.items()
            if prev_state[hp_name]["step_dR_K"] >= rebuild_dT_min
        ]
        unchanged = [
            hp_name
            for hp_name in next_targets
            if prev_state[hp_name]["step_dR_K"] < rebuild_dT_min
        ]
        return to_rebuild, unchanged

    def is_stationary_converged(self, hp_name: str, st: dict, dT_tol: float) -> bool:
        return bool(st.get("measured") and st.get("curve_err_K", 1e9) < dT_tol)

    def apply_update(self, ipk, hp_name: str, target: tuple[float, float | None]) -> bool:
        r_next, ef_next = target
        net = build_empirical_network(ipk, hp_name, self._pipe_faces[hp_name], r_next, evap_frac=ef_next)
        now_param, bnd_edited = net.update(
            ipk,
            meta_kind="resistance",
            meta_val=r_next,
            is_parameterized=bool(self._is_parameterized.get(hp_name, False)),
        )
        self._is_parameterized[hp_name] = now_param
        self._built_r[hp_name] = r_next
        self._built_ef[hp_name] = ef_next
        return bnd_edited

    def fallback_vapor_temp(self, hp_name: str) -> float:
        return self._fallback_temps[hp_name]

    def summary_fields(self, hp_name: str, st: dict, t_v: float, qe: float, measured: bool) -> dict:
        curve = self._models[hp_name]
        _, q_max = curve.q_bounds()
        over_qmax = bool(measured and abs(qe) > q_max * 1.001)
        if over_qmax:
            log(
                f"[warn] {hp_name}: |Q_evap|={abs(qe):.2f} W exceeds max experimental "
                f"curve power Q_max={q_max:.2f} W (possible dryout)!"
            )
        er = compute_empirical_resistances(
            self._built_r[hp_name], self._pipe_faces[hp_name], evap_frac=self._built_ef.get(hp_name)
        )
        return {
            "shape": "empirical",
            "over_qmax": over_qmax,
            "R_evap_KW": er["R_evap"],
            "R_cond_KW": er["R_cond"],
            "R_wall_ax_KW": None,
            "R_wick_ax_KW": None,
            "k_eff": None,
            "Q_max_W": q_max,
        }


def _create_mode_handler(mode: str, active_pipes: dict[str, dict]):
    if mode == "empirical":
        return _EmpiricalMode(active_pipes)
    if mode == "2d":
        return _Face2DMode(active_pipes)
    return _Analytical1DMode(active_pipes)


# ---------------------------------------------------------------------------
# Bulk NS expansion & continuation-setup solve helper
# ---------------------------------------------------------------------------


def _expand_bulk_named_selections(ipk, cfg: dict, mode: str) -> tuple[dict[str, dict], list[str]]:
    bulk_cfg = cfg.get("bulk_named_selections") or {}
    if mode == "2d":
        split_res = split_bulk_2d_named_selections(
            ipk,
            faces_ns=str(bulk_cfg["faces"]),
            ns_pattern=str(cfg.get("ns_2d_pattern", "NS_{PIPE}")),
            create_ns_in_aedt=bool(bulk_cfg.get("create_ns_in_aedt", True)),
        )
    else:
        split_res = split_bulk_named_selections(
            ipk,
            evap_ns=str(bulk_cfg["evap"]),
            cond_ns=str(bulk_cfg["cond"]),
            adiab_ns=bulk_cfg.get("adiab"),
            ns_pattern=str(cfg.get("ns_pattern", "NS_{SEC}_{PIPE}")),
            create_ns_in_aedt=bool(bulk_cfg.get("create_ns_in_aedt", True)),
        )

    eff_cfg = copy.deepcopy(cfg)
    pipes_dict = eff_cfg.setdefault("pipes", {})
    bulk_preset = bulk_cfg.get("preset")
    for hp_name, sec_map in split_res["pipes"].items():
        if hp_name in pipes_dict:
            pipes_dict[hp_name]["named_selections"] = dict(sec_map)
        else:
            new_entry: dict = {"enabled": True, "named_selections": dict(sec_map)}
            if bulk_preset:
                new_entry["preset"] = bulk_preset
            pipes_dict[hp_name] = new_entry
    if split_res["incomplete_bodies"]:
        log(f"  [warn] bulk NS skipped incomplete bodies: {split_res['incomplete_bodies']}")
    log(f"  [bulk-ns] split into {len(split_res['pipes'])} pipe(s): {list(split_res['pipes'].keys())}")
    return normalize_pipe_configs(eff_cfg)


def _build_final_summary(active_pipes: dict[str, dict], handler, prev_state: dict[str, dict]) -> list[dict]:
    summary_rows: list[dict] = []
    tot_qe = tot_qa = tot_qc = 0.0
    n_conv = 0
    for hp_name in active_pipes:
        st = prev_state.get(hp_name, {})
        measured = bool(st.get("measured", False))
        converged = bool(st.get("converged", False))
        if converged:
            n_conv += 1
        t_e = st.get("T_evap")
        t_a = st.get("T_adiab")
        t_c = st.get("T_cond")
        t_v = float(st.get("T_vapor", handler.fallback_vapor_temp(hp_name)))
        qe = float(st.get("Q_evap", 0.0))
        qa = float(st.get("Q_adiab", 0.0))
        qc = float(st.get("Q_cond", 0.0))
        if measured:
            tot_qe += qe
            tot_qa += qa
            tot_qc += qc
        reverse_flow = bool(measured and qe < -1e-6)
        if reverse_flow:
            log(f"[warn] {hp_name}: reverse heat flow detected (Q_evap={qe:.2f} W < 0, T_cond > T_evap)")
        r_eff = (
            (t_e - t_c) / qe
            if (measured and t_e is not None and t_c is not None and abs(qe) > 1e-9)
            else None
        )
        mode_fields = handler.summary_fields(hp_name, st, t_v, qe, measured)
        summary_rows.append(
            {
                "pipe": hp_name,
                "shape": mode_fields["shape"],
                "measured": measured,
                "converged": converged,
                "reverse_flow": reverse_flow,
                "over_qmax": mode_fields["over_qmax"],
                "T_evap_C": (t_e - 273.15) if t_e is not None else None,
                "T_adiab_C": (t_a - 273.15) if t_a is not None else None,
                "T_cond_C": (t_c - 273.15) if t_c is not None else None,
                "T_vapor_C": t_v - 273.15,
                "T_vapor_K": t_v,
                "Q_evap_W": qe,
                "Q_adiab_W": qa,
                "Q_cond_W": qc,
                "R_eff_KW": r_eff,
                "R_evap_KW": mode_fields["R_evap_KW"],
                "R_cond_KW": mode_fields["R_cond_KW"],
                "R_wall_ax_KW": mode_fields["R_wall_ax_KW"],
                "R_wick_ax_KW": mode_fields["R_wick_ax_KW"],
                "k_eff": mode_fields["k_eff"],
                "Q_max_W": mode_fields["Q_max_W"],
            }
        )

    log(
        f"[summary] pipes={len(active_pipes)} (converged={n_conv}/{len(active_pipes)}), "
        f"total Q_evap={tot_qe:.2f} W, Q_adiab={tot_qa:+.2f} W, Q_cond={tot_qc:.2f} W"
    )
    return summary_rows


# ---------------------------------------------------------------------------
# Main coupled iterative runner
# ---------------------------------------------------------------------------


def _run_with_ipk(
    ipk,
    cfg: dict,
    write_dir: str,
    iterations: int | None,
    build_only: bool,
    solve_only: bool,
    sleep_fn: Callable[[float], None],
) -> list[dict]:
    setup_name = str(cfg.get("setup", "Setup1")).split(":")[0].strip()
    save_project_on_finish = bool(cfg.get("save_project", False))
    mode = get_calc_mode(cfg)
    bulk_cfg = cfg.get("bulk_named_selections")
    has_bulk = (
        (mode == "2d" and isinstance(bulk_cfg, dict) and bool(bulk_cfg.get("faces")))
        or (mode != "2d" and isinstance(bulk_cfg, dict) and bool(bulk_cfg.get("evap")) and bool(bulk_cfg.get("cond")))
    )

    log(f"[attach] connected to project={ipk.project_name!r} design={ipk.design_name!r} mode={mode!r}")
    warn_if_stale_asol_semaphore(ipk)

    if has_bulk:
        active_pipes, disabled_pipes = _expand_bulk_named_selections(ipk, cfg, mode)
    else:
        active_pipes, disabled_pipes = normalize_pipe_configs(cfg)

    existing_setups = list(getattr(ipk, "setup_names", None) or [])
    if setup_name.endswith(ITER_SETUP_SUFFIX):
        cand_base = setup_name[: -len(ITER_SETUP_SUFFIX)]
        if cand_base in existing_setups:
            setup_name = cand_base
    iter_setup_name = f"{setup_name}{ITER_SETUP_SUFFIX}"
    if delete_setup_if_exists(ipk, iter_setup_name):
        log(f"  [setup] removed stale helper setup '{iter_setup_name}'")

    for hp_name in disabled_pipes:
        if solve_only:
            log(f"  [skip] {hp_name}: disabled in config (left untouched in Solve Only mode)")
        elif delete_boundary_if_exists(ipk, hp_name):
            log(f"  [skip] {hp_name}: disabled in config; removed existing network")
        else:
            log(f"  [skip] {hp_name}: disabled in config")

    if not active_pipes:
        if save_project_on_finish:
            sleep_fn(1.0)
            ipk.save_project()
        log("[done] no enabled pipes in config; nothing to build or solve.")
        return []

    handler = _create_mode_handler(mode, active_pipes)
    handler.resolve_geometry(ipk, solve_only=solve_only)

    if solve_only:
        missing_bnds = [hp_name for hp_name in active_pipes if not boundary_exists(ipk, hp_name)]
        if missing_bnds:
            raise RuntimeError(
                f"Solve Only requires existing Network boundaries in Icepak, but missing: "
                f"{missing_bnds}. Run 'Build Only' or 'Build & Solve' first."
            )
        param_pipes, legacy_pipes = handler.probe_existing(ipk)
        log(
            f"[solve-only] verified {len(active_pipes)} existing network(s) in Icepak "
            f"(parameterized: {param_pipes}, legacy: {legacy_pipes}); skipping initial build."
        )
    else:
        log(f"[build] configuring {len(active_pipes)} active network(s) ({mode} mode)")
        handler.build_initial(ipk)
        all_face_ids = handler.all_active_face_ids()
        pipe_objects = resolve_owning_objects(ipk, all_face_ids)
        warn_if_pipes_solve_inside(ipk, pipe_objects)
        apply_pipe_mesh_refinement(
            ipk,
            cfg.get("mesh_refinement"),
            pipe_objects=pipe_objects,
            face_ids=all_face_ids,
        )

    if build_only:
        if save_project_on_finish:
            sleep_fn(1.0)
            ipk.save_project()
        log("[build-only] networks created; not solving. Exiting.")
        return []

    conv = cfg.get("convergence", {})
    n_iter = int(iterations if iterations is not None else conv.get("n_max_iter", 10))
    dT_tol = float(conv.get("dT_tol", 0.5))
    dQ_tol = float(conv.get("dQ_tol", 1.0))
    relaxation = float(conv.get("relaxation", 1.0))
    if not (0.0 < relaxation <= 1.0):
        raise ValueError(f"convergence.relaxation must be in (0, 1], got {relaxation}")
    rebuild_dT_min = float(conv.get("rebuild_dT_min", 0.05))
    if rebuild_dT_min < 0.0:
        raise ValueError(f"convergence.rebuild_dT_min must be >= 0, got {rebuild_dT_min}")

    frozen_flow = bool(conv.get("frozen_flow", cfg.get("frozen_flow", True)))
    continue_from_previous = bool(conv.get("continue_from_previous", cfg.get("continue_from_previous", True))) or frozen_flow

    log_rows: list[dict] = []
    prev_state: dict[str, dict] = {}
    baseline_flow_valid = False
    baseline_params: dict[str, str] = {}
    reuse_solved_base_iter1 = False
    iter_setup_ready = False
    iter_setup_frozen = False

    if solve_only:
        solved_base_vars = get_solved_setup_variations(ipk, setup_name)
        if solved_base_vars:
            cur_nom = snapshot_nominal_variation(ipk)
            matching_schema = [sv for sv in solved_base_vars if set(sv.keys()) == set(cur_nom.keys())]
            matched_var = next((sv for sv in reversed(matching_schema) if sv == cur_nom), None)
            if matched_var is not None:
                baseline_params = dict(matched_var)
                baseline_flow_valid = True
                reuse_solved_base_iter1 = True
                log(
                    f"[solve-only] '{setup_name}' already has a valid solution for the current variation; "
                    f"reusing solved baseline on iter 1 (no remesh)."
                )
            elif continue_from_previous and matching_schema:
                baseline_params = dict(matching_schema[-1])
                baseline_flow_valid = True
                log(
                    f"[solve-only] '{setup_name}' already has a solved baseline ({len(baseline_params)} var(s)); "
                    f"restarting directly via '{iter_setup_name}' to preserve existing mesh & flow."
                )

    for it in range(1, n_iter + 1):
        active_solve_setup = setup_name
        if it == 1 and reuse_solved_base_iter1:
            log(f"[iter {it}/{n_iter}] reusing existing solved {setup_name} (mesh & baseline preserved)")
            iter_setup_ready = False
        elif not continue_from_previous or not baseline_flow_valid:
            baseline_params = snapshot_nominal_variation(ipk)
            tag = "full Flow + Temperature baseline" if (it == 1 or not baseline_flow_valid) else "direct solve, mesh preserved"
            log(f"[iter {it}/{n_iter}] solving {setup_name} ({tag})")
            ipk.analyze_setup(setup_name)
            baseline_flow_valid = True
            iter_setup_ready = False
        else:
            if not iter_setup_ready:
                ok_prep, eff_frozen = prepare_continuation_setup(
                    ipk,
                    setup_name,
                    iter_setup_name,
                    baseline_params,
                    frozen_flow=frozen_flow,
                    setup_convergence=conv.get("iter_setup_convergence") or {},
                )
                if ok_prep:
                    iter_setup_ready = True
                    iter_setup_frozen = eff_frozen
                else:
                    log(
                        f"  [warn] continuation setup unavailable; falling back to direct solve on '{setup_name}' "
                        f"(mesh preserved via parameterized links)."
                    )
                    continue_from_previous = False

            if iter_setup_ready:
                ff_label = "Frozen Flow" if iter_setup_frozen else "warm-start Flow + Temp"
                log(f"[iter {it}/{n_iter}] solving {iter_setup_name} (continue from {setup_name} + {ff_label})")
                try:
                    if ipk.analyze_setup(iter_setup_name) is False:
                        raise RuntimeError(f"analyze_setup('{iter_setup_name}') returned False")
                    active_solve_setup = iter_setup_name
                except Exception as exc:
                    log(
                        f"  [warn] continuation solve '{iter_setup_name}' failed ({exc}); "
                        f"falling back to direct solve on '{setup_name}' (mesh preserved)."
                    )
                    delete_setup_if_exists(ipk, iter_setup_name)
                    iter_setup_ready = False
                    continue_from_previous = False
                    active_solve_setup = setup_name
                    ipk.analyze_setup(setup_name)
            else:
                log(f"[iter {it}/{n_iter}] solving {setup_name} (direct solve, mesh preserved)")
                ipk.analyze_setup(setup_name)

        raw_temps = handler.read_temperatures(ipk, active_solve_setup)
        measured_count = 0
        all_measured_converged = True
        next_targets: dict[str, Any] = {}

        for hp_name in active_pipes:
            record, log_row, target, measured, pipe_conv = handler.evaluate_pipe(
                hp_name, raw_temps, prev_state.get(hp_name), relaxation, dT_tol, dQ_tol
            )
            prev_state[hp_name] = record
            log_rows.append({"iter": it, **log_row})
            if measured:
                measured_count += 1
                all_measured_converged = all_measured_converged and pipe_conv
                if target is not None:
                    next_targets[hp_name] = target

        if measured_count == 0:
            log("[warn] could not read face temperatures for any pipe; stopping without convergence.")
            break
        if all_measured_converged:
            if measured_count < len(active_pipes):
                log(
                    f"[warn] {len(active_pipes) - measured_count} pipe(s) could not be measured; "
                    f"all {measured_count} measured pipe(s) converged."
                )
            else:
                log(f"[iter] all {measured_count} active pipe(s) converged; keeping solved networks intact.")
            break
        if it == n_iter:
            log(f"[iter] reached max iterations ({n_iter}); keeping last solved networks.")
            break

        to_rebuild, unchanged = handler.plan_updates(next_targets, prev_state, rebuild_dT_min)
        if not to_rebuild:
            for hp_name in active_pipes:
                st = prev_state.get(hp_name)
                if st and handler.is_stationary_converged(hp_name, st, dT_tol):
                    st["converged"] = True
                    for row in reversed(log_rows):
                        if row["iter"] == it and row["pipe"] == hp_name:
                            row["converged"] = True
                            break
            log("[iter] resistance updates below rebuild_dT_min for all pipes; keeping solved networks.")
            break

        sleep_fn(0.3)
        updated_vars: list[str] = []
        rebuilt_bnds: list[str] = []
        any_boundary_edited = False
        for hp_name, target in to_rebuild:
            bnd_edited = handler.apply_update(ipk, hp_name, target)
            if bnd_edited:
                any_boundary_edited = True
                rebuilt_bnds.append(hp_name)
            else:
                updated_vars.append(hp_name)

        if any_boundary_edited:
            baseline_flow_valid = False
            iter_setup_ready = False
            delete_setup_if_exists(ipk, iter_setup_name)

        skip_note = f" (skipped unchanged: {unchanged})" if unchanged else ""
        if updated_vars and not rebuilt_bnds:
            log(f"  [update] updated link variables in-place (mesh & baseline preserved): {updated_vars}{skip_note}")
        elif rebuilt_bnds and not updated_vars:
            log(f"  [rebuild] updated network boundaries (mesh preserved): {rebuilt_bnds}{skip_note}")
        else:
            log(f"  [update] variables: {updated_vars}, boundaries: {rebuilt_bnds}{skip_note}")

    summary_rows = _build_final_summary(active_pipes, handler, prev_state)
    out_cfg = cfg.get("output", {})
    write_csv(resolve_out_path(out_cfg.get("log", "results/iter_log.csv"), write_dir), log_rows)
    write_csv(resolve_out_path(out_cfg.get("summary", "results/pipes_summary.csv"), write_dir), summary_rows)
    if save_project_on_finish:
        sleep_fn(1.0)
        ipk.save_project()
    log("[done] networks configured and iterated.")
    return summary_rows


def run(
    cfg: dict,
    iterations: int | None = None,
    build_only: bool | None = None,
    solve_only: bool | None = None,
    log_callback: Callable[[str], None] | None = None,
    ipk: Any | None = None,
    write_dir: str | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict]:
    """Attach to Icepak (unless ``ipk`` is supplied), build networks, and iterate to convergence."""
    eff_build_only = bool(cfg.get("build_only", False)) if build_only is None else bool(build_only)
    eff_solve_only = bool(cfg.get("solve_only", False)) if solve_only is None else bool(solve_only)
    if eff_build_only and eff_solve_only:
        raise ValueError("Cannot enable both build_only and solve_only.")
    get_calc_mode(cfg)

    eff_write_dir = resolve_write_dir(write_dir)
    log_path = os.path.join(eff_write_dir, "hp_network.log")
    with get_logger().session(log_file=log_path, callback=log_callback):
        log(f"[attach] log file: {log_path}")
        if ipk is not None:
            return _run_with_ipk(
                ipk,
                cfg,
                eff_write_dir,
                iterations=iterations,
                build_only=eff_build_only,
                solve_only=eff_solve_only,
                sleep_fn=sleep_fn,
            )

        log("[attach] connecting to the active Icepak design ...")
        with attach_icepak(project=cfg.get("project"), design=cfg.get("design")) as attached_ipk:
            return _run_with_ipk(
                attached_ipk,
                cfg,
                eff_write_dir,
                iterations=iterations,
                build_only=eff_build_only,
                solve_only=eff_solve_only,
                sleep_fn=sleep_fn,
            )


def _run_as_entry_script() -> bool:
    """True when executed as a script (including AEDT's runpy / exec runners)."""
    return __name__ in ("__main__", "<run_path>", "<string>")


def _parse_cli_args(argv: list[str] | None, default_config: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ansys Icepak heat-pipe resistance network solver.")
    parser.add_argument("--config", default=default_config, help="Path to JSON configuration file.")
    parser.add_argument("--write-dir", default=None, help="Directory for logs and relative CSV outputs.")
    parser.add_argument("--build-only", action="store_true", help="Only build networks without solving.")
    parser.add_argument("--solve-only", action="store_true", help="Skip initial build; iterate existing networks.")
    parser.add_argument("--iterations", type=int, default=None, help="Override max coupled iterations.")
    parser.add_argument(
        "--result-json",
        default=None,
        help="Optional path to write structured JSON run results for GUI subprocess coordination.",
    )
    args, _unknown = parser.parse_known_args(argv)
    return args


def _write_result_json(path: str | None, payload: dict[str, Any]) -> None:
    if not path:
        return
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f)
    except Exception as exc:
        print(f"[hp_network] WARNING: could not write result JSON '{path}': {exc}", flush=True)


def main(config_name: str = "hp_config.json", argv: list[str] | None = None) -> int:
    args = _parse_cli_args(argv, default_config=config_name)
    eff_write_dir = resolve_write_dir(args.write_dir)
    log_path = os.path.join(eff_write_dir, "hp_network.log")
    logger = get_logger()

    cfg_path = args.config
    if not os.path.exists(cfg_path):
        alt = os.path.join(_script_dir(), cfg_path)
        if os.path.exists(alt):
            cfg_path = alt

    with logger.session(log_file=log_path):
        logger.reset_file()
        log(f"[hp_network] starting, cwd={os.getcwd()}")
        log(f"[hp_network] config resolves to: {os.path.abspath(cfg_path)}")
        try:
            cfg = load_config(cfg_path)
            rows = run(
                cfg,
                iterations=args.iterations,
                build_only=(True if args.build_only else None),
                solve_only=(True if args.solve_only else None),
                write_dir=eff_write_dir,
            )
            _write_result_json(args.result_json, {"ok": True, "rows": rows})
            return 0
        except Exception as exc:
            tb = traceback.format_exc()
            log(f"[hp_network] FAILED: {exc}")
            logger.append_raw("\n[hp_network] TRACEBACK:\n" + tb + "\n")
            print(tb, flush=True)
            _write_result_json(args.result_json, {"ok": False, "error": str(exc), "traceback": tb})
            return 1


if _run_as_entry_script():
    rc = main()
    if rc:
        sys.exit(rc)
