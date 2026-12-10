#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
hp_network.py
=============
PyAEDT script for Ansys Icepak (executed from the active AEDT window):
builds "Network" thermal boundary conditions for heat pipes modelled as a
lumped resistance network.

The resistance model follows Zuo & Faghri (1998) — "A network thermodynamic
analysis of the heat pipe" — and Guo et al. (2022) — "An Improved Model of the
Heat Pipe Based on the Network Method":

    * 3-section, 3-layer node topology (evap / adiab / cond), per section:
        section faces --R_wall/2 (split by area)--> Wall<sec>
                      --(R_wall/2 + R_wick/2)-----> Wick<sec>
                      --R_wick/2------------------> Vapor<sec>
    * Axial:  wall nodes joined by calculated axial wall resistance R_wall_ax,
              wick nodes joined by calculated axial wick resistance R_wick_ax,
              vapor nodes joined by near-isothermal links (~1e-6 K/W).
    * Supports both rounded-rectangle (flattened) heat pipes mapped onto sharp
      rectangular boxes in CFD (``width``, ``height``, ``r_corner``, ``t_wall``,
      ``t_wick``) and circular pipes (``r_wall_out``, ``r_wall_in``, ``r_vapor``).
    * Both evaporator, adiabatic, and condenser faces are floating and exchange
      heat with the surrounding CFD mesh; the network only adds the pipe's
      internal resistance path between them.

The effective (porous-liquid) conductivity of the wick uses the Zuo & Faghri
correlation (Eq. 21, screen wick):

    k_eff = k_l * ( (k_l + k_s) - (1-phi)*(k_l - k_s) )
                  / ( (k_l + k_s) + (1-phi)*(k_l - k_s) )

Because k_l depends on operating temperature, the iterative loop reads the
surface-averaged face temperatures (evap, adiab, cond) via Icepak Fields Summary
(``ipk.post.evaluate_faces_quantity``), solves the exact nodal Kirchhoff balance
for Q_evap, Q_adiab, Q_cond, and T_vapor, re-evaluates temperature-dependent
resistances, and re-solves until convergence.
"""

from __future__ import annotations

import copy
import csv
import datetime
import json
import math
import os
import re
import tempfile
import time
import traceback
from typing import Callable

# NOTE: PyAEDT is imported lazily inside run() so the pure math/config helpers
# can be imported and unit-tested without a live AEDT install.


def _script_dir() -> str:
    """Directory of this script, robust to exec(open(...).read()) inside AEDT's
    Python window where ``__file__`` may be undefined."""
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:
        return os.getcwd()


def _resolve_write_dir() -> str:
    """Return a writable base directory for logs and CSV outputs."""
    probes = [_script_dir(), os.getcwd(), tempfile.gettempdir()]
    probe_file = ".hp_write_test"
    for cand in probes:
        try:
            os.makedirs(cand, exist_ok=True)
            fpath = os.path.join(cand, probe_file)
            with open(fpath, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(fpath)
            return cand
        except Exception:
            continue
    return tempfile.gettempdir()


_LOG_FILE = os.path.join(_resolve_write_dir(), "hp_network.log")
_LOG_CALLBACK: Callable[[str], None] | None = None


def _log(msg: str) -> None:
    """Print to stdout, append to the log file, and forward to GUI callback if set."""
    print(msg, flush=True)
    try:
        with open(_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}\n")
    except Exception as exc:
        print(f"[hp_network] WARNING: could not write log '{_LOG_FILE}': {exc}", flush=True)
    if _LOG_CALLBACK is not None:
        try:
            _LOG_CALLBACK(msg)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Unit helpers (SI)
# ---------------------------------------------------------------------------


def _parse_str_unit(value: str) -> tuple[float, str]:
    """Split a string like '12.5mm' into (magnitude, unit)."""
    m = re.match(r"^\s*([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*([a-zA-Z_%]*)", str(value))
    if not m:
        raise ValueError(f"Cannot parse dimension value: {value!r}")
    return float(m.group(1)), (m.group(2) or "")


_LEN_SI = {
    "": 1.0,
    "m": 1.0,
    "meter": 1.0,
    "mm": 1e-3,
    "cm": 1e-2,
    "um": 1e-6,
    "micron": 1e-6,
    "nm": 1e-9,
    "mil": 2.54e-5,
    "in": 0.0254,
    "ft": 0.3048,
}


def to_meter(value) -> float:
    """Return length in metres from a float or a '12.5mm'-style string."""
    if isinstance(value, (int, float)):
        return float(value)
    mag, unit = _parse_str_unit(value)
    if unit not in _LEN_SI:
        raise ValueError(f"Unknown length unit: {unit!r}")
    return mag * _LEN_SI[unit]


def to_kelvin(value) -> float:
    """Return temperature in K.

    Plain numbers are treated as Kelvin. Strings may carry a unit suffix:
    ``kel``/``k`` -> Kelvin, ``cel``/``c`` -> Celsius (converted).
    """
    if isinstance(value, (int, float)):
        return float(value)
    mag, unit = _parse_str_unit(str(value))
    if unit.lower() in ("cel", "c"):
        return mag + 273.15
    return mag


def _float(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    return float(str(value).replace(",", "."))


# ---------------------------------------------------------------------------
# Resistance model (Zuo & Faghri 1998 + Guo et al. 2022)
# ---------------------------------------------------------------------------


def cylindrical_resistance(r_out: float, r_in: float, length: float, k: float) -> float:
    """Radial conduction resistance of a hollow cylinder in K/W."""
    if r_out <= r_in:
        raise ValueError("r_out must be greater than r_in")
    if length <= 0:
        raise ValueError("length must be positive")
    if k <= 0:
        raise ValueError("k must be positive")
    return math.log(r_out / r_in) / (2.0 * math.pi * k * length)


def axial_resistance(length: float, area: float, k: float) -> float:
    """Axial conduction resistance in K/W."""
    if length <= 0 or area <= 0 or k <= 0:
        raise ValueError("length, area, and k must be positive")
    return length / (k * area)


def k_eff_porous(k_liquid: float, k_solid: float, porosity: float) -> float:
    """Effective wick conductivity, Zuo & Faghri Eq. 21 (screen wick)."""
    num = k_liquid * ((k_liquid + k_solid) - (1.0 - porosity) * (k_liquid - k_solid))
    den = (k_liquid + k_solid) + (1.0 - porosity) * (k_liquid - k_solid)
    if den == 0:
        return 0.0
    return num / den


def interpolate(points, x: float) -> float:
    """Piecewise-linear interpolation over a list of (x, y) points."""
    pts = sorted(points)
    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            if x1 == x0:
                return y0
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


class HeatPipeResistance:
    """Computes radial and axial thermal resistances for one heat pipe.

    Supports a unified cross-section geometry:
    - Rounded rectangle (``width``, ``height``, optional ``r_corner``,
      ``t_wall``, ``t_wick``, optional ``cfd_sharp_box`` defaulting to ``True``).
    - Circular cylinder (``r_wall_out``, ``r_wall_in``, ``r_vapor``, optional
      ``cfd_sharp_box`` defaulting to ``False``), represented internally as the
      exact special case ``width = height = 2 * r_wall_out``, ``r_corner = r_wall_out``.
    """

    def __init__(self, cfg: dict):
        dims = cfg["dims"]
        self.L_evap = to_meter(dims["L_evap"])
        self.L_adiab = to_meter(dims.get("L_adiab", 0))
        self.L_cond = to_meter(dims["L_cond"])
        if self.L_evap <= 0 or self.L_cond <= 0 or self.L_adiab < 0:
            raise ValueError("L_evap and L_cond must be positive, and L_adiab must be >= 0")

        if "width" in dims and "height" in dims:
            self.shape = "rounded_rect"
            self.width = to_meter(dims["width"])
            self.height = to_meter(dims["height"])
            if self.width <= 0 or self.height <= 0:
                raise ValueError("width and height must be positive")
            max_rc = 0.5 * min(self.width, self.height)
            if dims.get("r_corner") is not None:
                rc = to_meter(dims["r_corner"])
                if rc < -1e-12 or rc > max_rc + 1e-12:
                    raise ValueError(f"r_corner ({rc} m) must lie in [0, min(width, height)/2 = {max_rc} m]")
                self.r_corner = min(max(rc, 0.0), max_rc)
            else:
                self.r_corner = max_rc  # full semicircular ends (stadium)
            self.t_wall = to_meter(dims["t_wall"])
            self.t_wick = to_meter(dims["t_wick"])
            if self.t_wall <= 0 or self.t_wick <= 0:
                raise ValueError("t_wall and t_wick must be positive")
            if 2.0 * (self.t_wall + self.t_wick) >= min(self.width, self.height):
                raise ValueError("2 * (t_wall + t_wick) must be smaller than min(width, height)")
            self.cfd_sharp_box = bool(dims.get("cfd_sharp_box", True))
        elif "r_wall_out" in dims:
            self.shape = "circle"
            r_wall_out = to_meter(dims["r_wall_out"])
            r_wall_in = to_meter(dims["r_wall_in"])
            r_vapor = to_meter(dims["r_vapor"])
            if not (r_wall_out > r_wall_in > r_vapor > 0.0):
                raise ValueError("Circular dims must satisfy r_wall_out > r_wall_in > r_vapor > 0")
            self.r_wall_out = r_wall_out
            self.r_wall_in = r_wall_in
            self.r_vapor = r_vapor
            self.width = 2.0 * r_wall_out
            self.height = 2.0 * r_wall_out
            self.r_corner = r_wall_out
            self.t_wall = r_wall_out - r_wall_in
            self.t_wick = r_wall_in - r_vapor
            self.cfd_sharp_box = bool(dims.get("cfd_sharp_box", False))
        else:
            raise ValueError(
                "dims must specify either ('width', 'height', 't_wall', 't_wick') "
                "or ('r_wall_out', 'r_wall_in', 'r_vapor')"
            )

        mat = cfg["materials"]
        self.porosity = float(mat.get("porosity", 0.7))
        self.k_solid = _float(mat.get("k_wick_solid", 16))
        self.k_liquid_points = mat.get("fluid_k_points", None)
        self.fluid_k_constant = _float(mat.get("fluid_k_constant", 60))
        self.k_wall_constant = _float(mat.get("wall_k", 385))
        self.wall_k_points = mat.get("wall_k_points", None)

        self.include_axial = bool(cfg.get("include_axial_adiabatic", True))

    # --- material properties -------------------------------------------------

    def _k_wall(self, t: float) -> float:
        if self.wall_k_points:
            return interpolate(self.wall_k_points, t)
        return self.k_wall_constant

    def _k_liquid(self, t: float) -> float:
        if self.k_liquid_points:
            return interpolate(self.k_liquid_points, t)
        return self.fluid_k_constant

    def _k_eff(self, t: float) -> float:
        return k_eff_porous(self._k_liquid(t), self.k_solid, self.porosity)

    def _L_sec(self, section: str) -> float:
        return {"evap": self.L_evap, "adiab": self.L_adiab, "cond": self.L_cond}[section]

    # --- exact offset-curve cross-section geometry ---------------------------

    def _perimeter_at_depth(self, xi: float) -> float:
        """Perimeter of the inward-offset contour at normal depth ``xi`` [m]."""
        if xi <= self.r_corner:
            return (
                2.0 * (self.width - 2.0 * self.r_corner)
                + 2.0 * (self.height - 2.0 * self.r_corner)
                + 2.0 * math.pi * (self.r_corner - xi)
            )
        return 2.0 * (self.width - 2.0 * xi) + 2.0 * (self.height - 2.0 * xi)

    def _enclosed_area_at_depth(self, xi: float) -> float:
        """Area enclosed by the inward-offset contour at normal depth ``xi`` [m^2]."""
        w_xi = self.width - 2.0 * xi
        h_xi = self.height - 2.0 * xi
        if xi <= self.r_corner:
            return w_xi * h_xi - (4.0 - math.pi) * ((self.r_corner - xi) ** 2)
        return w_xi * h_xi

    def p_real_outer(self) -> float:
        """Real outer perimeter of the heat pipe cross-section [m]."""
        return self._perimeter_at_depth(0.0)

    def p_cad_outer(self) -> float:
        """Expected outer perimeter of the CAD geometry in CFD [m]."""
        if self.cfd_sharp_box:
            return 2.0 * (self.width + self.height)
        return self.p_real_outer()

    def area_wall(self) -> float:
        """Exact wall cross-sectional area [m^2]."""
        return self._enclosed_area_at_depth(0.0) - self._enclosed_area_at_depth(self.t_wall)

    def area_wick(self) -> float:
        """Exact wick cross-sectional area [m^2]."""
        return self._enclosed_area_at_depth(self.t_wall) - self._enclosed_area_at_depth(self.t_wall + self.t_wick)

    # --- radial and axial resistances ----------------------------------------

    def _log_mean_radial_resistance(self, xa: float, xb: float, length: float, k: float) -> float:
        """Radial resistance via exact logarithmic-mean perimeter integral on [xa, xb]."""
        p1 = self._perimeter_at_depth(xa)
        p2 = self._perimeter_at_depth(xb)
        if abs(p1 - p2) < 1e-15:
            p_lm = 0.5 * (p1 + p2)
        else:
            p_lm = (p1 - p2) / math.log(p1 / p2)
        return (xb - xa) / (k * length * p_lm)

    def _radial_layer_resistance(self, xi1: float, xi2: float, length: float, k: float) -> float:
        """Radial conduction resistance [K/W] of a uniform-thickness layer [xi1, xi2].

        When corners remain rounded through the layer (``xi2 < r_corner``), uses
        the parallel combination of planar flat walls and 4 quarter-cylindrical
        corners (reduces identically to ``cylindrical_resistance`` for a circle).
        When the inner corner pinches to sharp (``xi2 >= r_corner``), uses the
        logarithmic-mean perimeter integral across each smooth sub-interval.
        """
        if xi2 <= xi1:
            raise ValueError("xi2 must be greater than xi1")
        if length <= 0:
            raise ValueError("length must be positive")
        if k <= 0:
            raise ValueError("k must be positive")

        if xi2 < self.r_corner - 1e-12:
            s_flat = 2.0 * (self.width - 2.0 * self.r_corner) + 2.0 * (self.height - 2.0 * self.r_corner)
            r1 = self.r_corner - xi1
            r2 = self.r_corner - xi2
            g = k * length * (s_flat / (xi2 - xi1) + 2.0 * math.pi / math.log(r1 / r2))
            return 1.0 / g

        if xi1 < self.r_corner - 1e-12 < xi2:
            return self._log_mean_radial_resistance(xi1, self.r_corner, length, k) + (
                self._log_mean_radial_resistance(self.r_corner, xi2, length, k)
            )
        return self._log_mean_radial_resistance(xi1, xi2, length, k)

    def r_wall_section(self, section: str, t: float) -> float:
        """Full-perimeter radial wall resistance of one section, K/W."""
        return self._radial_layer_resistance(0.0, self.t_wall, self._L_sec(section), self._k_wall(t))

    def r_wick_section(self, section: str, t: float) -> float:
        """Full-perimeter radial wick resistance of one section, K/W."""
        return self._radial_layer_resistance(self.t_wall, self.t_wall + self.t_wick, self._L_sec(section), self._k_eff(t))

    def r_wall_axial(self, t: float) -> tuple[float, float]:
        """Axial wall resistances between adjacent wall nodes, K/W.

        Returns ``(R_evap_adiab, R_adiab_cond)``.
        """
        a_wall = self.area_wall()
        k_w = self._k_wall(t)
        r1 = axial_resistance((self.L_evap + self.L_adiab) / 2.0, a_wall, k_w)
        r2 = axial_resistance((self.L_adiab + self.L_cond) / 2.0, a_wall, k_w)
        return r1, r2

    def r_wick_axial(self, t: float) -> tuple[float, float]:
        """Axial wick resistances between adjacent wick nodes, K/W.

        Returns ``(R_evap_adiab, R_adiab_cond)``.
        """
        a_wick = self.area_wick()
        k = self._k_eff(t)
        r1 = axial_resistance((self.L_evap + self.L_adiab) / 2.0, a_wick, k)
        r2 = axial_resistance((self.L_adiab + self.L_cond) / 2.0, a_wick, k)
        return r1, r2

    def circumferential_coverage(self, section: str, cad_area_m2: float | None, t: float) -> tuple[float, float]:
        """Return ``(phi_cov, psi_spread)`` for partial-perimeter face selection.

        ``phi_cov`` is the fraction of the section's CFD lateral surface covered
        by the selected faces (clamped to ``1.0``). When ``phi_cov < 0.98``,
        ``psi_spread`` accounts for circumferential heat spreading through the
        pipe wall around the remaining unheated perimeter into the wick.
        """
        L_sec = self._L_sec(section)
        a_cad_full = self.p_cad_outer() * L_sec
        if cad_area_m2 is None or cad_area_m2 <= 0.0 or a_cad_full <= 0.0:
            return 1.0, 1.0
        phi_cov = min(1.0, cad_area_m2 / a_cad_full)
        if phi_cov >= 0.98:
            return 1.0, 1.0
        l_fin = 0.5 * (1.0 - phi_cov) * self.p_real_outer()
        m = math.sqrt((self._k_eff(t) / self.t_wick) / (self._k_wall(t) * self.t_wall))
        ml = m * l_fin
        eta_fin = math.tanh(ml) / ml if ml > 1e-9 else 1.0
        psi_spread = phi_cov + (1.0 - phi_cov) * eta_fin
        return phi_cov, psi_spread

    def r_evap(self, t: float) -> float:
        """Full-perimeter combined evaporator radial resistance (wall + wick), K/W."""
        return self.r_wall_section("evap", t) + self.r_wick_section("evap", t)

    def r_cond(self, t: float) -> float:
        """Full-perimeter combined condenser radial resistance (wick + wall), K/W."""
        return self.r_wick_section("cond", t) + self.r_wall_section("cond", t)

    def r_adiab(self, t: float) -> float | None:
        """Full-perimeter combined adiabatic radial resistance (wall + wick), K/W."""
        if self.L_adiab <= 0.0:
            return None
        return self.r_wall_section("adiab", t) + self.r_wick_section("adiab", t)

    def summary(self, t: float) -> dict:
        r_wall_ax = sum(self.r_wall_axial(t)) if self.include_axial else None
        r_wick_ax = sum(self.r_wick_axial(t)) if self.include_axial else None
        return {
            "T_eval": t,
            "shape": self.shape,
            "k_eff": self._k_eff(t),
            "k_liquid": self._k_liquid(t),
            "R_evap": self.r_evap(t),
            "R_adiab": self.r_adiab(t),
            "R_cond": self.r_cond(t),
            "R_wall_ax": r_wall_ax,
            "R_wick_ax": r_wick_ax,
            "A_wall": self.area_wall(),
            "A_wick": self.area_wick(),
            "P_real": self.p_real_outer(),
            "P_cad": self.p_cad_outer(),
        }


# ---------------------------------------------------------------------------
# Geometry / named-selection handling
# ---------------------------------------------------------------------------


def resolve_named_selection_faces(ipk, ns_name) -> list[int]:
    """Resolve a named selection (or a raw list of face ids) to face ids."""
    if isinstance(ns_name, list):
        return [int(x) for x in ns_name]

    # Primary path: AEDT >= 2026.1 Named Selections
    getter = getattr(ipk.modeler, "get_named_selection_objects", None)
    if getter is not None:
        try:
            objs = getter(ns_name)
            if objs and all(isinstance(x, int) and not isinstance(x, bool) for x in objs):
                return list(objs)
        except Exception:
            pass

    # Fallback: AEDT < 2026.1 face Lists (or NamedSelections via user_lists)
    for sel in getattr(ipk.modeler, "user_lists", None) or []:
        if getattr(sel, "name", None) != ns_name:
            continue
        lst = sel.props.get("List") if isinstance(sel.props, dict) else None
        if lst:
            return [int(x) for x in lst]

    raise ValueError(f"Could not resolve face named selection: {ns_name!r}")


def _resolve_valid_face_areas(ipk, face_ids: list[int], hp_name: str, section: str) -> dict[int, float]:
    """Validate face ids against current geometry and return ``{face_id: area_m2}`` in SI m^2."""
    unit_str = (getattr(ipk.modeler, "model_units", None) or "mm").strip().lower()
    unit_m = _LEN_SI.get(unit_str, 1e-3)
    area_scale = unit_m ** 2

    areas: dict[int, float] = {}
    bad: list[int] = []
    for fid in face_ids:
        try:
            area = ipk.modeler.get_face_area(fid)
        except Exception:
            area = False
        # PyAEDT's @pyaedt_function_handler returns False on failure (bool is a subclass of int)
        if isinstance(area, bool) or area is None or float(area) <= 0.0:
            bad.append(fid)
        else:
            areas[fid] = float(area) * area_scale
    if bad:
        _log(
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
) -> tuple[dict[str, dict[int, float]], dict[str, str | None]]:
    """Resolve and validate face IDs and areas [m^2] once per pipe.

    Also validates that no face ID is shared between evaporator and condenser
    or across multiple pipes (when ``claimed_faces`` is provided), and returns
    ``clean_ns`` mapping each section to its AEDT Named Selection name when all
    faces in that Named Selection were kept intact (so batch ``FieldSummary``
    can query it directly without creating temporary selections).
    """
    ns = cfg["named_selections"]
    auto_adiab = bool(cfg.get("_auto_adiab", False))

    evap_ids = resolve_named_selection_faces(ipk, ns["evap"])
    cond_ids = resolve_named_selection_faces(ipk, ns["cond"])
    adiab_ids: list[int] = []
    if ns.get("adiab"):
        try:
            adiab_ids = resolve_named_selection_faces(ipk, ns["adiab"])
        except ValueError:
            if auto_adiab:
                adiab_ids = []
            else:
                raise

    evap_areas = _resolve_valid_face_areas(ipk, evap_ids, hp_name, "evap")
    cond_areas = _resolve_valid_face_areas(ipk, cond_ids, hp_name, "cond")
    adiab_areas = _resolve_valid_face_areas(ipk, adiab_ids, hp_name, "adiab")

    # Intra-pipe validation: evap and cond cannot share faces.
    overlap_ec = set(evap_areas) & set(cond_areas)
    if overlap_ec:
        raise ValueError(
            f"{hp_name}: face IDs {sorted(overlap_ec)} appear in both evap and cond named selections."
        )

    # A face can belong to only ONE face node; drop adiab overlaps with evap/cond.
    taken = set(evap_areas) | set(cond_areas)
    dropped_adiab = [fid for fid in adiab_areas if fid in taken]
    if dropped_adiab:
        _log(
            f"[warn] {hp_name}/adiab: faces overlapping evap/cond are SKIPPED: {dropped_adiab}."
        )
    adiab_areas = {fid: a for fid, a in adiab_areas.items() if fid not in taken}

    if not evap_areas or not cond_areas:
        raise ValueError(
            f"{hp_name}: evaporator/condenser face list is empty after validation "
            f"(evap={len(evap_areas)}, cond={len(cond_areas)}). Check the named selections."
        )

    sec_areas = {"Evap": evap_areas, "Adiab": adiab_areas, "Cond": cond_areas}

    # Cross-pipe validation: no two heat pipes may claim the same CAD face ID.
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

    _log(
        f"  {hp_name}: faces evap={list(evap_areas)} "
        f"cond={list(cond_areas)} adiab={list(adiab_areas)}"
    )

    if res is not None:
        for sec in ("Evap", "Adiab", "Cond"):
            areas = sec_areas[sec]
            L_sec = res._L_sec(sec.lower())
            if not areas or L_sec <= 0.0:
                continue
            a_ns = sum(areas.values())
            a_expected = res.p_cad_outer() * L_sec
            if a_expected <= 0.0:
                continue
            if a_ns > 1.05 * a_expected:
                _log(
                    f"[warn] {hp_name}/{sec.lower()}: CAD face area ({a_ns * 1e6:.1f} mm^2) "
                    f"exceeds expected full lateral area ({a_expected * 1e6:.1f} mm^2) "
                    f"by {(a_ns / a_expected - 1.0) * 100.0:.1f}% — check dims or endcap faces."
                )
            elif a_ns < 0.95 * a_expected:
                _log(
                    f"  [info] {hp_name}/{sec.lower()}: partial perimeter selected "
                    f"({a_ns / a_expected * 100.0:.1f}% of lateral area; wall spreading active)."
                )

    return sec_areas, clean_ns


def resolve_pipe_faces(
    ipk,
    hp_name: str,
    cfg: dict,
    res: HeatPipeResistance | None = None,
    claimed_faces: dict[int, str] | None = None,
) -> dict[str, dict[int, float]]:
    """Resolve and validate face IDs and their areas [m^2] once per pipe.

    Returns ``{"Evap": {fid: area_m2}, "Adiab": {fid: area_m2}, "Cond": {fid: area_m2}}``.
    """
    sec_areas, _ = resolve_pipe_geometry(ipk, hp_name, cfg, res=res, claimed_faces=claimed_faces)
    return sec_areas


# ---------------------------------------------------------------------------
# Network resistance assembly & Icepak NetworkObject construction
# ---------------------------------------------------------------------------


def compute_network_resistances(
    res: HeatPipeResistance,
    sec_areas: dict[str, dict[int, float]],
    t_eval: float,
) -> dict:
    """Compute the complete set of radial and axial link resistances at ``t_eval``.

    Shared by both ``build_pipe_network()`` and ``compute_pipe_state()`` so the
    analytical Kirchhoff solver uses the exact same resistor graph pushed to Icepak.
    """
    has_adiab = res.L_adiab > 0.0
    sections = ("Evap", "Adiab", "Cond") if has_adiab else ("Evap", "Cond")

    radial: dict[str, dict] = {}
    for sec in sections:
        faces = sec_areas.get(sec, {})
        a_ns = sum(faces.values())
        r_wall = res.r_wall_section(sec.lower(), t_eval)
        r_wick = res.r_wick_section(sec.lower(), t_eval)
        if faces and a_ns > 0.0:
            phi_cov, psi_spread = res.circumferential_coverage(sec.lower(), a_ns, t_eval)
            r_face_to_wall_eq = (0.5 * r_wall) / phi_cov
            face_links = {fid: r_face_to_wall_eq * (a_ns / area) for fid, area in faces.items()}
        else:
            phi_cov, psi_spread = 0.0, 1.0
            r_face_to_wall_eq = None
            face_links = {}

        r_wall_to_wick = (0.5 * r_wall + 0.5 * r_wick) / psi_spread
        r_wick_to_vapor = (0.5 * r_wick) / psi_spread
        radial[sec] = {
            "phi_cov": phi_cov,
            "psi_spread": psi_spread,
            "r_face_to_wall_eq": r_face_to_wall_eq,
            "face_links": face_links,
            "r_wall_to_wick": r_wall_to_wick,
            "r_wick_to_vapor": r_wick_to_vapor,
        }

    r_vap_ax = (1e-6, 1e-6) if has_adiab else (1e-6,)
    if res.include_axial:
        rw1, rw2 = res.r_wall_axial(t_eval)
        rk1, rk2 = res.r_wick_axial(t_eval)
        r_wall_ax = (rw1, rw2) if has_adiab else (rw1 + rw2,)
        r_wick_ax = (rk1, rk2) if has_adiab else (rk1 + rk2,)
    else:
        r_wall_ax = (1e12, 1e12) if has_adiab else (1e12,)
        r_wick_ax = (1e12, 1e12) if has_adiab else (1e12,)

    return {
        "has_adiab": has_adiab,
        "sections": sections,
        "radial": radial,
        "axial": {
            "wall": r_wall_ax,
            "wick": r_wick_ax,
            "vapor": r_vap_ax,
        },
    }


def _delete_boundary_by_name(ipk, name: str) -> bool:
    """Delete any boundary object with the given name and purge stale PyAEDT caches."""
    if not name:
        return False
    removed = False
    for b in list(ipk.boundaries):
        if getattr(b, "name", None) == name:
            try:
                b.delete()
                removed = True
            except Exception as exc:
                _log(f"[warn] could not delete old network '{name}': {exc}")
    cached_bounds = getattr(ipk, "_boundaries", None)
    if isinstance(cached_bounds, dict):
        cached_bounds.pop(name, None)
    try:
        dprops = getattr(ipk, "design_properties", None)
        if isinstance(dprops, dict):
            bdict = dprops.get("BoundarySetup", {}).get("Boundaries")
            if isinstance(bdict, dict):
                bdict.pop(name, None)
    except Exception:
        pass
    return removed


def build_pipe_network(
    ipk,
    hp_name: str,
    sec_areas: dict[str, dict[int, float]],
    res: HeatPipeResistance,
    t_eval: float,
):
    """Build and return an unpushed ``NetworkObject`` for one heat pipe.

    3-section, 3-layer node topology (when ``L_adiab > 0``):

        section faces --R_wall/2 (area-split)--> Wall<sec> --(R_wall/2 + R_wick/2)--> Wick<sec> --R_wick/2--> Vapor<sec>
        axial (wall):  WallEvap  <-R_wall_ax-> WallAdiab  <-R_wall_ax-> WallCond
        axial (wick):  WickEvap  <-R_wick_ax-> WickAdiab  <-R_wick_ax-> WickCond
        axial (vapor): VaporEvap <--1e-6-----> VaporAdiab <--1e-6-----> VaporCond

    When ``L_adiab == 0``, builds a 2-section (Evap / Cond) network cleanly.
    """
    nr = compute_network_resistances(res, sec_areas, t_eval)
    sections = nr["sections"]

    # Pass a non-empty props dict so PyAEDT's BoundaryObject.props never falls
    # back to _get_boundary_data(hp_name) and resurrects stale nodes/links from
    # the previously saved .aedt file on disk.
    net = ipk.create_network_object(name=hp_name, props={"Nodes": {}, "Links": {}})

    # ---- face nodes (NoResistance: physical resistance lives on the R-links)
    for sec in sections:
        for fid in nr["radial"][sec]["face_links"]:
            net.add_face_node(fid, name=f"{hp_name}_{sec}Face_f{fid}", thermal_resistance="NoResistance")

    # ---- internal nodes: wall + wick + vapor per section (floating power) ---
    for sec in sections:
        net.add_internal_node(f"{hp_name}_Wall{sec}", power="0W")
        net.add_internal_node(f"{hp_name}_Wick{sec}", power="0W")
        net.add_internal_node(f"{hp_name}_Vapor{sec}", power="0W")

    # ---- radial links: faces -> wall -> wick -> vapor -----------------------
    for sec in sections:
        rad = nr["radial"][sec]
        for fid, r_link in rad["face_links"].items():
            net.add_link(
                f"{hp_name}_{sec}Face_f{fid}",
                f"{hp_name}_Wall{sec}",
                f"{r_link:.6e}cel_per_w",
                name=f"{hp_name}_R_Face{fid}_Wall{sec}",
            )
        net.add_link(
            f"{hp_name}_Wall{sec}",
            f"{hp_name}_Wick{sec}",
            f"{rad['r_wall_to_wick']:.6e}cel_per_w",
            name=f"{hp_name}_R_Wall_Wick_{sec}",
        )
        net.add_link(
            f"{hp_name}_Wick{sec}",
            f"{hp_name}_Vapor{sec}",
            f"{rad['r_wick_to_vapor']:.6e}cel_per_w",
            name=f"{hp_name}_R_Wick_Vapor_{sec}",
        )

    # ---- axial links: wall, wick, vapor -------------------------------------
    for idx, (s1, s2) in enumerate(zip(sections, sections[1:])):
        net.add_link(
            f"{hp_name}_Wall{s1}",
            f"{hp_name}_Wall{s2}",
            f"{nr['axial']['wall'][idx]:.6e}cel_per_w",
            name=f"{hp_name}_R_Wall_{s1}_{s2}",
        )
        net.add_link(
            f"{hp_name}_Wick{s1}",
            f"{hp_name}_Wick{s2}",
            f"{nr['axial']['wick'][idx]:.6e}cel_per_w",
            name=f"{hp_name}_R_Wick_{s1}_{s2}",
        )
        net.add_link(
            f"{hp_name}_Vapor{s1}",
            f"{hp_name}_Vapor{s2}",
            f"{nr['axial']['vapor'][idx]:.6e}cel_per_w",
            name=f"{hp_name}_R_Vapor_{s1}_{s2}",
        )

    return net


# ---------------------------------------------------------------------------
# Post-processing (area-averaged face temperatures) & Kirchhoff state solver
# ---------------------------------------------------------------------------


def _resolve_setup_sweep(ipk, setup: str) -> str:
    """Convert setup name like ``'Setup1'`` into ``'Setup1 : SteadyState'``."""
    if ":" in setup:
        return setup
    for sweep in getattr(ipk, "existing_analysis_sweeps", None) or []:
        if sweep == setup or sweep.startswith(f"{setup} :"):
            return sweep
    return f"{setup} : {ipk.solution_type}"


def _temp_val_to_kelvin(val: float, unit_str: str | None) -> float:
    """Convert a scalar temperature with unit string (C/K/F) to Kelvin."""
    unit = (unit_str or "C").strip().lower()
    if unit in ("k", "kel", "kelvin"):
        return val
    if unit in ("f", "fah", "degf", "°f"):
        return (val - 32.0) * 5.0 / 9.0 + 273.15
    return val + 273.15


def _mean_face_temp_k(ipk, faces: list[int], setup_sweep: str, label: str) -> float | None:
    """Return the surface-averaged temperature in Kelvin over ``faces``."""
    try:
        data = ipk.post.evaluate_faces_quantity(
            faces=faces,
            quantity="Temperature",
            setup_name=setup_sweep,
        )
        if not data or "Mean" not in data:
            _log(f"[warn] {label}: empty Fields Summary result: {data!r}")
            return None
        return _temp_val_to_kelvin(float(data["Mean"]), data.get("Unit"))
    except Exception as exc:
        _log(f"[warn] could not evaluate mean face temperature for {label}: {exc}")
        return None


def _create_temp_face_selection(ipk, faces: list[int], name: str) -> None:
    """Create a temporary Named Selection (AEDT >= 2026.1) or FaceList (< 2026.1)."""
    creator_ns = getattr(ipk.modeler, "create_named_selection", None)
    if callable(creator_ns):
        try:
            res = creator_ns(name=name, assignment=faces)
            if res:
                return
        except Exception:
            pass
    creator_fl = getattr(ipk.modeler, "create_face_list", None)
    if callable(creator_fl):
        res = creator_fl(faces, name)
        if res:
            return
    raise RuntimeError("no temporary face selection API available on modeler")


def read_section_temps(
    ipk,
    pipe_faces: dict[str, dict[str, dict[int, float]]],
    setup: str,
    clean_ns_map: dict[str, dict[str, str | None]] | None = None,
) -> dict[str, dict[str, float | None]]:
    """Read mean evaporator, adiabatic (if present), and condenser face temperatures (K).

    Uses a single batched ``FieldSummary`` call across all active pipes and
    sections (querying clean Named Selections directly with zero modeler edits),
    falling back to per-section ``evaluate_faces_quantity`` if unavailable.
    """
    setup_sweep = _resolve_setup_sweep(ipk, setup)
    out: dict[str, dict[str, float | None]] = {
        hp_name: {"T_evap": None, "T_adiab": None, "T_cond": None}
        for hp_name in pipe_faces
    }
    tasks: list[tuple[str, str, list[int], str | None]] = []
    for hp_name, sec_areas in pipe_faces.items():
        pipe_clean = (clean_ns_map or {}).get(hp_name, {})
        for sec in ("Evap", "Adiab", "Cond"):
            fdict = sec_areas.get(sec)
            if fdict:
                tasks.append((hp_name, sec, list(fdict.keys()), pipe_clean.get(sec)))

    if not tasks:
        return out

    create_fs = getattr(getattr(ipk, "post", None), "create_field_summary", None)
    if callable(create_fs):
        temp_names: list[str] = []
        try:
            fs = create_fs()
            for hp_name, sec, fids, c_ns in tasks:
                if c_ns:
                    geom_name = c_ns
                else:
                    tname = f"_hp_tmp_{hp_name}_{sec.lower()}"
                    _create_temp_face_selection(ipk, fids, tname)
                    temp_names.append(tname)
                    geom_name = tname
                fs.add_calculation("Object", "Surface", geom_name, "Temperature")

            content = fs.get_field_summary_data(setup=setup_sweep)
            means = content.get("Mean") if isinstance(content, dict) else None
            if not means or len(means) != len(tasks):
                raise ValueError(
                    f"unexpected FieldSummary row count ({0 if not means else len(means)} != {len(tasks)})"
                )
            qtys = content.get("Quantity") or []
            units_col = content.get("Unit") or []
            for idx, (hp_name, sec, _, _) in enumerate(tasks):
                val = float(means[idx])
                unit = None
                if idx < len(units_col) and units_col[idx]:
                    unit = str(units_col[idx])
                elif idx < len(qtys):
                    m = re.search(r"\[([^]]*)\]", str(qtys[idx]))
                    if m:
                        unit = m.group(1)
                out[hp_name][f"T_{sec.lower()}"] = _temp_val_to_kelvin(val, unit)
            return out
        except Exception as exc:
            _log(f"  [info] batch FieldSummary unavailable ({exc}); falling back to per-section evaluation.")
        finally:
            if temp_names:
                oeditor = getattr(ipk, "oeditor", None) or getattr(getattr(ipk, "modeler", None), "oeditor", None)
                if oeditor is not None:
                    for tname in temp_names:
                        try:
                            oeditor.Delete(["NAME:Selections", "Selections:=", tname])
                        except Exception:
                            pass

    # Fallback: per-section evaluate_faces_quantity
    for hp_name, sec, fids, _ in tasks:
        out[hp_name][f"T_{sec.lower()}"] = _mean_face_temp_k(ipk, fids, setup_sweep, f"{hp_name}/{sec.lower()}")
    return out


def _solve_linear_system(matrix: list[list[float]], rhs: list[float]) -> list[float]:
    """Solve ``A x = b`` via Gaussian elimination with partial pivoting."""
    n = len(rhs)
    aug = [list(map(float, row)) + [float(b_val)] for row, b_val in zip(matrix, rhs)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if piv != col:
            aug[col], aug[piv] = aug[piv], aug[col]
        diag = aug[col][col]
        if abs(diag) < 1e-30:
            raise ValueError("Singular conductance matrix in pipe nodal solver")
        inv_diag = 1.0 / diag
        for j in range(col, n + 1):
            aug[col][j] *= inv_diag
        for r in range(n):
            if r != col:
                factor = aug[r][col]
                if factor != 0.0:
                    for j in range(col, n + 1):
                        aug[r][j] -= factor * aug[col][j]
    return [aug[i][n] for i in range(n)]


def compute_pipe_state(
    section_temps: dict[str, float | None],
    sec_areas: dict[str, dict[int, float]],
    res: HeatPipeResistance,
    t_ref: float,
) -> dict:
    """Solve the exact nodal Kirchhoff balance on the active pipe resistor network.

    Given area-weighted section face temperatures (K) in ``section_temps``
    (``T_evap``, optional ``T_adiab``, ``T_cond``), solves for all internal node
    temperatures (``Wall``, ``Wick``, ``Vapor``) and section heat flows:

    - ``Q_evap``: heat entering the evaporator faces [W] (> 0 in normal operation)
    - ``Q_adiab``: heat entering the adiabatic faces [W] (< 0 when losing heat)
    - ``Q_cond``: heat rejected out of the condenser faces [W] (> 0 in normal operation)
    Satisfies exact steady-state energy balance: ``Q_evap + Q_adiab == Q_cond``.
    """
    t_e_raw = section_temps.get("T_evap")
    t_c_raw = section_temps.get("T_cond")
    if t_e_raw is None or t_c_raw is None:
        return {
            "T_vapor": t_ref,
            "Q_evap": 0.0,
            "Q_adiab": 0.0,
            "Q_cond": 0.0,
            "Q_pipe": 0.0,
            "measured": False,
        }

    nr = compute_network_resistances(res, sec_areas, t_ref)
    sections = nr["sections"]
    m = len(sections)
    n_nodes = 3 * m  # [Wall_0..m-1, Wick_0..m-1, Vapor_0..m-1]

    G = [[0.0] * n_nodes for _ in range(n_nodes)]
    rhs = [0.0] * n_nodes

    def _stamp_r(i: int, j: int, r: float) -> None:
        g = 1.0 / r
        G[i][i] += g
        G[j][j] += g
        G[i][j] -= g
        G[j][i] -= g

    # Radial internal links + external face boundary conductances
    sec_t_k: dict[str, float | None] = {}
    for idx, sec in enumerate(sections):
        rad = nr["radial"][sec]
        w_idx = idx
        k_idx = m + idx
        v_idx = 2 * m + idx
        _stamp_r(w_idx, k_idx, rad["r_wall_to_wick"])
        _stamp_r(k_idx, v_idx, rad["r_wick_to_vapor"])

        raw_t = section_temps.get(f"T_{sec.lower()}")
        r_eq = rad["r_face_to_wall_eq"]
        if raw_t is not None and r_eq is not None:
            t_k = to_kelvin(raw_t)
            sec_t_k[sec] = t_k
            g_ext = 1.0 / r_eq
            G[w_idx][w_idx] += g_ext
            rhs[w_idx] += g_ext * t_k
        else:
            sec_t_k[sec] = None

    # Axial links
    for idx in range(m - 1):
        _stamp_r(idx, idx + 1, nr["axial"]["wall"][idx])
        _stamp_r(m + idx, m + idx + 1, nr["axial"]["wick"][idx])
        _stamp_r(2 * m + idx, 2 * m + idx + 1, nr["axial"]["vapor"][idx])

    T_nodes = _solve_linear_system(G, rhs)
    t_vapor = sum(T_nodes[2 * m + idx] for idx in range(m)) / m

    evap_idx = sections.index("Evap")
    cond_idx = sections.index("Cond")
    r_eq_evap = nr["radial"]["Evap"]["r_face_to_wall_eq"]
    r_eq_cond = nr["radial"]["Cond"]["r_face_to_wall_eq"]
    q_evap = (sec_t_k["Evap"] - T_nodes[evap_idx]) / r_eq_evap
    q_cond_out = (T_nodes[cond_idx] - sec_t_k["Cond"]) / r_eq_cond

    if "Adiab" in sections and sec_t_k.get("Adiab") is not None and nr["radial"]["Adiab"]["r_face_to_wall_eq"] is not None:
        adiab_idx = sections.index("Adiab")
        q_adiab = (sec_t_k["Adiab"] - T_nodes[adiab_idx]) / nr["radial"]["Adiab"]["r_face_to_wall_eq"]
    else:
        q_adiab = 0.0

    return {
        "T_vapor": t_vapor,
        "Q_evap": q_evap,
        "Q_adiab": q_adiab,
        "Q_cond": q_cond_out,
        "Q_pipe": q_evap,
        "measured": True,
    }


def log_csv(path: str, rows: list[dict]) -> None:
    if not rows:
        return
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    _log(f"[ok] wrote {path}")


# ---------------------------------------------------------------------------
# Main orchestration (active AEDT window only)
# ---------------------------------------------------------------------------


def load_config(path: str) -> dict:
    """Load the JSON configuration file."""
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Config file not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge ``override`` onto a deep copy of ``base``."""
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def normalize_pipe_configs(cfg: dict) -> tuple[dict[str, dict], list[str]]:
    """Expand ``defaults``, ``presets``, ``ns_pattern``, and ``enabled`` flags.

    Returns ``(active_pipes, disabled_pipes)`` where each entry in
    ``active_pipes`` is a fully resolved pipe config dict ready for
    ``HeatPipeResistance`` and ``resolve_pipe_geometry``.
    """
    presets = cfg.get("presets") or {}
    defaults = cfg.get("defaults") or {}
    global_init_t = to_kelvin(cfg.get("initial_temperature", 300.0))
    global_pattern = cfg.get("ns_pattern", "NS_{SEC}_{PIPE}")

    active_pipes: dict[str, dict] = {}
    disabled_pipes: list[str] = []

    for hp_name, raw_pcfg in (cfg.get("pipes") or {}).items():
        merged = copy.deepcopy(defaults)
        preset_name = raw_pcfg.get("preset")
        if preset_name is not None:
            if preset_name not in presets:
                raise ValueError(f"{hp_name}: unknown preset {preset_name!r} (available: {list(presets)})")
            merged = _deep_merge(merged, presets[preset_name])
        merged = _deep_merge(merged, raw_pcfg)

        if not bool(merged.get("enabled", True)):
            disabled_pipes.append(hp_name)
            continue

        merged["initial_temperature"] = to_kelvin(merged.get("initial_temperature", global_init_t))

        pattern = merged.get("ns_pattern", global_pattern)
        ns = dict(merged.get("named_selections") or {})
        auto_adiab = False
        for sec in ("evap", "adiab", "cond"):
            if sec not in ns and pattern:
                ns[sec] = pattern.format(
                    PIPE=hp_name,
                    pipe=hp_name.lower(),
                    SEC=sec.upper(),
                    sec=sec.lower(),
                )
                if sec == "adiab":
                    auto_adiab = True
        merged["named_selections"] = ns
        merged["_auto_adiab"] = auto_adiab
        active_pipes[hp_name] = merged

    return active_pipes, disabled_pipes


def _resolve_out_path(path_str: str, base_dir: str) -> str:
    return path_str if os.path.isabs(path_str) else os.path.join(base_dir, path_str)


def inspect_active_design(project: str | None = None, design: str | None = None) -> dict:
    """Query the active AEDT Icepak design for setups and Named Selections.

    Connects via a short-lived attached PyAEDT handle and releases it in
    ``finally`` without closing any projects or the AEDT window.
    """
    from ansys.aedt.core import Icepak

    ipk = Icepak(
        project=project,
        design=design,
        new_desktop=False,
        close_on_exit=False,
    )
    try:
        proj_name = getattr(ipk, "project_name", None) or ""
        des_name = getattr(ipk, "design_name", None) or ""
        setups = [str(s) for s in (getattr(ipk, "setup_names", None) or []) if s]

        ns_names: set[str] = set()
        get_ns = getattr(ipk.modeler, "get_named_selections", None)
        if callable(get_ns):
            try:
                for n in get_ns() or []:
                    if n:
                        ns_names.add(str(n))
            except Exception:
                pass
        oeditor = getattr(ipk, "oeditor", None) or getattr(ipk.modeler, "oeditor", None)
        if oeditor is not None:
            get_all = getattr(oeditor, "GetAllNamedSelections", None)
            if callable(get_all):
                try:
                    for n in get_all() or []:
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

        return {
            "project": proj_name,
            "design": des_name,
            "setups": setups,
            "named_selections": sorted(ns_names),
        }
    finally:
        ipk.release_desktop(close_projects=False, close_desktop=False)


def discover_pipes_from_named_selections(
    ns_names: list[str],
    ns_pattern: str = "NS_{SEC}_{PIPE}",
) -> dict[str, dict[str, str]]:
    """Auto-discover pipes and their section Named Selections matching ``ns_pattern``.

    Supports ``{SEC}``/``{sec}`` and ``{PIPE}``/``{pipe}`` placeholders. Only
    pipes that have at least both ``evap`` and ``cond`` selections are returned,
    ordered naturally (e.g. ``HP1, HP2, ..., HP10``).
    """
    tokens = re.split(r"(\{SEC\}|\{sec\}|\{PIPE\}|\{pipe\})", ns_pattern)
    regex_parts: list[str] = ["^"]
    has_sec = False
    has_pipe = False
    for tok in tokens:
        if tok in ("{SEC}", "{sec}"):
            regex_parts.append(r"(?P<sec>evap|adiab|cond)")
            has_sec = True
        elif tok in ("{PIPE}", "{pipe}"):
            regex_parts.append(r"(?P<pipe>[A-Za-z0-9_.-]+)")
            has_pipe = True
        else:
            regex_parts.append(re.escape(tok))
    regex_parts.append("$")
    if not (has_sec and has_pipe):
        return {}

    rx = re.compile("".join(regex_parts), re.IGNORECASE)
    found: dict[str, dict[str, str]] = {}
    canonical_key: dict[str, str] = {}

    for ns in ns_names:
        m = rx.match(str(ns).strip())
        if not m:
            continue
        sec = m.group("sec").lower()
        pipe_raw = m.group("pipe")
        pipe_key = canonical_key.setdefault(pipe_raw.lower(), pipe_raw)
        found.setdefault(pipe_key, {})[sec] = str(ns)

    def _nat_key(name: str):
        return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", name)]

    complete = {
        pipe: found[pipe]
        for pipe in sorted(found, key=_nat_key)
        if "evap" in found[pipe] and "cond" in found[pipe]
    }
    return complete


def _warn_if_stale_asol_semaphore(ipk) -> None:
    """Log a clear warning if an orphaned .<design>.asol_priv.semaphore file exists."""
    try:
        if getattr(ipk, "are_there_simulations_running", False):
            return
        res_dir = getattr(ipk, "results_directory", None)
        des_name = getattr(ipk, "design_name", None)
        if not res_dir or not des_name:
            return
        sem_path = os.path.join(str(res_dir), f".{des_name}.asol_priv.semaphore")
        if os.path.exists(sem_path):
            _log(
                f"[warn] detected stale AEDT lock file: {sem_path} — "
                f"if AEDT warns about '{des_name}.asol_priv', close any hung solver process "
                f"and delete this .semaphore file."
            )
    except Exception:
        pass


def run(
    cfg: dict,
    iterations: int | None = None,
    build_only: bool | None = None,
    log_callback: Callable[[str], None] | None = None,
) -> list[dict]:
    from ansys.aedt.core import Icepak  # lazy: fail visibly inside run(), not at import

    global _LOG_FILE, _LOG_CALLBACK
    prev_cb = _LOG_CALLBACK
    _LOG_CALLBACK = log_callback
    try:
        write_dir = _resolve_write_dir()
        _LOG_FILE = os.path.join(write_dir, "hp_network.log")
        _log(f"[attach] log file: {_LOG_FILE}")

        project = cfg.get("project")
        design = cfg.get("design")
        setup = cfg.get("setup", "Setup1")
        setup_name = setup.split(":")[0].strip()
        if build_only is None:
            build_only = bool(cfg.get("build_only", False))
        save_project_on_finish = bool(cfg.get("save_project", False))

        active_pipes, disabled_pipes = normalize_pipe_configs(cfg)

        _log("[attach] connecting to the active Icepak design ...")
        ipk = Icepak(
            project=project,
            design=design,
            new_desktop=False,
            close_on_exit=False,
        )
        try:
            _log(f"[attach] connected to project={ipk.project_name!r} design={ipk.design_name!r}")
            _warn_if_stale_asol_semaphore(ipk)

            for hp_name in disabled_pipes:
                if _delete_boundary_by_name(ipk, hp_name):
                    _log(f"  [skip] {hp_name}: disabled in config; removed existing network")
                else:
                    _log(f"  [skip] {hp_name}: disabled in config")

            if not active_pipes:
                if save_project_on_finish:
                    time.sleep(1.0)
                    ipk.save_project()
                _log("[done] no enabled pipes in config; nothing to build or solve.")
                return []

            res_models = {hp_name: HeatPipeResistance(pcfg) for hp_name, pcfg in active_pipes.items()}
            claimed_faces: dict[int, str] = {}
            pipe_faces: dict[str, dict[str, dict[int, float]]] = {}
            clean_ns_map: dict[str, dict[str, str | None]] = {}
            for hp_name, pcfg in active_pipes.items():
                sec_areas, c_ns = resolve_pipe_geometry(
                    ipk,
                    hp_name,
                    pcfg,
                    res=res_models[hp_name],
                    claimed_faces=claimed_faces,
                )
                pipe_faces[hp_name] = sec_areas
                clean_ns_map[hp_name] = c_ns

            built_temps: dict[str, float] = {
                hp_name: float(pcfg["initial_temperature"])
                for hp_name, pcfg in active_pipes.items()
            }

            _log(f"[build] configuring {len(active_pipes)} active network(s) with initial resistances")
            for hp_name in active_pipes:
                t_init = built_temps[hp_name]
                if _delete_boundary_by_name(ipk, hp_name):
                    _log(f"  [build] removed stale network '{hp_name}' before rebuilding")
                net = build_pipe_network(ipk, hp_name, pipe_faces[hp_name], res_models[hp_name], t_init)
                net.create()
                r = res_models[hp_name].summary(t_init)
                r_wax_str = f"{r['R_wall_ax']:.2f} K/W" if r["R_wall_ax"] is not None else "off"
                r_kax_str = f"{r['R_wick_ax']:.1f} K/W" if r["R_wick_ax"] is not None else "off"
                _log(
                    f"  {hp_name} ({r['shape']}, T0={t_init:.1f} K): "
                    f"R_evap={r['R_evap']:.3e} K/W, R_cond={r['R_cond']:.3e} K/W, "
                    f"R_wall_ax={r_wax_str}, R_wick_ax={r_kax_str}, "
                    f"P_real={r['P_real'] * 1e3:.2f} mm (CAD={r['P_cad'] * 1e3:.2f} mm)"
                )

            if build_only:
                if save_project_on_finish:
                    time.sleep(1.0)
                    ipk.save_project()
                _log("[build-only] networks created; not solving. Exiting.")
                return []

            # --- iteration loop ----------------------------------------------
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

            log_rows: list[dict] = []
            prev_state: dict[str, dict] = {}
            for it in range(1, n_iter + 1):
                _log(f"[iter {it}/{n_iter}] solving {setup_name}")
                ipk.analyze_setup(setup_name)

                temps = read_section_temps(ipk, pipe_faces, setup, clean_ns_map=clean_ns_map)

                measured_count = 0
                all_measured_converged = True
                next_eval_temps: dict[str, float] = {}

                for hp_name in active_pipes:
                    sec_t = temps.get(hp_name, {})
                    t_e = sec_t.get("T_evap")
                    t_a = sec_t.get("T_adiab")
                    t_c = sec_t.get("T_cond")
                    res = res_models[hp_name]
                    t_ref = built_temps[hp_name]
                    state = compute_pipe_state(sec_t, pipe_faces[hp_name], res, t_ref)

                    t_vapor = state["T_vapor"]
                    q_evap = state["Q_evap"]
                    q_adiab = state["Q_adiab"]
                    q_cond = state["Q_cond"]
                    measured = state["measured"]

                    prev = prev_state.get(hp_name)
                    if not measured:
                        dT_val: float | None = None
                        dQ_val: float | None = None
                        pipe_converged = False
                        t_next = t_ref
                    else:
                        measured_count += 1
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
                        all_measured_converged = all_measured_converged and pipe_converged
                        t_next = relaxation * t_vapor + (1.0 - relaxation) * t_base
                        next_eval_temps[hp_name] = t_next

                    prev_state[hp_name] = {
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

                    r = res.summary(t_vapor)
                    log_rows.append(
                        {
                            "iter": it,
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
                            "R_evap_KW": r["R_evap"],
                            "R_cond_KW": r["R_cond"],
                            "k_eff": r["k_eff"],
                            "dT_K": dT_val,
                            "dQ_W": dQ_val,
                        }
                    )

                    t_e_str = f"{t_e:.2f} K" if t_e is not None else "N/A"
                    t_a_str = f"{t_a:.2f} K" if t_a is not None else "N/A"
                    t_c_str = f"{t_c:.2f} K" if t_c is not None else "N/A"
                    dt_str = f"{dT_val:.3f}" if dT_val is not None else "-"
                    dq_str = f"{dQ_val:.3f}" if dQ_val is not None else "-"
                    _log(
                        f"  {hp_name}: T_evap={t_e_str}, T_adiab={t_a_str}, T_cond={t_c_str}, "
                        f"T_vapor={t_vapor:.2f} K, Q_evap={q_evap:.2f} W, Q_adiab={q_adiab:+.2f} W, "
                        f"Q_cond={q_cond:.2f} W (dT={dt_str}, dQ={dq_str})"
                    )

                if measured_count == 0:
                    _log("[warn] could not read face temperatures for any pipe; stopping without convergence.")
                    break

                if all_measured_converged:
                    if measured_count < len(active_pipes):
                        _log(
                            f"[warn] {len(active_pipes) - measured_count} pipe(s) could not be measured; "
                            f"all {measured_count} measured pipe(s) converged."
                        )
                    else:
                        _log(f"[iter] all {measured_count} active pipe(s) converged; keeping solved networks intact.")
                    break

                if it == n_iter:
                    _log(f"[iter] reached max iterations ({n_iter}); keeping last solved networks.")
                    break

                # Selective rebuild: update only pipes whose evaluation temperature moved >= rebuild_dT_min
                to_rebuild = [
                    (hp_name, t_next)
                    for hp_name, t_next in next_eval_temps.items()
                    if abs(t_next - built_temps[hp_name]) >= rebuild_dT_min
                ]
                unchanged = [
                    hp_name
                    for hp_name, t_next in next_eval_temps.items()
                    if abs(t_next - built_temps[hp_name]) < rebuild_dT_min
                ]

                if not to_rebuild and it > 1:
                    # The CFD solve just completed with resistances already at T_vapor within dT_tol;
                    # mark stationary measured pipes as converged so summary & GUI reflect reality.
                    for hp_name in active_pipes:
                        st = prev_state.get(hp_name)
                        if st and st.get("measured") and abs(float(st["T_vapor"]) - built_temps[hp_name]) < dT_tol:
                            st["converged"] = True
                            for row in reversed(log_rows):
                                if row["iter"] == it and row["pipe"] == hp_name:
                                    row["converged"] = True
                                    break
                    _log("[iter] resistance updates below rebuild_dT_min for all pipes; keeping solved networks.")
                    break

                if to_rebuild:
                    # Brief settle pause so Windows post-processor/solver handles release .asol_priv
                    time.sleep(0.3)
                    rebuilt: list[str] = []
                    for hp_name, t_next in to_rebuild:
                        _delete_boundary_by_name(ipk, hp_name)
                        net = build_pipe_network(ipk, hp_name, pipe_faces[hp_name], res_models[hp_name], t_next)
                        net.create()
                        built_temps[hp_name] = t_next
                        rebuilt.append(hp_name)
                    skip_note = f" (skipped unchanged: {unchanged})" if unchanged else ""
                    _log(f"  [rebuild] updated networks: {rebuilt}{skip_note}")

            # --- Final ensemble summary --------------------------------------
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
                t_v = float(st.get("T_vapor", built_temps[hp_name]))
                qe = float(st.get("Q_evap", 0.0))
                qa = float(st.get("Q_adiab", 0.0))
                qc = float(st.get("Q_cond", 0.0))
                if measured:
                    tot_qe += qe
                    tot_qa += qa
                    tot_qc += qc
                reverse_flow = bool(measured and qe < -1e-6)
                if reverse_flow:
                    _log(f"[warn] {hp_name}: reverse heat flow detected (Q_evap={qe:.2f} W < 0, T_cond > T_evap)")
                r_eff = (
                    (t_e - t_c) / qe
                    if (measured and t_e is not None and t_c is not None and abs(qe) > 1e-9)
                    else None
                )
                r = res_models[hp_name].summary(t_v)
                summary_rows.append(
                    {
                        "pipe": hp_name,
                        "shape": r["shape"],
                        "measured": measured,
                        "converged": converged,
                        "reverse_flow": reverse_flow,
                        "T_evap_C": (t_e - 273.15) if t_e is not None else None,
                        "T_adiab_C": (t_a - 273.15) if t_a is not None else None,
                        "T_cond_C": (t_c - 273.15) if t_c is not None else None,
                        "T_vapor_C": t_v - 273.15,
                        "T_vapor_K": t_v,
                        "Q_evap_W": qe,
                        "Q_adiab_W": qa,
                        "Q_cond_W": qc,
                        "R_eff_KW": r_eff,
                        "R_evap_KW": r["R_evap"],
                        "R_cond_KW": r["R_cond"],
                        "R_wall_ax_KW": r["R_wall_ax"],
                        "R_wick_ax_KW": r["R_wick_ax"],
                        "k_eff": r["k_eff"],
                    }
                )

            _log(
                f"[summary] pipes={len(active_pipes)} (converged={n_conv}/{len(active_pipes)}), "
                f"total Q_evap={tot_qe:.2f} W, Q_adiab={tot_qa:+.2f} W, Q_cond={tot_qc:.2f} W"
            )

            out_cfg = cfg.get("output", {})
            log_csv(_resolve_out_path(out_cfg.get("log", "results/iter_log.csv"), write_dir), log_rows)
            log_csv(_resolve_out_path(out_cfg.get("summary", "results/pipes_summary.csv"), write_dir), summary_rows)
            if save_project_on_finish:
                time.sleep(1.0)
                ipk.save_project()
            _log("[done] networks configured and iterated.")
            return summary_rows
        finally:
            # Release PyAEDT gRPC handle without closing the user's projects or AEDT window.
            ipk.release_desktop(close_projects=False, close_desktop=False)
    finally:
        _LOG_CALLBACK = prev_cb


def _run_as_entry_script() -> bool:
    """True when executed as a script (including AEDT's runpy / exec runners)."""
    return __name__ in ("__main__", "<run_path>", "<string>")


def main(config_name: str = "hp_config.json") -> None:
    # Fresh log file for this run
    try:
        open(_LOG_FILE, "w", encoding="utf-8").close()
    except Exception:
        pass

    # Look next to the script if the bare config filename is not in cwd
    cfg_path = config_name
    if not os.path.exists(cfg_path):
        alt = os.path.join(_script_dir(), cfg_path)
        if os.path.exists(alt):
            cfg_path = alt

    _log(f"[hp_network] starting, cwd={os.getcwd()}")
    _log(f"[hp_network] config resolves to: {os.path.abspath(cfg_path)}")
    try:
        cfg = load_config(cfg_path)
        run(cfg)
    except Exception as exc:
        tb = traceback.format_exc()
        _log(f"[hp_network] FAILED: {exc}")
        try:
            with open(_LOG_FILE, "a", encoding="utf-8") as f:
                f.write("\n[hp_network] TRACEBACK:\n" + tb + "\n")
        except Exception:
            pass


if _run_as_entry_script():
    main()
