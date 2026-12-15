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

    * 3-section, 3-layer node topology (evap / adiab / cond) with a single
      massless vapor node (fan/star to saturation node):
        section faces --R_wall/2 (split by area)--> Wall<sec>
                      --(R_wall/2 + R_wick/2)-----> Wick<sec>
                      --R_wick/2------------------> Vapor (single node)
    * Optional axial conduction (``include_axial_adiabatic``, default True):
              when enabled, adjacent wall nodes are joined by R_wall_ax and
              adjacent wick nodes by R_wick_ax; when disabled, axial wall/wick
              links are omitted entirely (no dummy high-resistance links).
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

        if "include_axial" in cfg:
            self.include_axial = bool(cfg["include_axial"])
        elif "include_axial_conduction" in cfg:
            self.include_axial = bool(cfg["include_axial_conduction"])
        else:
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
# 2D face-based (patch) thermal resistance model (single massless Vapor node)
# ---------------------------------------------------------------------------


class HeatPipe2DResistance:
    """Computes per-face radial resistances to a single massless ``Vapor`` node.

    Designed for 2D heat pipes (e.g. flat boxes sandwiched between CPU and
    heatsink with axially overlapping heating/cooling faces) and vapor chambers
    where faces are NOT pre-assigned to fixed Evap / Adiab / Cond zones.

    Each active CAD face ``i`` of area ``A_i`` connects directly to ``Vapor``
    with resistance inversely proportional to its heat transfer area:

        R_i(T) = (r''_wall(T) + r''_wick(T)) / A_i

    where ``r''_wall = t_wall_eff / k_w(T)`` and ``r''_wick = t_wick_eff / k_eff(T)``:
    - Flat / box cross-section (``t_wall``, ``t_wick``):
      ``t_wall_eff = t_wall``, ``t_wick_eff = t_wick``.
    - Circular cross-section (``r_wall_out``, ``r_wall_in``, ``r_vapor``):
      ``t_wall_eff = r_wall_out * ln(r_wall_out / r_wall_in)``,
      ``t_wick_eff = r_wall_out * ln(r_wall_in / r_vapor)``.
    """

    def __init__(self, cfg: dict):
        dims = cfg.get("dims") or {}
        if "t_wall" in dims and "t_wick" in dims:
            self.shape = "2d_flat"
            self.t_wall = to_meter(dims["t_wall"])
            self.t_wick = to_meter(dims["t_wick"])
            if self.t_wall <= 0.0 or self.t_wick <= 0.0:
                raise ValueError("t_wall and t_wick must be positive")
            self.t_wall_eff = self.t_wall
            self.t_wick_eff = self.t_wick
        elif "r_wall_out" in dims:
            self.shape = "2d_circle"
            r_wall_out = to_meter(dims["r_wall_out"])
            r_wall_in = to_meter(dims["r_wall_in"])
            r_vapor = to_meter(dims["r_vapor"])
            if not (r_wall_out > r_wall_in > r_vapor > 0.0):
                raise ValueError("Circular dims must satisfy r_wall_out > r_wall_in > r_vapor > 0")
            self.r_wall_out = r_wall_out
            self.r_wall_in = r_wall_in
            self.r_vapor = r_vapor
            self.t_wall = r_wall_out - r_wall_in
            self.t_wick = r_wall_in - r_vapor
            self.t_wall_eff = r_wall_out * math.log(r_wall_out / r_wall_in)
            self.t_wick_eff = r_wall_out * math.log(r_wall_in / r_vapor)
        else:
            raise ValueError(
                "2D dims must specify either ('t_wall', 't_wick') "
                "or ('r_wall_out', 'r_wall_in', 'r_vapor')"
            )

        mat = cfg.get("materials") or {}
        self.porosity = float(mat.get("porosity", 0.7))
        self.k_solid = _float(mat.get("k_wick_solid", 16))
        self.k_liquid_points = mat.get("fluid_k_points", None)
        self.fluid_k_constant = _float(mat.get("fluid_k_constant", 60))
        self.k_wall_constant = _float(mat.get("wall_k", 385))
        self.wall_k_points = mat.get("wall_k_points", None)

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

    def r_spec_wall(self, t: float) -> float:
        """Area-specific radial wall resistance [m^2*K/W]."""
        return self.t_wall_eff / self._k_wall(t)

    def r_spec_wick(self, t: float) -> float:
        """Area-specific radial wick resistance [m^2*K/W]."""
        return self.t_wick_eff / self._k_eff(t)

    def r_spec_total(self, t: float) -> float:
        """Total area-specific radial resistance (wall + wick) [m^2*K/W]."""
        return self.r_spec_wall(t) + self.r_spec_wick(t)

    def face_resistance(self, area_m2: float, t: float) -> float:
        """Radial resistance [K/W] from one face of area ``area_m2`` to ``Vapor``."""
        if area_m2 <= 0.0:
            raise ValueError(f"Face area must be positive, got {area_m2}")
        return self.r_spec_total(t) / area_m2

    def summary(self, t: float) -> dict:
        r_sw = self.r_spec_wall(t)
        r_sk = self.r_spec_wick(t)
        return {
            "T_eval": t,
            "shape": self.shape,
            "k_wall": self._k_wall(t),
            "k_liquid": self._k_liquid(t),
            "k_eff": self._k_eff(t),
            "t_wall": self.t_wall,
            "t_wick": self.t_wick,
            "t_wall_eff": self.t_wall_eff,
            "t_wick_eff": self.t_wick_eff,
            "r_spec_wall": r_sw,
            "r_spec_wick": r_sk,
            "r_spec_total": r_sw + r_sk,
        }


# ---------------------------------------------------------------------------
# Empirical dT(Q) characteristic curve model (optional adiabatic section)
# ---------------------------------------------------------------------------


def parse_dt_vs_q_text(text: str) -> list[list[float]]:
    """Parse a 2- or 3-column ``(Q [W], dT [K or C][, dT_evap [K or C]])`` table.

    Supports:
    - Semicolon-delimited CSV with comma decimals (e.g. Russian Excel ``15,0; 2,25`` or ``15,0; 2,25; 0,65``)
    - Tab-delimited clipboard paste with comma or dot decimals (``15,0\\t2,25``)
    - Standard comma-delimited CSV (``15.0, 2.25``) or whitespace-separated rows
    - Optional 3rd column ``dT_evap = T_evap - T_adiab`` [K or C] for explicit Evap/Cond split
    - Optional header rows before numeric data and ``#`` comment lines
    - Optional ``(0, 0)`` origin row (automatically dropped; curve is anchored at ``(0, 0)``)
    """
    cleaned = str(text or "").lstrip("\ufeff")
    parsed: list[list[float]] = []
    started_data = False

    for raw_line in cleaned.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if ";" in line:
            toks = [t.strip().replace(",", ".") for t in line.split(";")]
        elif "\t" in line:
            toks = [t.strip().replace(",", ".") for t in line.split("\t")]
        elif "," in line:
            toks = [t.strip() for t in line.split(",")]
        else:
            toks = line.split()

        while toks and toks[-1] == "":
            toks.pop()

        if len(toks) < 2:
            if not started_data:
                continue
            raise ValueError(f"Cannot parse dT(Q) row (expected 2 or 3 columns): {raw_line!r}")

        try:
            q_val = float(toks[0])
            dt_val = float(toks[1])
        except ValueError:
            if not started_data:
                continue
            raise ValueError(f"Cannot parse dT(Q) row: {raw_line!r}") from None

        dte_val: float | None = None
        if len(toks) >= 3 and toks[2] not in ("", "-", "—", "auto", "none", "None"):
            try:
                dte_val = float(toks[2])
            except ValueError:
                if not started_data:
                    continue
                raise ValueError(f"Cannot parse 3rd column dT_evap in row: {raw_line!r}") from None

        started_data = True
        if abs(q_val) < 1e-12 and abs(dt_val) < 1e-12:
            continue
        if q_val <= 0.0 or dt_val <= 0.0:
            raise ValueError(
                f"dT(Q) points must have Q > 0 and dT > 0 (got Q={q_val}, dT={dt_val}). "
                "Start the table at the first measured Q > 0 (origin (0, 0) is implicit)."
            )
        if dte_val is not None:
            if dte_val <= 0.0 or dte_val >= dt_val:
                raise ValueError(
                    f"dT_evap must satisfy 0 < dT_evap < dT (got Q={q_val}, dT={dt_val}, dT_evap={dte_val})."
                )
            parsed.append([q_val, dt_val, dte_val])
        else:
            parsed.append([q_val, dt_val])

    if not parsed:
        raise ValueError("No valid (Q, dT) data rows found.")

    parsed.sort(key=lambda row: row[0])
    for r1, r2 in zip(parsed, parsed[1:]):
        if abs(r2[0] - r1[0]) < 1e-9:
            raise ValueError(f"Duplicate Q={r1[0]} W in dT(Q) table.")

    return parsed


class EmpiricalHeatPipeCurve:
    """Empirical heat-pipe resistance model defined by measured surface ``dT(Q)`` points.

    Each entry in ``dT_vs_Q`` is ``[Q_W, dT_K]`` or ``[Q_W, dT_K, dT_evap_K]`` where
    ``dT_K = T_evap - T_cond`` and the optional ``dT_evap_K = T_evap - T_adiab`` fixes the
    evaporator vs condenser resistance split (setting the adiabatic / core temperature
    explicitly along the curve). When ``dT_evap_K`` is omitted, ``R_evap`` and ``R_cond``
    are split inversely by CAD section areas.

    The curve is anchored at ``(0, 0)`` so ``R_tot(Q) = dT_1 / Q_1`` for ``0 <= |Q| <= Q_1``,
    piecewise-linear in ``dT(|Q|)`` across ``[Q_1, Q_max]``, and linearly extrapolated
    with a non-decreasing resistance slope above ``Q_max`` (dryout region).
    """

    def __init__(self, cfg: dict):
        raw_pts = cfg.get("dT_vs_Q")
        if not raw_pts or not isinstance(raw_pts, (list, tuple)):
            raise ValueError("Empirical mode requires a non-empty 'dT_vs_Q' list of [Q_W, dT_K] points.")

        rows: list[tuple[float, float, float | None]] = []
        for idx, entry in enumerate(raw_pts):
            if not isinstance(entry, (list, tuple)) or len(entry) < 2:
                raise ValueError(f"dT_vs_Q entry #{idx + 1} must be [Q_W, dT_K] or [Q_W, dT_K, dT_evap_K], got {entry!r}")
            q_val = float(entry[0])
            dt_val = float(entry[1])
            dte_val: float | None = None
            if len(entry) >= 3 and entry[2] is not None and str(entry[2]).strip() != "":
                dte_val = float(entry[2])
            if abs(q_val) < 1e-12 and abs(dt_val) < 1e-12:
                continue
            if q_val <= 0.0 or dt_val <= 0.0:
                raise ValueError(
                    f"dT_vs_Q points must have Q > 0 and dT > 0 (got Q={q_val}, dT={dt_val})."
                )
            if dte_val is not None and (dte_val <= 0.0 or dte_val >= dt_val):
                raise ValueError(
                    f"dT_vs_Q entry #{idx + 1}: dT_evap must satisfy 0 < dT_evap < dT "
                    f"(got Q={q_val}, dT={dt_val}, dT_evap={dte_val})."
                )
            rows.append((q_val, dt_val, dte_val))

        if not rows:
            raise ValueError("dT_vs_Q must contain at least one point with Q > 0 and dT > 0.")

        rows.sort(key=lambda r: r[0])
        for r1, r2 in zip(rows, rows[1:]):
            if abs(r2[0] - r1[0]) < 1e-9:
                raise ValueError(f"Duplicate Q={r1[0]} W in dT_vs_Q table.")

        pts: list[tuple[float, float]] = [(r[0], r[1]) for r in rows]
        self.shape = "empirical"
        self.points: list[tuple[float, float]] = pts
        self.q_min = pts[0][0]
        self.q_max = pts[-1][0]
        self.dt_min = pts[0][1]
        self.dt_max = pts[-1][1]
        self.strictly_increasing_dt = all(b[1] > a[1] for a, b in zip(pts, pts[1:]))

        secant_last = self.dt_max / self.q_max
        if len(pts) >= 2:
            q_prev, dt_prev = pts[-2]
            self._slope_last = max((self.dt_max - dt_prev) / (self.q_max - q_prev), secant_last)
        else:
            self._slope_last = secant_last

        # Optional evaporator-side drop dT_evap(Q) = T_evap - T_adiab
        known_fracs = [(q, dte / dt) for q, dt, dte in rows if dte is not None]
        if known_fracs:
            evap_pts: list[tuple[float, float]] = []
            for q, dt, dte in rows:
                if dte is not None:
                    evap_pts.append((q, dte))
                else:
                    # Interpolate fraction alpha_e from known neighbors (clamped at ends)
                    if q <= known_fracs[0][0]:
                        frac = known_fracs[0][1]
                    elif q >= known_fracs[-1][0]:
                        frac = known_fracs[-1][1]
                    else:
                        frac = known_fracs[0][1]
                        for (q0, f0), (q1, f1) in zip(known_fracs, known_fracs[1:]):
                            if q0 <= q <= q1:
                                frac = f0 + (f1 - f0) * (q - q0) / (q1 - q0)
                                break
                    evap_pts.append((q, min(max(frac, 1e-3), 1.0 - 1e-3) * dt))
            self.evap_dt_points: list[tuple[float, float]] | None = evap_pts
            self.has_evap_split = True
            self.dte_min = evap_pts[0][1]
            self.dte_max = evap_pts[-1][1]
            if len(evap_pts) >= 2:
                q_prev_e, dte_prev = evap_pts[-2]
                raw_slope_e = (self.dte_max - dte_prev) / (self.q_max - q_prev_e)
                self._slope_evap_last = min(max(raw_slope_e, 0.0), self._slope_last)
            else:
                self._slope_evap_last = self.dte_max / self.q_max
        else:
            self.evap_dt_points = None
            self.has_evap_split = False
            self.dte_min = None
            self.dte_max = None
            self._slope_evap_last = None

        default_q0 = 0.5 * (self.q_min + self.q_max)
        init_q = cfg.get("initial_power")
        if init_q is not None and str(init_q).strip() != "":
            q0 = float(init_q)
            if q0 <= 0.0:
                raise ValueError(f"initial_power must be positive, got {q0}")
            self.initial_power = q0
        else:
            self.initial_power = default_q0

    def delta_t(self, q: float) -> float:
        """Return curve surface temperature drop ``dT(|Q|)`` [K] for power ``q`` [W]."""
        q_abs = abs(float(q))
        if q_abs <= self.q_min:
            return (self.dt_min / self.q_min) * q_abs
        if q_abs >= self.q_max:
            return self.dt_max + self._slope_last * (q_abs - self.q_max)
        for (q0, dt0), (q1, dt1) in zip(self.points, self.points[1:]):
            if q0 <= q_abs <= q1:
                return dt0 + (dt1 - dt0) * (q_abs - q0) / (q1 - q0)
        return self.dt_max

    def delta_t_evap(self, q: float) -> float | None:
        """Return evaporator-to-adiabatic drop ``dT_evap(|Q|)`` [K], or ``None`` if not specified."""
        if not self.has_evap_split or self.evap_dt_points is None:
            return None
        q_abs = abs(float(q))
        if q_abs <= self.q_min:
            return (self.dte_min / self.q_min) * q_abs
        if q_abs >= self.q_max:
            return self.dte_max + self._slope_evap_last * (q_abs - self.q_max)
        for (q0, dte0), (q1, dte1) in zip(self.evap_dt_points, self.evap_dt_points[1:]):
            if q0 <= q_abs <= q1:
                return dte0 + (dte1 - dte0) * (q_abs - q0) / (q1 - q0)
        return self.dte_max

    def evap_fraction(self, q: float) -> float | None:
        """Return ``R_evap / R_tot = dT_evap(|Q|) / dT(|Q|)`` in ``(0, 1)``, or ``None`` for auto CAD area split."""
        if not self.has_evap_split:
            return None
        q_abs = abs(float(q))
        if q_abs <= self.q_min:
            frac = self.dte_min / self.dt_min
        else:
            dt_tot = self.delta_t(q_abs)
            dte = self.delta_t_evap(q_abs)
            frac = (dte / dt_tot) if (dte is not None and dt_tot > 1e-12) else (self.dte_min / self.dt_min)
        return min(max(frac, 1e-3), 1.0 - 1e-3)

    def r_total(self, q: float) -> float:
        """Return total pipe thermal resistance ``R_tot(|Q|) = dT(|Q|)/|Q|`` [K/W]."""
        q_abs = abs(float(q))
        if q_abs <= self.q_min:
            return max(self.dt_min / self.q_min, 1e-7)
        return max(self.delta_t(q_abs) / q_abs, 1e-7)

    def q_from_delta_t(self, dt: float) -> float:
        """Inverse lookup ``Q(|dT|)`` [W] along a strictly increasing ``dT(Q)`` curve."""
        dt_abs = abs(float(dt))
        if dt_abs <= self.dt_min:
            return self.q_min * (dt_abs / self.dt_min)
        if dt_abs >= self.dt_max:
            return self.q_max + (dt_abs - self.dt_max) / self._slope_last
        for (q0, dt0), (q1, dt1) in zip(self.points, self.points[1:]):
            if dt0 <= dt_abs <= dt1:
                if dt1 == dt0:
                    return q0
                return q0 + (q1 - q0) * (dt_abs - dt0) / (dt1 - dt0)
        return self.q_max

    def _solve_load_line_q(self, dt_open: float, r_ext: float) -> float:
        """Intersect ``dT_curve(q) = dt_open - r_ext * q`` for ``q > 0`` via bisection."""
        def f(q: float) -> float:
            return self.delta_t(q) + r_ext * q - dt_open

        if r_ext > 0.0:
            q_hi = max(dt_open / r_ext, self.q_min)
        else:
            q_hi = max(self.q_max, self.q_min)
        while f(q_hi) < 0.0:
            q_hi *= 2.0
            if q_hi > 1e9:
                break

        q_lo = 0.0
        for _ in range(60):
            q_mid = 0.5 * (q_lo + q_hi)
            if f(q_mid) < 0.0:
                q_lo = q_mid
            else:
                q_hi = q_mid
        return 0.5 * (q_lo + q_hi)

    def _solve_load_line_r(self, dt_open: float, r_ext: float) -> float:
        """Return ``R_tot(q*)`` at the load-line intersection."""
        return self.r_total(self._solve_load_line_q(dt_open, r_ext))

    def target_operating_point(
        self,
        q_cfd: float,
        dt_cfd: float,
        prev_q: float | None = None,
        prev_dt: float | None = None,
    ) -> tuple[float, float]:
        """Return stabilized ``(R_raw, Q_target)`` using 2-point CFD load-line intersection when available."""
        q1 = abs(float(q_cfd))
        dt1 = abs(float(dt_cfd))

        if prev_q is not None and prev_dt is not None and self.strictly_increasing_dt and dt1 > 1e-12:
            q0 = abs(float(prev_q))
            dt0 = abs(float(prev_dt))
            dq = q1 - q0
            ddt = dt1 - dt0
            q_ref = max(q0, q1, 1e-9)
            dt_ref = max(dt0, dt1, 1e-9)
            if abs(dq) <= 1e-7 * q_ref and abs(ddt) > 1e-7 * dt_ref:
                return self.r_total(q1), q1
            if abs(ddt) <= 1e-7 * dt_ref and abs(dq) > 1e-7 * q_ref:
                q_star = self._solve_load_line_q(dt1, 0.0)
                return self.r_total(q_star), q_star
            if dq * ddt < 0.0:
                r_ext = -ddt / dq
                dt_open = dt1 + r_ext * q1
                if dt_open > 0.0:
                    q_star = self._solve_load_line_q(dt_open, r_ext)
                    return self.r_total(q_star), q_star

        r_q = self.r_total(q1)
        if not self.strictly_increasing_dt or dt1 <= 1e-12:
            return r_q, q1
        if dt1 <= self.dt_min:
            r_dt = max(self.dt_min / self.q_min, 1e-7)
            q_inv = self.q_min * (dt1 / self.dt_min)
        else:
            q_inv = self.q_from_delta_t(dt1)
            r_dt = max(dt1 / q_inv, 1e-7) if q_inv > 1e-12 else r_q
        q_star = math.sqrt(q1 * q_inv) if (q1 > 0.0 and q_inv > 0.0) else max(q1, q_inv)
        return max(math.sqrt(r_q * r_dt), 1e-7), q_star

    def r_target(
        self,
        q_cfd: float,
        dt_cfd: float,
        prev_q: float | None = None,
        prev_dt: float | None = None,
    ) -> float:
        """Return stabilized next target resistance using 2-point CFD load-line intersection when available."""
        return self.target_operating_point(q_cfd, dt_cfd, prev_q=prev_q, prev_dt=prev_dt)[0]

    def summary(self, q_eval: float) -> dict:
        r_vals = [dt / q for q, dt in self.points]
        dt_ev = self.delta_t(q_eval)
        dte_ev = self.delta_t_evap(q_eval)
        return {
            "shape": "empirical",
            "Q_eval": abs(float(q_eval)),
            "dT_eval": dt_ev,
            "dT_evap_eval": dte_ev,
            "dT_cond_eval": (dt_ev - dte_ev) if dte_ev is not None else None,
            "evap_fraction": self.evap_fraction(q_eval),
            "has_evap_split": self.has_evap_split,
            "R_tot": self.r_total(q_eval),
            "Q_min": self.q_min,
            "Q_max": self.q_max,
            "R_min": min(r_vals),
            "R_max": max(r_vals),
            "n_points": len(self.points),
        }


# ---------------------------------------------------------------------------
# Geometry / named-selection handling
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


def resolve_named_selection_faces(ipk, ns_name) -> list[int]:
    """Resolve a named selection (or a raw list of face ids) to face ids.

    Supports newer PyAEDT (``modeler.get_named_selection_objects``), AEDT 2026.1
    native ``oEditor.GetEntityIDsContainedByNamedSelection`` (works even on
    bundled v261 PyAEDT without the Python wrapper), live 3D Modeler ``Lists``
    OO properties, ``modeler.user_lists``, and saved ``ModelSetup`` blocks.
    """
    if isinstance(ns_name, list):
        return [int(x) for x in ns_name]
    if isinstance(ns_name, str):
        s_trim = ns_name.strip()
        if s_trim.startswith("[") and s_trim.endswith("]"):
            parsed = _coerce_face_id_list(s_trim)
            if parsed:
                return parsed
        ns_name = s_trim

    # 1. High-level PyAEDT >= 2026.1 wrapper (when installed PyAEDT includes PR #7832+)
    getter = getattr(ipk.modeler, "get_named_selection_objects", None)
    if callable(getter):
        try:
            fids = _coerce_face_id_list(getter(ns_name))
            if fids:
                return fids
        except Exception:
            pass

    # 2. Direct native AEDT 2026.1 oEditor API (works on bundled v261 PyAEDT too!)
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

        # 3. Live 3D Modeler OO child object (only if ns_name is in a valid child type)
        get_types = getattr(oeditor, "GetChildTypes", None)
        get_names = getattr(oeditor, "GetChildNames", None)
        get_obj = getattr(oeditor, "GetChildObject", None)
        if callable(get_types) and callable(get_names) and callable(get_obj):
            try:
                valid_types = [
                    str(ct) for ct in (get_types() or [])
                    if any(k in str(ct).lower() for k in ("named", "selection", "list"))
                ]
                in_oo = False
                for ct in valid_types:
                    if ns_name in [str(n) for n in (get_names(ct) or [])]:
                        in_oo = True
                        break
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

    # 4. Fallback: modeler.user_lists (AEDT < 2026.1 or saved .aedt lists)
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

    # 5. Fallback: saved .aedt ModelSetup geometry operations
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


def _resolve_2d_face_spec(ipk, spec) -> list[tuple[int, str | None]]:
    """Resolve a 2D face specification into ``[(fid, single_face_ns_or_None), ...]``.

    Supports:
    - a single Named Selection string (e.g. ``"NS_HP1"``);
    - a list of Named Selection strings (e.g. ``["NS_BOT_HP1", "NS_TOP_HP1"]``);
    - a list of integer face IDs (e.g. ``[12, 15]``).
    """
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
    """Resolve and validate active CAD faces and areas [m^2] for a 2D pipe.

    Accepts ``named_selections["faces"]`` (single NS name, list of NS names, or
    list of face IDs), or falls back to the union of any ``evap`` / ``adiab`` /
    ``cond`` Named Selections. Requires at least 2 valid faces per pipe.

    Returns ``(face_areas, clean_face_ns)`` where ``clean_face_ns[fid]`` is a
    clean single-face Named Selection name usable by batched ``FieldSummary``
    with zero modeler edits during iterations.
    """
    ns = cfg.get("named_selections") or {}
    pairs: list[tuple[int, str | None]] = []

    if ns.get("faces") is not None and ns.get("faces") != "" and ns.get("faces") != []:
        pairs.extend(_resolve_2d_face_spec(ipk, ns["faces"]))
    else:
        for sec in ("evap", "adiab", "cond"):
            raw_sec = ns.get(sec)
            if raw_sec is None or raw_sec == "" or raw_sec == []:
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

    ns_cache = existing_ns if existing_ns is not None else set(_list_named_selections(ipk))
    clean_face_ns: dict[int, str | None] = {}
    hp_tok = _sanitize_var_token(hp_name)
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
                _log(f"  [info] {hp_name}/f{fid}: could not create per-face NS '{auto_ns}' ({exc})")
                clean_face_ns[fid] = None
        else:
            clean_face_ns[fid] = None

    total_mm2 = sum(face_areas.values()) * 1e6
    _log(
        f"  {hp_name} (2D): {len(face_areas)} active face(s) {list(face_areas)} "
        f"(total area={total_mm2:.1f} mm^2)"
    )
    return face_areas, clean_face_ns


# ---------------------------------------------------------------------------
# Network resistance assembly & Icepak NetworkObject construction
# ---------------------------------------------------------------------------


def compute_network_resistances(
    res: HeatPipeResistance,
    sec_areas: dict[str, dict[int, float]],
    t_eval: float,
) -> dict:
    """Compute the complete set of radial and optional axial link resistances at ``t_eval``.

    Shared by both ``build_pipe_network()`` and ``compute_pipe_state()`` so the
    analytical Kirchhoff solver uses the exact same resistor graph pushed to Icepak.
    All section wick nodes connect directly to a single massless ``Vapor`` node.
    When ``res.include_axial`` is ``False``, axial wall/wick links are omitted
    entirely (and an unfaced adiabatic section is skipped to avoid dead-end stubs).
    """
    adiab_faces = sec_areas.get("Adiab") or {}
    has_adiab_faces = bool(adiab_faces) and sum(adiab_faces.values()) > 0.0
    has_adiab = res.L_adiab > 0.0 and (res.include_axial or has_adiab_faces)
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

    if res.include_axial:
        rw1, rw2 = res.r_wall_axial(t_eval)
        rk1, rk2 = res.r_wick_axial(t_eval)
        r_wall_ax: tuple[float, ...] = (rw1, rw2) if has_adiab else (rw1 + rw2,)
        r_wick_ax: tuple[float, ...] = (rk1, rk2) if has_adiab else (rk1 + rk2,)
    else:
        r_wall_ax = ()
        r_wick_ax = ()

    return {
        "has_adiab": has_adiab,
        "include_axial": res.include_axial,
        "sections": sections,
        "radial": radial,
        "axial": {
            "wall": r_wall_ax,
            "wick": r_wick_ax,
        },
    }


def compute_2d_network_resistances(
    res: HeatPipe2DResistance,
    face_areas: dict[int, float],
    t_eval: float,
) -> dict:
    """Compute per-face radial resistances to the single ``Vapor`` node at ``t_eval``."""
    r_sw = res.r_spec_wall(t_eval)
    r_sk = res.r_spec_wick(t_eval)
    r_st = r_sw + r_sk
    face_links = {fid: r_st / area for fid, area in face_areas.items()}
    return {
        "r_spec_wall": r_sw,
        "r_spec_wick": r_sk,
        "r_spec_total": r_st,
        "face_links": face_links,
    }


_ITER_SETUP_SUFFIX = "_HP_Iter"


def _boundary_exists(ipk, name: str) -> bool:
    """Return True if a boundary named ``name`` exists in the active design.

    Never accesses ``ipk.boundaries`` (which crashes with ``KeyError: ''`` on
    AEDT 2026.1 saved Network link arrays via ``NetworkObject._update_from_props``).
    """
    if not name:
        return False
    odesign = getattr(ipk, "odesign", None)
    oboundary = getattr(ipk, "oboundary", None)
    get_oo_obj = getattr(ipk, "get_oo_object", None)
    get_oo_nm = getattr(ipk, "get_oo_name", None)

    if callable(get_oo_obj) and callable(get_oo_nm) and odesign is not None:
        for folder in ("Thermal", "Boundaries"):
            try:
                folder_obj = get_oo_obj(odesign, folder)
                if folder_obj is not None and name in (get_oo_nm(folder_obj) or []):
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


def _delete_boundary_by_name(ipk, name: str) -> bool:
    """Delete any boundary with the given name via native AEDT API without touching ``ipk.boundaries``."""
    if not name:
        return False

    removed = False
    oboundary = getattr(ipk, "oboundary", None)
    if _boundary_exists(ipk, name) and oboundary is not None:
        try:
            oboundary.DeleteBoundaries([name])
            removed = True
        except Exception as exc:
            _log(f"[warn] could not delete old network '{name}': {exc}")

    # Purge in-memory PyAEDT caches without triggering lazy property evaluation
    cached_bounds = getattr(ipk, "_boundaries", None)
    if isinstance(cached_bounds, dict):
        cached_bounds.pop(name, None)
    raw_ddict = getattr(ipk, "_design_dictionary", None)
    if isinstance(raw_ddict, dict):
        bdict = raw_ddict.get("BoundarySetup", {}).get("Boundaries")
        if isinstance(bdict, dict):
            bdict.pop(name, None)
    return removed


def _sanitize_var_token(text: str) -> str:
    """Convert an arbitrary identifier into an AEDT-safe variable token."""
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", str(text or ""))
    return cleaned or "x"


def _make_link_var_name(link_name: str) -> str:
    return f"_hp_{_sanitize_var_token(link_name)}"


def _meta_temp_var_name(hp_name: str) -> str:
    return f"_hp_meta_T_{_sanitize_var_token(hp_name)}"


def _meta_r_var_name(hp_name: str) -> str:
    return f"_hp_meta_R_{_sanitize_var_token(hp_name)}"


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
    existing_vars: dict[str, str] | None = None,
) -> bool:
    """Create or update a local design variable on ``ipk`` without touching ``.aedt`` on disk."""
    odesign = getattr(ipk, "odesign", None)
    known = existing_vars if existing_vars is not None else _get_design_variables(ipk)

    if name in known:
        set_val = getattr(odesign, "SetVariableValue", None)
        if callable(set_val):
            try:
                set_val(name, str(value))
                known[name] = str(value)
                return True
            except Exception:
                pass

    if hasattr(ipk, "__setitem__"):
        try:
            ipk[name] = str(value)
            known[name] = str(value)
            return True
        except Exception:
            pass

    set_val = getattr(odesign, "SetVariableValue", None)
    if callable(set_val):
        try:
            set_val(name, str(value))
            known[name] = str(value)
            return True
        except Exception:
            pass

    mock_vars = getattr(ipk, "_design_vars", None)
    if isinstance(mock_vars, dict):
        mock_vars[name] = str(value)
        known[name] = str(value)
        return True
    return False


def _snapshot_nominal_variation(ipk) -> dict[str, str]:
    """Capture the exact nominal design-variable dict used by AEDT SolutionManager."""
    odesign = getattr(ipk, "odesign", None)
    get_nom = getattr(odesign, "GetNominalVariation", None)
    if callable(get_nom):
        try:
            nom_str = str(get_nom() or "")
            parsed = dict(re.findall(r"(\S+?)='([^']*)'", nom_str))
            if parsed:
                return parsed
        except Exception:
            pass
    return _get_design_variables(ipk)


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


def _push_pipe_network(
    ipk,
    net,
    meta_var: tuple[str, str] | None = None,
    edit_existing: bool = False,
) -> bool:
    """Push ``net`` to AEDT using local ``_hp_*`` design variables for every R-link.

    Returns ``True`` when the network in Icepak is parameterized by design variables
    (so future iterations only need ``SetVariableValue`` with zero boundary edits),
    or ``False`` if it fell back to literal numeric link values.
    """
    link_values: dict[str, float] = dict(getattr(net, "_hp_link_values", None) or {})
    existing_vars = _get_design_variables(ipk)

    link_var_map: dict[str, str] = {}
    vars_ok = bool(link_values)
    for lname, r_val in link_values.items():
        vname = _make_link_var_name(lname)
        if _set_design_variable(ipk, vname, f"{r_val:.6e}cel_per_w", existing_vars=existing_vars):
            link_var_map[lname] = vname
        else:
            vars_ok = False
            break
    if vars_ok and meta_var is not None:
        _set_design_variable(ipk, meta_var[0], meta_var[1], existing_vars=existing_vars)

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
                net.props["Links"] = {
                    ln: lv.props for ln, lv in net.links.items()
                }
            if net.props.get("Nodes", None):
                net.props["Nodes"] = {
                    nn: nv.props for nn, nv in net.nodes.items()
                }
            clean_args = net._clean_list(net._get_args())
            param_args = _substitute_link_vars_in_args(clean_args, link_var_map)

            if edit_existing and callable(edit_fn):
                try:
                    edit_fn(net.name, param_args)
                    return True
                except Exception as exc:
                    _log(f"  [info] EditNetworkBoundary('{net.name}') failed ({exc}); reassigning network.")
                    _delete_boundary_by_name(ipk, net.name)
            assign_fn(param_args)
            return True
        except Exception as exc:
            _log(f"  [info] parameterized AssignNetworkBoundary failed for '{net.name}' ({exc}); using standard create().")

    # Fallback path (including simple mock objects without _get_args/_clean_list)
    if edit_existing:
        _delete_boundary_by_name(ipk, net.name)
    if vars_ok and hasattr(net, "links") and isinstance(net.links, dict):
        # For lightweight test mocks that inspect net.links + _design_vars
        net._hp_var_map = dict(link_var_map)
    net.create()
    return bool(vars_ok and isinstance(getattr(ipk, "_design_vars", None), dict))


def _update_pipe_network(
    ipk,
    hp_name: str,
    net,
    meta_var: tuple[str, str] | None,
    is_parameterized: bool,
) -> tuple[bool, bool]:
    """Update a pipe's resistances. Returns ``(now_parameterized, boundary_edited)``."""
    link_values: dict[str, float] = dict(getattr(net, "_hp_link_values", None) or {})
    if is_parameterized and link_values:
        existing_vars = _get_design_variables(ipk)
        ok = True
        for lname, r_val in link_values.items():
            vname = _make_link_var_name(lname)
            if not _set_design_variable(ipk, vname, f"{r_val:.6e}cel_per_w", existing_vars=existing_vars):
                ok = False
                break
        if ok:
            if meta_var is not None:
                _set_design_variable(ipk, meta_var[0], meta_var[1], existing_vars=existing_vars)
            return True, False

    now_param = _push_pipe_network(ipk, net, meta_var=meta_var, edit_existing=True)
    return now_param, True


def _delete_setup_if_exists(ipk, setup_name: str) -> bool:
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
            _log(f"[warn] could not delete helper setup '{setup_name}': {exc}")
            return False
    return False


def _prepare_continuation_setup(
    ipk,
    base_setup_name: str,
    iter_setup_name: str,
    baseline_params: dict[str, str],
    frozen_flow: bool,
) -> tuple[bool, bool]:
    """Create and configure ``iter_setup_name`` cloned from ``base_setup_name``.

    Configures ``RestartSoln`` pointing to ``base_setup_name`` at ``baseline_params``
    (preserving mesh and baseline flow/temperature fields without touching
    ``base_setup_name``) and optionally enables ``Frozen Flow Simulation``.
    Returns ``(ok, effective_frozen_flow)``.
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
        _delete_setup_if_exists(ipk, iter_setup_name)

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

        # Assemble full setup property dict preserving user's base_setup_name settings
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

        get_setup_fn = getattr(ipk, "get_setup", None)
        if callable(get_setup_fn):
            try:
                base_obj = get_setup_fn(base_setup_name)
                raw_props = getattr(base_obj, "props", None)
                if raw_props:
                    props_dict.update(copy.deepcopy(dict(raw_props)))
            except Exception:
                pass

        # Overlay live OO properties from Analysis/<base_setup_name> in case user edited Setup1 without saving
        odesign = getattr(ipk, "odesign", None)
        get_oo_obj = getattr(ipk, "get_oo_object", None)
        get_oo_props = getattr(ipk, "get_oo_properties", None)
        get_oo_val = getattr(ipk, "get_oo_property_value", None)
        if callable(get_oo_obj) and callable(get_oo_props) and callable(get_oo_val) and odesign is not None:
            try:
                an_oo = get_oo_obj(odesign, "Analysis")
                if an_oo is not None:
                    oo_prop_names = list(get_oo_props(an_oo, base_setup_name) or [])
                    for pname in oo_prop_names:
                        if pname in props_dict:
                            props_dict[pname] = get_oo_val(an_oo, base_setup_name, pname)
            except Exception:
                pass

        for strip_key in ("ID", "SetupType", "Name", "NextUniqueID", "MoveBackwards"):
            props_dict.pop(strip_key, None)

        has_flow = bool(props_dict.get("Include Flow", True))
        effective_frozen = bool(frozen_flow and has_flow)
        if frozen_flow and not has_flow:
            _log(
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
        _log(f"  [warn] could not configure continuation setup '{iter_setup_name}': {exc}")
        _delete_setup_if_exists(ipk, iter_setup_name)
        return False, False


def build_pipe_network(
    ipk,
    hp_name: str,
    sec_areas: dict[str, dict[int, float]],
    res: HeatPipeResistance,
    t_eval: float,
):
    """Build and return an unpushed ``NetworkObject`` for one heat pipe.

    Single-vapor-node topology with optional axial wall/wick conduction:

        section faces --R_wall/2 (area-split)--> Wall<sec> --(R_wall/2 + R_wick/2)--> Wick<sec> --R_wick/2--> Vapor
        optional axial (wall):  WallEvap <-R_wall_ax-> [WallAdiab <-R_wall_ax->] WallCond
        optional axial (wick):  WickEvap <-R_wick_ax-> [WickAdiab <-R_wick_ax->] WickCond

    When ``include_axial`` is ``False``, axial wall/wick links are omitted
    completely (pure radial fan into the single massless ``Vapor`` node).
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

    # ---- internal nodes: wall + wick per section + single massless vapor node
    for sec in sections:
        net.add_internal_node(f"{hp_name}_Wall{sec}", power="0W")
        net.add_internal_node(f"{hp_name}_Wick{sec}", power="0W")
    vapor_node = f"{hp_name}_Vapor"
    net.add_internal_node(vapor_node, power="0W")

    # ---- radial links: faces -> wall -> wick -> single vapor node -----------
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

    # ---- optional axial conduction links: wall & wick -----------------------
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

    net._hp_link_values = link_values
    return net


def compute_empirical_resistances(
    r_tot: float,
    sec_areas: dict[str, dict[int, float]],
    evap_frac: float | None = None,
) -> dict:
    """Split total empirical resistance ``r_tot`` [K/W] across Evap, Cond, and optional Adiab.

    Guarantees ``R_evap + R_cond == r_tot`` and parallel per-face area splitting so
    no internal pipe dimensions are needed in empirical mode. When ``evap_frac`` is
    provided (from 3-column ``[Q, dT, dT_evap]`` curves), ``R_evap = evap_frac * r_tot``
    and ``R_cond = (1 - evap_frac) * r_tot``; otherwise they are split inversely by
    Evap/Cond CAD areas. If ``Adiab`` faces are present, they connect to ``Core`` with
    the same effective radial specific resistance ``r''_eff / A_adiab`` so the adiabatic
    surface tracks the transport-zone temperature ``T_core`` cleanly.
    """
    r_tot = max(float(r_tot), 1e-7)
    evap_faces = sec_areas["Evap"]
    cond_faces = sec_areas["Cond"]
    adiab_faces = sec_areas.get("Adiab") or {}
    a_evap = sum(evap_faces.values())
    a_cond = sum(cond_faces.values())
    a_adiab = sum(adiab_faces.values())
    if a_evap <= 0.0 or a_cond <= 0.0:
        raise ValueError("Empirical network requires positive total CAD face area on both Evap and Cond.")

    if evap_frac is not None:
        alpha_evap = min(max(float(evap_frac), 1e-3), 1.0 - 1e-3)
        alpha_cond = 1.0 - alpha_evap
    else:
        alpha_evap = a_cond / (a_evap + a_cond)
        alpha_cond = a_evap / (a_evap + a_cond)
    r_evap = max(alpha_evap * r_tot, 1e-7)
    r_cond = max(alpha_cond * r_tot, 1e-7)

    evap_links = {fid: max(r_evap * (a_evap / area), 1e-7) for fid, area in evap_faces.items()}
    cond_links = {fid: max(r_cond * (a_cond / area), 1e-7) for fid, area in cond_faces.items()}
    if a_adiab > 0.0:
        r_spec_adiab = r_tot * (a_evap * a_cond) / (a_evap + a_cond)
        r_adiab: float | None = max(r_spec_adiab / a_adiab, 1e-7)
        adiab_links = {fid: max(r_adiab * (a_adiab / area), 1e-7) for fid, area in adiab_faces.items()}
    else:
        r_adiab = None
        adiab_links = {}

    return {
        "R_tot": r_evap + r_cond,
        "R_evap": r_evap,
        "R_adiab": r_adiab,
        "R_cond": r_cond,
        "evap_frac": r_evap / (r_evap + r_cond),
        "evap_links": evap_links,
        "adiab_links": adiab_links,
        "cond_links": cond_links,
    }


def build_empirical_pipe_network(
    ipk,
    hp_name: str,
    sec_areas: dict[str, dict[int, float]],
    r_tot: float,
    evap_frac: float | None = None,
):
    """Build an unpushed star ``NetworkObject`` (``Evap <-> Core <-> Cond`` + optional ``Adiab <-> Core``)."""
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
        net.add_link(
            f"{hp_name}_EvapFace_f{fid}",
            core_node,
            f"{r_link:.6e}cel_per_w",
            name=lname,
        )
        link_values[lname] = float(r_link)
    for fid, r_link in er["adiab_links"].items():
        lname = f"{hp_name}_R_Face{fid}_CoreAdiab"
        net.add_link(
            f"{hp_name}_AdiabFace_f{fid}",
            core_node,
            f"{r_link:.6e}cel_per_w",
            name=lname,
        )
        link_values[lname] = float(r_link)
    for fid, r_link in er["cond_links"].items():
        lname = f"{hp_name}_R_Face{fid}_CoreCond"
        net.add_link(
            f"{hp_name}_CondFace_f{fid}",
            core_node,
            f"{r_link:.6e}cel_per_w",
            name=lname,
        )
        link_values[lname] = float(r_link)
    net._hp_link_values = link_values
    return net


def build_2d_pipe_network(
    ipk,
    hp_name: str,
    face_areas: dict[int, float],
    res: HeatPipe2DResistance,
    t_eval: float,
):
    """Build and return an unpushed 2D face-based star ``NetworkObject``.

    Every active CAD face ``fid`` connects independently to the single massless
    ``<HP>_Vapor`` node with resistance ``R_i = (r''_wall + r''_wick) / A_i``.
    No faces are pre-labeled as evaporator or condenser — each face's heat flow
    direction is determined automatically by the CFD solution.
    """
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

    net._hp_link_values = link_values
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


def read_2d_face_temps(
    ipk,
    pipe_face_areas: dict[str, dict[int, float]],
    setup: str,
    clean_face_ns_map: dict[str, dict[int, str | None]] | None = None,
) -> dict[str, dict[int, float | None]]:
    """Read surface-averaged temperature (K) for EVERY active face of EVERY 2D pipe.

    Uses a single batched ``FieldSummary`` call across all pipes and faces
    (querying clean per-face Named Selections with zero modeler edits during
    iterations), falling back to per-face ``evaluate_faces_quantity``.
    """
    setup_sweep = _resolve_setup_sweep(ipk, setup)
    out: dict[str, dict[int, float | None]] = {
        hp_name: {fid: None for fid in fdict}
        for hp_name, fdict in pipe_face_areas.items()
    }
    tasks: list[tuple[str, int, str | None]] = []
    for hp_name, fdict in pipe_face_areas.items():
        pipe_clean = (clean_face_ns_map or {}).get(hp_name, {})
        for fid in fdict:
            tasks.append((hp_name, fid, pipe_clean.get(fid)))

    if not tasks:
        return out

    create_fs = getattr(getattr(ipk, "post", None), "create_field_summary", None)
    if callable(create_fs):
        temp_names: list[str] = []
        try:
            fs = create_fs()
            for hp_name, fid, c_ns in tasks:
                if c_ns:
                    geom_name = c_ns
                else:
                    tname = f"_hp_tmp_{hp_name}_f{fid}"
                    _create_temp_face_selection(ipk, [fid], tname)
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
            for idx, (hp_name, fid, _) in enumerate(tasks):
                val = float(means[idx])
                unit = None
                if idx < len(units_col) and units_col[idx]:
                    unit = str(units_col[idx])
                elif idx < len(qtys):
                    m = re.search(r"\[([^]]*)\]", str(qtys[idx]))
                    if m:
                        unit = m.group(1)
                out[hp_name][fid] = _temp_val_to_kelvin(val, unit)
            return out
        except Exception as exc:
            _log(f"  [info] 2D batch FieldSummary unavailable ({exc}); falling back to per-face evaluation.")
        finally:
            if temp_names:
                oeditor = getattr(ipk, "oeditor", None) or getattr(getattr(ipk, "modeler", None), "oeditor", None)
                if oeditor is not None:
                    for tname in temp_names:
                        try:
                            oeditor.Delete(["NAME:Selections", "Selections:=", tname])
                        except Exception:
                            pass

    # Fallback: per-face evaluate_faces_quantity
    for hp_name, fid, _ in tasks:
        out[hp_name][fid] = _mean_face_temp_k(ipk, [fid], setup_sweep, f"{hp_name}/f{fid}")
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
    v_idx = 2 * m
    n_nodes = 2 * m + 1  # [Wall_0..m-1, Wick_0..m-1, Vapor]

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

    # Optional axial wall & wick links
    if nr["include_axial"]:
        for idx in range(m - 1):
            _stamp_r(idx, idx + 1, nr["axial"]["wall"][idx])
            _stamp_r(m + idx, m + idx + 1, nr["axial"]["wick"][idx])

    T_nodes = _solve_linear_system(G, rhs)
    t_vapor = T_nodes[v_idx]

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


def compute_empirical_pipe_state(
    section_temps: dict[str, float | None],
    sec_areas: dict[str, dict[int, float]],
    r_built: float,
    t_fallback: float = 300.0,
    evap_frac: float | None = None,
) -> dict:
    """Recover ``T_core`` and ``Q_evap / Q_adiab / Q_cond`` on the empirical star network."""
    t_e_raw = section_temps.get("T_evap")
    t_a_raw = section_temps.get("T_adiab")
    t_c_raw = section_temps.get("T_cond")
    if t_e_raw is None or t_c_raw is None:
        return {
            "T_vapor": t_fallback,
            "Q_evap": 0.0,
            "Q_adiab": 0.0,
            "Q_cond": 0.0,
            "Q_pipe": 0.0,
            "measured": False,
        }

    t_e = to_kelvin(t_e_raw)
    t_c = to_kelvin(t_c_raw)
    er = compute_empirical_resistances(r_built, sec_areas, evap_frac=evap_frac)
    r_e = er["R_evap"]
    r_a = er["R_adiab"]
    r_c = er["R_cond"]
    r_tot = er["R_tot"]
    g_e = 1.0 / r_e
    g_c = 1.0 / r_c

    if r_a is not None and t_a_raw is not None:
        t_a = to_kelvin(t_a_raw)
        g_a = 1.0 / r_a
        t_core = (g_e * t_e + g_a * t_a + g_c * t_c) / (g_e + g_a + g_c)
        q_adiab = g_a * (t_a - t_core)
    else:
        t_core = (g_e * t_e + g_c * t_c) / (g_e + g_c)
        q_adiab = 0.0

    q_evap = g_e * (t_e - t_core)
    q_cond = g_c * (t_core - t_c)
    # Effective through-pipe power satisfying |T_e - T_c| == |Q_pipe| * R_tot identically
    q_pipe = (t_e - t_c) / r_tot
    return {
        "T_vapor": t_core,
        "Q_evap": q_evap,
        "Q_adiab": q_adiab,
        "Q_cond": q_cond,
        "Q_pipe": q_pipe,
        "measured": True,
    }


def compute_2d_pipe_state(
    face_temps: dict[int, float | None],
    face_areas: dict[int, float],
    res: HeatPipe2DResistance,
    t_ref: float,
) -> dict:
    """Solve the exact nodal Kirchhoff balance for a 2D per-face star network.

    For faces ``i`` with measured temperatures ``T_i`` and resistances ``R_i``:
        G_i = 1 / R_i,   T_vapor = sum(G_i * T_i) / sum(G_i),   Q_i = G_i * (T_i - T_vapor).

    Faces with ``Q_i > 0`` are dynamically classified as evaporating; faces with
    ``Q_i < 0`` as condensing. Satisfies exact conservation ``Q_evap == Q_cond``.
    """
    nr = compute_2d_network_resistances(res, face_areas, t_ref)
    valid_fids = [
        fid
        for fid in face_areas
        if face_temps.get(fid) is not None and nr["face_links"].get(fid, 0.0) > 0.0
    ]
    if len(valid_fids) < 2:
        return {
            "T_vapor": t_ref,
            "T_evap": None,
            "T_cond": None,
            "Q_evap": 0.0,
            "Q_adiab": 0.0,
            "Q_cond": 0.0,
            "Q_pipe": 0.0,
            "R_evap": None,
            "R_cond": None,
            "face_states": {},
            "measured": False,
        }

    t_by_fid = {fid: to_kelvin(face_temps[fid]) for fid in valid_fids}
    g_by_fid = {fid: 1.0 / nr["face_links"][fid] for fid in valid_fids}
    g_sum = sum(g_by_fid.values())
    t_vapor = sum(g_by_fid[fid] * t_by_fid[fid] for fid in valid_fids) / g_sum

    q_evap = 0.0
    q_cond = 0.0
    a_evap = 0.0
    a_cond = 0.0
    ta_evap = 0.0
    ta_cond = 0.0
    g_evap = 0.0
    g_cond = 0.0
    face_states: dict[int, dict] = {}

    for fid in valid_fids:
        ti = t_by_fid[fid]
        gi = g_by_fid[fid]
        ai = face_areas[fid]
        qi = gi * (ti - t_vapor)
        if qi >= 0.0:
            role = "evap"
            q_evap += qi
            a_evap += ai
            ta_evap += ai * ti
            g_evap += gi
        else:
            role = "cond"
            q_cond += -qi
            a_cond += ai
            ta_cond += ai * ti
            g_cond += gi
        face_states[fid] = {
            "T_K": ti,
            "Q_W": qi,
            "R_KW": nr["face_links"][fid],
            "area_m2": ai,
            "role": role,
        }

    t_evap = (ta_evap / a_evap) if a_evap > 0.0 else max(t_by_fid.values())
    t_cond = (ta_cond / a_cond) if a_cond > 0.0 else min(t_by_fid.values())
    r_evap = (1.0 / g_evap) if g_evap > 0.0 else None
    r_cond = (1.0 / g_cond) if g_cond > 0.0 else None

    return {
        "T_vapor": t_vapor,
        "T_evap": t_evap,
        "T_cond": t_cond,
        "Q_evap": q_evap,
        "Q_adiab": 0.0,
        "Q_cond": q_cond,
        "Q_pipe": q_evap,
        "R_evap": r_evap,
        "R_cond": r_cond,
        "face_states": face_states,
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


def get_calc_mode(cfg: dict) -> str:
    """Return validated global calculation mode: ``'analytical'``, ``'2d'``, or ``'empirical'``."""
    mode = str(cfg.get("mode") or "analytical").strip().lower()
    if mode in ("2d", "2d_faces", "face_2d", "patch_2d"):
        return "2d"
    if mode not in ("analytical", "empirical"):
        raise ValueError(f"Unknown mode {mode!r}; expected 'analytical', '2d', or 'empirical'.")
    return mode


def normalize_pipe_configs(cfg: dict) -> tuple[dict[str, dict], list[str]]:
    """Expand ``defaults``, ``presets``, ``ns_pattern``, ``mode``, and ``enabled`` flags.

    Returns ``(active_pipes, disabled_pipes)`` where each entry in
    ``active_pipes`` is a fully resolved pipe config dict ready for
    ``HeatPipeResistance`` / ``HeatPipe2DResistance`` / ``EmpiricalHeatPipeCurve``
    and geometry resolution.
    """
    mode = get_calc_mode(cfg)
    presets = cfg.get("presets") or {}
    defaults = cfg.get("defaults") or {}
    global_init_t = to_kelvin(cfg.get("initial_temperature", 300.0))
    global_pattern = cfg.get("ns_pattern", "NS_{SEC}_{PIPE}")
    global_2d_pattern = cfg.get("ns_2d_pattern", "NS_{PIPE}")
    raw_global_init_q = cfg.get("initial_power")
    global_init_q: float | None = None
    if raw_global_init_q is not None and str(raw_global_init_q).strip() != "":
        global_init_q = float(raw_global_init_q)
        if global_init_q <= 0.0:
            raise ValueError(f"initial_power must be positive, got {global_init_q}")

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

        merged["mode"] = mode
        merged["initial_temperature"] = to_kelvin(merged.get("initial_temperature", global_init_t))

        pattern = merged.get("ns_pattern", global_pattern)
        pattern_2d = merged.get("ns_2d_pattern", global_2d_pattern)
        ns = dict(merged.get("named_selections") or {})
        auto_adiab = False
        if mode == "2d":
            has_any_sec = any(ns.get(k) not in (None, "", []) for k in ("faces", "evap", "adiab", "cond"))
            if not has_any_sec and pattern_2d:
                ns["faces"] = pattern_2d.format(PIPE=hp_name, pipe=hp_name.lower())
        elif mode == "empirical":
            sections_to_expand = ("evap", "adiab", "cond")
            raw_pq = merged.get("initial_power", global_init_q)
            if raw_pq is not None and str(raw_pq).strip() != "":
                pq_val = float(raw_pq)
                if pq_val <= 0.0:
                    raise ValueError(f"{hp_name}: initial_power must be positive, got {pq_val}")
                merged["initial_power"] = pq_val
            else:
                merged["initial_power"] = None
            for sec in sections_to_expand:
                if sec not in ns and pattern:
                    ns[sec] = pattern.format(
                        PIPE=hp_name,
                        pipe=hp_name.lower(),
                        SEC=sec.upper(),
                        sec=sec.lower(),
                    )
                    if sec == "adiab":
                        auto_adiab = True
        else:
            sections_to_expand = ("evap", "adiab", "cond")
            for sec in sections_to_expand:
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


def _list_named_selections(ipk) -> list[str]:
    """Return sorted list of all Named Selection / FaceList names in the active design.

    Avoids blind AEDT gRPC probes so no spurious ``Script macro error`` lines appear in
    the AEDT Message Manager:
    - Uses ``get_named_selections()`` / ``GetAllNamedSelections()`` only on AEDT >= 2027.1
      (or when AEDT version is unknown, e.g. mocks);
    - Queries ``oEditor.GetChildTypes()`` first and calls ``oEditor.GetChildNames(ctype)``
      strictly on valid list/named-selection child types (e.g. ``'Lists'`` on AEDT 2026.1);
    - Falls back to ``modeler.user_lists`` and saved ``ModelSetup`` geometry operations.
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

        # Query ONLY valid child types actually advertised by oEditor.GetChildTypes()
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

    # Fallback: saved .aedt ModelSetup geometry operations (never touches ipk.boundaries)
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


def _ensure_named_selection(
    ipk,
    name: str,
    face_ids: list[int],
    existing_ns: set[str] | None = None,
) -> None:
    """Create (or replace if already present) a face Named Selection in AEDT.

    Uses ``existing_ns`` (populated via ``_list_named_selections``) instead of
    probing ``GetNamedSelectionIDByName`` on nonexistent names, which avoids
    spurious ``Script macro error`` entries in the AEDT Message Manager.
    """
    known = existing_ns if existing_ns is not None else set(_list_named_selections(ipk))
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
        _create_temp_face_selection(ipk, list(face_ids), name)
    except Exception:
        # Rare fallback if an unlisted selection with the same name already existed
        _delete_existing()
        _create_temp_face_selection(ipk, list(face_ids), name)
    known.add(name)


def _natural_sort_key(name: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", str(name))]


def split_bulk_named_selections(
    ipk,
    evap_ns: str,
    cond_ns: str,
    adiab_ns: str | None = None,
    ns_pattern: str = "NS_{SEC}_{PIPE}",
    create_ns_in_aedt: bool = True,
) -> dict:
    """Split bulk Named Selections (all evaporators / all condensers / optional all adiabatics)
    into per-pipe sections grouped by each face's owning 3D body via ``GetObjectNameByFaceID``.

    When ``create_ns_in_aedt=True`` (recommended), creates clean per-pipe Named Selections in
    AEDT using ``ns_pattern`` (e.g. ``NS_EVAP_<BodyName>``, ``NS_COND_<BodyName>``) so batch
    ``FieldSummary`` runs with zero modeler edits during solver iterations. When ``False``,
    returns raw per-pipe face ID lists directly.
    """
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
                _log(f"[warn] bulk split {obj_name}/adiab: faces overlapping evap/cond skipped: {dropped}")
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

    # Validate pattern usability
    use_pattern = ns_pattern if ("{SEC}" in ns_pattern or "{sec}" in ns_pattern) and (
        "{PIPE}" in ns_pattern or "{pipe}" in ns_pattern
    ) else "NS_{SEC}_{PIPE}"

    existing_ns = set(_list_named_selections(ipk))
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
        "face_counts": {
            p: {s: len(fids) for s, fids in smap.items()}
            for p, smap in complete_faces.items()
        },
        "incomplete_bodies": incomplete_bodies,
        "created_ns": created_ns,
        "named_selections": sorted(existing_ns) if create_ns_in_aedt else _list_named_selections(ipk),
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
    from ansys.aedt.core import Icepak

    ipk = Icepak(
        project=project,
        design=design,
        new_desktop=False,
        close_on_exit=False,
    )
    try:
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
    finally:
        ipk.release_desktop(close_projects=False, close_desktop=False)


def split_bulk_2d_named_selections(
    ipk,
    faces_ns: str,
    ns_pattern: str = "NS_{PIPE}",
    create_ns_in_aedt: bool = True,
) -> dict:
    """Split a single bulk Named Selection of active heat-exchange faces by 3D pipe body.

    Ideal for arrays of 2D box heat pipes (e.g. selecting top + bottom faces of all
    pipes into one ``NS_HP_ALL``). Bodies with fewer than 2 faces are reported in
    ``incomplete_bodies``.
    """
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
    existing_ns = set(_list_named_selections(ipk))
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
        "named_selections": sorted(existing_ns) if create_ns_in_aedt else _list_named_selections(ipk),
    }


def inspect_and_split_bulk_2d_ns(
    faces_ns: str,
    ns_pattern: str = "NS_{PIPE}",
    create_ns_in_aedt: bool = True,
    project: str | None = None,
    design: str | None = None,
) -> dict:
    """Attach to the active AEDT Icepak design, split a 2D bulk NS by body, and release handle."""
    from ansys.aedt.core import Icepak

    ipk = Icepak(
        project=project,
        design=design,
        new_desktop=False,
        close_on_exit=False,
    )
    try:
        res = split_bulk_2d_named_selections(
            ipk,
            faces_ns=faces_ns,
            ns_pattern=ns_pattern,
            create_ns_in_aedt=create_ns_in_aedt,
        )
        res["project"] = getattr(ipk, "project_name", None) or ""
        res["design"] = getattr(ipk, "design_name", None) or ""
        return res
    finally:
        ipk.release_desktop(close_projects=False, close_desktop=False)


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
        all_setups = [str(s) for s in (getattr(ipk, "setup_names", None) or []) if s]
        base_setups = [s for s in all_setups if not s.endswith(_ITER_SETUP_SUFFIX)]
        setups = base_setups if base_setups else all_setups

        return {
            "project": proj_name,
            "design": des_name,
            "setups": setups,
            "named_selections": _list_named_selections(ipk),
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
        if pipe_raw.lower() in ("all", "bulk"):
            continue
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


def _parse_resistance_var_value(raw: str | None) -> float | None:
    """Parse a resistance design-variable value string like ``'1.92e-1cel_per_w'`` into float K/W."""
    if not raw:
        return None
    try:
        mag, _ = _parse_str_unit(str(raw))
        return float(mag) if mag > 0.0 else None
    except Exception:
        return None


def run(
    cfg: dict,
    iterations: int | None = None,
    build_only: bool | None = None,
    solve_only: bool | None = None,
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
        if solve_only is None:
            solve_only = bool(cfg.get("solve_only", False))
        if build_only and solve_only:
            raise ValueError("Cannot enable both build_only and solve_only.")
        save_project_on_finish = bool(cfg.get("save_project", False))

        mode = get_calc_mode(cfg)
        bulk_cfg = cfg.get("bulk_named_selections")
        has_bulk_2d = mode == "2d" and isinstance(bulk_cfg, dict) and bool(bulk_cfg.get("faces"))
        has_bulk_1d = mode != "2d" and isinstance(bulk_cfg, dict) and bool(bulk_cfg.get("evap")) and bool(bulk_cfg.get("cond"))
        has_bulk = has_bulk_2d or has_bulk_1d
        active_pipes, disabled_pipes = ({}, []) if has_bulk else normalize_pipe_configs(cfg)

        _log("[attach] connecting to the active Icepak design ...")
        ipk = Icepak(
            project=project,
            design=design,
            new_desktop=False,
            close_on_exit=False,
        )
        try:
            _log(f"[attach] connected to project={ipk.project_name!r} design={ipk.design_name!r} mode={mode!r}")
            _warn_if_stale_asol_semaphore(ipk)

            if has_bulk:
                if has_bulk_2d:
                    split_res = split_bulk_2d_named_selections(
                        ipk,
                        faces_ns=str(bulk_cfg["faces"]),
                        ns_pattern=str(cfg.get("ns_2d_pattern", "NS_{PIPE}")),
                        create_ns_in_aedt=bool(bulk_cfg.get("create_ns_in_aedt", True)),
                    )
                else:
                    bulk_adiab = bulk_cfg.get("adiab")
                    split_res = split_bulk_named_selections(
                        ipk,
                        evap_ns=str(bulk_cfg["evap"]),
                        cond_ns=str(bulk_cfg["cond"]),
                        adiab_ns=bulk_adiab,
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
                    _log(
                        f"  [warn] bulk NS skipped incomplete bodies: "
                        f"{split_res['incomplete_bodies']}"
                    )
                _log(
                    f"  [bulk-ns] split into {len(split_res['pipes'])} pipe(s): "
                    f"{list(split_res['pipes'].keys())}"
                )
                active_pipes, disabled_pipes = normalize_pipe_configs(eff_cfg)

            # Normalize base setup name if user accidentally pointed at helper setup
            existing_setups = list(getattr(ipk, "setup_names", None) or [])
            if setup_name.endswith(_ITER_SETUP_SUFFIX):
                cand_base = setup_name[: -len(_ITER_SETUP_SUFFIX)]
                if cand_base in existing_setups:
                    setup_name = cand_base
            iter_setup_name = f"{setup_name}{_ITER_SETUP_SUFFIX}"
            if _delete_setup_if_exists(ipk, iter_setup_name):
                _log(f"  [setup] removed stale helper setup '{iter_setup_name}'")

            for hp_name in disabled_pipes:
                if solve_only:
                    _log(f"  [skip] {hp_name}: disabled in config (left untouched in Solve Only mode)")
                elif _delete_boundary_by_name(ipk, hp_name):
                    _log(f"  [skip] {hp_name}: disabled in config; removed existing network")
                else:
                    _log(f"  [skip] {hp_name}: disabled in config")

            if not active_pipes:
                if save_project_on_finish:
                    time.sleep(1.0)
                    ipk.save_project()
                _log("[done] no enabled pipes in config; nothing to build or solve.")
                return []

            res_models: dict[str, HeatPipeResistance] = {}
            res_2d_models: dict[str, HeatPipe2DResistance] = {}
            emp_models: dict[str, EmpiricalHeatPipeCurve] = {}
            if mode == "empirical":
                emp_models = {hp_name: EmpiricalHeatPipeCurve(pcfg) for hp_name, pcfg in active_pipes.items()}
            elif mode == "2d":
                res_2d_models = {hp_name: HeatPipe2DResistance(pcfg) for hp_name, pcfg in active_pipes.items()}
            else:
                res_models = {hp_name: HeatPipeResistance(pcfg) for hp_name, pcfg in active_pipes.items()}

            claimed_faces: dict[int, str] = {}
            pipe_faces: dict[str, dict[str, dict[int, float]]] = {}
            clean_ns_map: dict[str, dict[str, str | None]] = {}
            pipe_2d_faces: dict[str, dict[int, float]] = {}
            clean_2d_ns_map: dict[str, dict[int, str | None]] = {}
            if mode == "2d":
                ns_cache = set(_list_named_selections(ipk))
                for hp_name, pcfg in active_pipes.items():
                    f_areas, c_fns = resolve_2d_pipe_geometry(
                        ipk,
                        hp_name,
                        pcfg,
                        claimed_faces=claimed_faces,
                        create_face_ns=not solve_only,
                        existing_ns=ns_cache,
                    )
                    pipe_2d_faces[hp_name] = f_areas
                    clean_2d_ns_map[hp_name] = c_fns
            else:
                for hp_name, pcfg in active_pipes.items():
                    sec_areas, c_ns = resolve_pipe_geometry(
                        ipk,
                        hp_name,
                        pcfg,
                        res=res_models.get(hp_name),
                        claimed_faces=claimed_faces,
                    )
                    pipe_faces[hp_name] = sec_areas
                    clean_ns_map[hp_name] = c_ns

            built_temps: dict[str, float] = {
                hp_name: float(pcfg["initial_temperature"])
                for hp_name, pcfg in active_pipes.items()
            }
            built_r: dict[str, float] = {}
            built_evap_frac: dict[str, float | None] = {}
            is_parameterized: dict[str, bool] = {}

            if solve_only:
                missing_bnds = [hp_name for hp_name in active_pipes if not _boundary_exists(ipk, hp_name)]
                if missing_bnds:
                    raise RuntimeError(
                        f"Solve Only requires existing Network boundaries in Icepak, but missing: "
                        f"{missing_bnds}. Run 'Build Only' or 'Build & Solve' first."
                    )

                existing_vars = _get_design_variables(ipk)
                param_pipes: list[str] = []
                legacy_pipes: list[str] = []
                for hp_name in active_pipes:
                    if mode == "empirical":
                        curve = emp_models[hp_name]
                        r_probe = curve.r_total(curve.initial_power)
                        ef_probe = curve.evap_fraction(curve.initial_power)
                        net_probe = build_empirical_pipe_network(
                            ipk, hp_name, pipe_faces[hp_name], r_probe, evap_frac=ef_probe
                        )
                        expected_vars = [_make_link_var_name(ln) for ln in net_probe._hp_link_values]
                        pipe_is_param = bool(existing_vars and expected_vars and all(v in existing_vars for v in expected_vars))
                        is_parameterized[hp_name] = pipe_is_param

                        meta_r = _parse_resistance_var_value(existing_vars.get(_meta_r_var_name(hp_name)))
                        g_e = 0.0
                        g_c = 0.0
                        if pipe_is_param:
                            for ln in net_probe._hp_link_values:
                                rv = _parse_resistance_var_value(existing_vars.get(_make_link_var_name(ln)))
                                if rv is not None and rv > 0.0:
                                    if "CoreEvap" in ln:
                                        g_e += 1.0 / rv
                                    elif "CoreCond" in ln:
                                        g_c += 1.0 / rv
                        if meta_r is not None:
                            built_r[hp_name] = meta_r
                        elif g_e > 0.0 and g_c > 0.0:
                            built_r[hp_name] = (1.0 / g_e) + (1.0 / g_c)
                        else:
                            built_r[hp_name] = r_probe
                        if curve.has_evap_split:
                            if g_e > 0.0 and g_c > 0.0:
                                r_e_rec = 1.0 / g_e
                                r_c_rec = 1.0 / g_c
                                built_evap_frac[hp_name] = r_e_rec / (r_e_rec + r_c_rec)
                            else:
                                built_evap_frac[hp_name] = ef_probe
                        else:
                            built_evap_frac[hp_name] = None
                    elif mode == "2d":
                        t_probe = built_temps[hp_name]
                        net_probe = build_2d_pipe_network(
                            ipk, hp_name, pipe_2d_faces[hp_name], res_2d_models[hp_name], t_probe
                        )
                        expected_vars = [_make_link_var_name(ln) for ln in net_probe._hp_link_values]
                        pipe_is_param = bool(existing_vars and expected_vars and all(v in existing_vars for v in expected_vars))
                        is_parameterized[hp_name] = pipe_is_param

                        raw_meta_t = existing_vars.get(_meta_temp_var_name(hp_name))
                        if raw_meta_t:
                            try:
                                built_temps[hp_name] = to_kelvin(raw_meta_t)
                            except Exception:
                                pass
                    else:
                        t_probe = built_temps[hp_name]
                        net_probe = build_pipe_network(ipk, hp_name, pipe_faces[hp_name], res_models[hp_name], t_probe)
                        expected_vars = [_make_link_var_name(ln) for ln in net_probe._hp_link_values]
                        pipe_is_param = bool(existing_vars and expected_vars and all(v in existing_vars for v in expected_vars))
                        is_parameterized[hp_name] = pipe_is_param

                        raw_meta_t = existing_vars.get(_meta_temp_var_name(hp_name))
                        if raw_meta_t:
                            try:
                                built_temps[hp_name] = to_kelvin(raw_meta_t)
                            except Exception:
                                pass

                    if is_parameterized[hp_name]:
                        param_pipes.append(hp_name)
                    else:
                        legacy_pipes.append(hp_name)

                _log(
                    f"[solve-only] verified {len(active_pipes)} existing network(s) in Icepak "
                    f"(parameterized: {param_pipes}, legacy: {legacy_pipes}); skipping initial build."
                )
            else:
                _log(f"[build] configuring {len(active_pipes)} active network(s) ({mode} mode)")
                for hp_name in active_pipes:
                    if _delete_boundary_by_name(ipk, hp_name):
                        _log(f"  [build] removed stale network '{hp_name}' before rebuilding")
                    if mode == "empirical":
                        curve = emp_models[hp_name]
                        q_init = curve.initial_power
                        r_init = curve.r_total(q_init)
                        ef_init = curve.evap_fraction(q_init)
                        built_r[hp_name] = r_init
                        built_evap_frac[hp_name] = ef_init
                        net = build_empirical_pipe_network(
                            ipk, hp_name, pipe_faces[hp_name], r_init, evap_frac=ef_init
                        )
                        is_parameterized[hp_name] = _push_pipe_network(
                            ipk,
                            net,
                            meta_var=(_meta_r_var_name(hp_name), f"{r_init:.6e}cel_per_w"),
                            edit_existing=False,
                        )
                        er = compute_empirical_resistances(r_init, pipe_faces[hp_name], evap_frac=ef_init)
                        r_adiab_log = f", R_adiab={er['R_adiab']:.3e}" if er["R_adiab"] is not None else ""
                        split_log = f", split={er['evap_frac'] * 100:.0f}%/{(1.0 - er['evap_frac']) * 100:.0f}%"
                        _log(
                            f"  {hp_name} (empirical, {len(curve.points)} pts "
                            f"[{curve.q_min:.1f}..{curve.q_max:.1f} W], Q0={q_init:.1f} W): "
                            f"R_tot={er['R_tot']:.3e} K/W "
                            f"(R_evap={er['R_evap']:.3e}{r_adiab_log}, R_cond={er['R_cond']:.3e}{split_log})"
                        )
                    elif mode == "2d":
                        t_init = built_temps[hp_name]
                        net = build_2d_pipe_network(
                            ipk, hp_name, pipe_2d_faces[hp_name], res_2d_models[hp_name], t_init
                        )
                        is_parameterized[hp_name] = _push_pipe_network(
                            ipk,
                            net,
                            meta_var=(_meta_temp_var_name(hp_name), f"{t_init:.6f}kel"),
                            edit_existing=False,
                        )
                        r2d = res_2d_models[hp_name].summary(t_init)
                        r_vals = list(net._hp_link_values.values())
                        _log(
                            f"  {hp_name} ({r2d['shape']}, T0={t_init:.1f} K, {len(r_vals)} faces -> Vapor): "
                            f"r''_tot={r2d['r_spec_total'] * 1e4:.4f} cm^2*K/W "
                            f"(k_eff={r2d['k_eff']:.3f} W/mK), "
                            f"R_face=[{min(r_vals):.3e}..{max(r_vals):.3e}] K/W"
                        )
                    else:
                        t_init = built_temps[hp_name]
                        net = build_pipe_network(ipk, hp_name, pipe_faces[hp_name], res_models[hp_name], t_init)
                        is_parameterized[hp_name] = _push_pipe_network(
                            ipk,
                            net,
                            meta_var=(_meta_temp_var_name(hp_name), f"{t_init:.6f}kel"),
                            edit_existing=False,
                        )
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

            frozen_flow = bool(conv.get("frozen_flow", cfg.get("frozen_flow", True)))
            continue_from_previous = bool(
                conv.get("continue_from_previous", cfg.get("continue_from_previous", True))
            ) or frozen_flow

            log_rows: list[dict] = []
            prev_state: dict[str, dict] = {}
            baseline_flow_valid = False
            baseline_params: dict[str, str] = {}
            iter_setup_ready = False
            iter_setup_frozen = False

            for it in range(1, n_iter + 1):
                active_solve_setup = setup_name
                if it == 1 or not continue_from_previous or not baseline_flow_valid:
                    baseline_params = _snapshot_nominal_variation(ipk)
                    tag = "full Flow + Temperature baseline" if (it == 1 or not baseline_flow_valid) else "direct solve, mesh preserved"
                    _log(f"[iter {it}/{n_iter}] solving {setup_name} ({tag})")
                    ipk.analyze_setup(setup_name)
                    baseline_flow_valid = True
                    iter_setup_ready = False
                else:
                    if not iter_setup_ready:
                        ok_prep, eff_frozen = _prepare_continuation_setup(
                            ipk,
                            setup_name,
                            iter_setup_name,
                            baseline_params,
                            frozen_flow=frozen_flow,
                        )
                        if ok_prep:
                            iter_setup_ready = True
                            iter_setup_frozen = eff_frozen
                        else:
                            _log(
                                f"  [warn] continuation setup unavailable; falling back to direct solve on '{setup_name}' "
                                f"(mesh preserved via parameterized links)."
                            )
                            continue_from_previous = False

                    if iter_setup_ready:
                        ff_label = "Frozen Flow" if iter_setup_frozen else "warm-start Flow + Temp"
                        _log(f"[iter {it}/{n_iter}] solving {iter_setup_name} (continue from {setup_name} + {ff_label})")
                        try:
                            ok_solve = ipk.analyze_setup(iter_setup_name)
                            if ok_solve is False:
                                raise RuntimeError(f"analyze_setup('{iter_setup_name}') returned False")
                            active_solve_setup = iter_setup_name
                        except Exception as exc:
                            _log(
                                f"  [warn] continuation solve '{iter_setup_name}' failed ({exc}); "
                                f"falling back to direct solve on '{setup_name}' (mesh preserved)."
                            )
                            _delete_setup_if_exists(ipk, iter_setup_name)
                            iter_setup_ready = False
                            continue_from_previous = False
                            active_solve_setup = setup_name
                            ipk.analyze_setup(setup_name)
                    else:
                        _log(f"[iter {it}/{n_iter}] solving {setup_name} (direct solve, mesh preserved)")
                        ipk.analyze_setup(setup_name)

                if mode == "2d":
                    temps_2d = read_2d_face_temps(
                        ipk, pipe_2d_faces, active_solve_setup, clean_face_ns_map=clean_2d_ns_map
                    )
                    temps = {}
                else:
                    temps = read_section_temps(ipk, pipe_faces, active_solve_setup, clean_ns_map=clean_ns_map)
                    temps_2d = {}

                measured_count = 0
                all_measured_converged = True
                next_eval_temps: dict[str, float] = {}
                next_eval_r: dict[str, float] = {}
                next_eval_ef: dict[str, float | None] = {}

                for hp_name in active_pipes:
                    sec_t = temps.get(hp_name, {})
                    t_e = sec_t.get("T_evap")
                    t_a = sec_t.get("T_adiab")
                    t_c = sec_t.get("T_cond")
                    prev = prev_state.get(hp_name)

                    if mode == "empirical":
                        curve = emp_models[hp_name]
                        r_cur = built_r[hp_name]
                        ef_cur = built_evap_frac.get(hp_name)
                        state = compute_empirical_pipe_state(
                            sec_t,
                            pipe_faces[hp_name],
                            r_cur,
                            t_fallback=built_temps[hp_name],
                            evap_frac=ef_cur,
                        )
                        t_vapor = state["T_vapor"]
                        q_evap = state["Q_evap"]
                        q_adiab = state["Q_adiab"]
                        q_cond = state["Q_cond"]
                        q_pipe = state["Q_pipe"]
                        measured = state["measured"]

                        curve_err_K = 0.0
                        step_dR_K = 0.0
                        r_next = r_cur
                        ef_next = ef_cur
                        if not measured:
                            dT_val: float | None = None
                            dQ_val: float | None = None
                            pipe_converged = False
                        else:
                            measured_count += 1
                            dt_cfd = abs(t_e - t_c)
                            prev_q = prev["Q_pipe"] if (prev is not None and prev.get("measured")) else None
                            prev_dt = (
                                abs(prev["T_evap"] - prev["T_cond"])
                                if (prev is not None and prev.get("measured"))
                                else None
                            )
                            r_raw, q_star = curve.target_operating_point(
                                q_pipe, dt_cfd, prev_q=prev_q, prev_dt=prev_dt
                            )
                            r_next = (r_cur ** (1.0 - relaxation)) * (r_raw ** relaxation)
                            q_scale = max(abs(q_pipe), curve.q_min)
                            ef_err_K = 0.0
                            ef_step_K = 0.0
                            if curve.has_evap_split:
                                ef_raw = curve.evap_fraction(q_star)
                                if ef_cur is not None and ef_raw is not None:
                                    ef_next = (1.0 - relaxation) * ef_cur + relaxation * ef_raw
                                    ef_err_K = q_scale * r_cur * abs(ef_raw - ef_cur)
                                    ef_step_K = q_scale * r_cur * abs(ef_next - ef_cur)
                                else:
                                    ef_next = ef_raw
                            curve_err_K = max(q_scale * abs(r_raw - r_cur), ef_err_K)
                            step_dR_K = max(q_scale * abs(r_next - r_cur), ef_step_K)
                            if prev is not None and prev.get("measured"):
                                dT_val = abs(t_vapor - prev["T_vapor"])
                                dQ_val = max(abs(q_evap - prev["Q_evap"]), abs(q_cond - prev["Q_cond"]))
                                pipe_converged = (
                                    (dT_val < dT_tol) and (dQ_val < dQ_tol) and (curve_err_K < dT_tol)
                                )
                            else:
                                dT_val = curve_err_K
                                dQ_val = None
                                pipe_converged = False
                            all_measured_converged = all_measured_converged and pipe_converged
                            next_eval_r[hp_name] = r_next
                            next_eval_ef[hp_name] = ef_next

                        prev_state[hp_name] = {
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
                            "curve_err_K": curve_err_K,
                            "step_dR_K": step_dR_K,
                            "measured": measured,
                            "converged": pipe_converged,
                        }
                        er = compute_empirical_resistances(r_cur, pipe_faces[hp_name], evap_frac=ef_cur)
                        r_evap_log = er["R_evap"]
                        r_cond_log = er["R_cond"]
                        k_eff_log = None
                    elif mode == "2d":
                        res_2d = res_2d_models[hp_name]
                        t_ref = built_temps[hp_name]
                        state = compute_2d_pipe_state(
                            temps_2d.get(hp_name, {}), pipe_2d_faces[hp_name], res_2d, t_ref
                        )
                        t_e = state["T_evap"]
                        t_a = None
                        t_c = state["T_cond"]
                        t_vapor = state["T_vapor"]
                        q_evap = state["Q_evap"]
                        q_adiab = 0.0
                        q_cond = state["Q_cond"]
                        measured = state["measured"]

                        if not measured:
                            dT_val = None
                            dQ_val = None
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
                            "T_adiab": None,
                            "T_cond": t_c,
                            "T_vapor": t_vapor,
                            "Q_evap": q_evap,
                            "Q_adiab": 0.0,
                            "Q_cond": q_cond,
                            "R_evap": state["R_evap"],
                            "R_cond": state["R_cond"],
                            "face_states": state["face_states"],
                            "T_eval_next": t_next,
                            "measured": measured,
                            "converged": pipe_converged,
                        }
                        r2d = res_2d.summary(t_vapor)
                        r_evap_log = state["R_evap"]
                        r_cond_log = state["R_cond"]
                        k_eff_log = r2d["k_eff"]
                    else:
                        res = res_models[hp_name]
                        t_ref = built_temps[hp_name]
                        state = compute_pipe_state(sec_t, pipe_faces[hp_name], res, t_ref)

                        t_vapor = state["T_vapor"]
                        q_evap = state["Q_evap"]
                        q_adiab = state["Q_adiab"]
                        q_cond = state["Q_cond"]
                        measured = state["measured"]

                        if not measured:
                            dT_val = None
                            dQ_val = None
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
                        r_evap_log = r["R_evap"]
                        r_cond_log = r["R_cond"]
                        k_eff_log = r["k_eff"]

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
                            "R_evap_KW": r_evap_log,
                            "R_cond_KW": r_cond_log,
                            "k_eff": k_eff_log,
                            "dT_K": dT_val,
                            "dQ_W": dQ_val,
                        }
                    )

                    t_e_str = f"{t_e:.2f} K" if t_e is not None else "N/A"
                    t_a_str = f"{t_a:.2f} K" if t_a is not None else "N/A"
                    t_c_str = f"{t_c:.2f} K" if t_c is not None else "N/A"
                    dt_str = f"{dT_val:.3f}" if dT_val is not None else "-"
                    dq_str = f"{dQ_val:.3f}" if dQ_val is not None else "-"
                    if mode == "empirical":
                        _log(
                            f"  {hp_name}: T_evap={t_e_str}, T_adiab={t_a_str}, T_cond={t_c_str}, "
                            f"T_core={t_vapor:.2f} K, Q_evap={q_evap:.2f} W, Q_adiab={q_adiab:+.2f} W, "
                            f"Q_cond={q_cond:.2f} W, R_tot={built_r[hp_name]:.4e} K/W "
                            f"(dT={dt_str}, dQ={dq_str})"
                        )
                    elif mode == "2d":
                        fstates = prev_state[hp_name].get("face_states") or {}
                        f_brief = ", ".join(
                            f"f{fid}({fs['Q_W']:+.2f}W,{fs['T_K']:.1f}K)"
                            for fid, fs in fstates.items()
                        )
                        _log(
                            f"  {hp_name} (2D): T_evap={t_e_str}, T_cond={t_c_str}, T_vapor={t_vapor:.2f} K, "
                            f"Q={q_evap:.2f} W (dT={dt_str}, dQ={dq_str})"
                            + (f" [{f_brief}]" if f_brief else "")
                        )
                    else:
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

                if mode == "empirical":
                    to_rebuild_emp = [
                        (hp_name, r_next)
                        for hp_name, r_next in next_eval_r.items()
                        if prev_state[hp_name]["step_dR_K"] >= rebuild_dT_min
                    ]
                    unchanged = [
                        hp_name
                        for hp_name in next_eval_r
                        if prev_state[hp_name]["step_dR_K"] < rebuild_dT_min
                    ]
                    if not to_rebuild_emp:
                        for hp_name in active_pipes:
                            st = prev_state.get(hp_name)
                            if st and st.get("measured") and st.get("curve_err_K", 1e9) < dT_tol:
                                st["converged"] = True
                                for row in reversed(log_rows):
                                    if row["iter"] == it and row["pipe"] == hp_name:
                                        row["converged"] = True
                                        break
                        _log("[iter] resistance updates below rebuild_dT_min for all pipes; keeping solved networks.")
                        break

                    time.sleep(0.3)
                    updated_vars: list[str] = []
                    rebuilt_bnds: list[str] = []
                    any_boundary_edited = False
                    for hp_name, r_next in to_rebuild_emp:
                        ef_next = next_eval_ef.get(hp_name)
                        net = build_empirical_pipe_network(
                            ipk, hp_name, pipe_faces[hp_name], r_next, evap_frac=ef_next
                        )
                        now_param, bnd_edited = _update_pipe_network(
                            ipk,
                            hp_name,
                            net,
                            meta_var=(_meta_r_var_name(hp_name), f"{r_next:.6e}cel_per_w"),
                            is_parameterized=bool(is_parameterized.get(hp_name, False)),
                        )
                        is_parameterized[hp_name] = now_param
                        built_r[hp_name] = r_next
                        built_evap_frac[hp_name] = ef_next
                        if bnd_edited:
                            any_boundary_edited = True
                            rebuilt_bnds.append(hp_name)
                        else:
                            updated_vars.append(hp_name)

                    if any_boundary_edited:
                        baseline_flow_valid = False
                        iter_setup_ready = False
                        _delete_setup_if_exists(ipk, iter_setup_name)

                    skip_note = f" (skipped unchanged: {unchanged})" if unchanged else ""
                    if updated_vars and not rebuilt_bnds:
                        _log(f"  [update] updated link variables in-place (mesh & baseline preserved): {updated_vars}{skip_note}")
                    elif rebuilt_bnds and not updated_vars:
                        _log(f"  [rebuild] updated network boundaries (mesh preserved): {rebuilt_bnds}{skip_note}")
                    else:
                        _log(f"  [update] variables: {updated_vars}, boundaries: {rebuilt_bnds}{skip_note}")
                else:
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

                    if not to_rebuild:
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
                        updated_vars = []
                        rebuilt_bnds = []
                        any_boundary_edited = False
                        for hp_name, t_next in to_rebuild:
                            if mode == "2d":
                                net = build_2d_pipe_network(
                                    ipk, hp_name, pipe_2d_faces[hp_name], res_2d_models[hp_name], t_next
                                )
                            else:
                                net = build_pipe_network(ipk, hp_name, pipe_faces[hp_name], res_models[hp_name], t_next)
                            now_param, bnd_edited = _update_pipe_network(
                                ipk,
                                hp_name,
                                net,
                                meta_var=(_meta_temp_var_name(hp_name), f"{t_next:.6f}kel"),
                                is_parameterized=bool(is_parameterized.get(hp_name, False)),
                            )
                            is_parameterized[hp_name] = now_param
                            built_temps[hp_name] = t_next
                            if bnd_edited:
                                any_boundary_edited = True
                                rebuilt_bnds.append(hp_name)
                            else:
                                updated_vars.append(hp_name)

                        if any_boundary_edited:
                            baseline_flow_valid = False
                            iter_setup_ready = False
                            _delete_setup_if_exists(ipk, iter_setup_name)

                        skip_note = f" (skipped unchanged: {unchanged})" if unchanged else ""
                        if updated_vars and not rebuilt_bnds:
                            _log(f"  [update] updated link variables in-place (mesh & baseline preserved): {updated_vars}{skip_note}")
                        elif rebuilt_bnds and not updated_vars:
                            _log(f"  [rebuild] updated network boundaries (mesh preserved): {rebuilt_bnds}{skip_note}")
                        else:
                            _log(f"  [update] variables: {updated_vars}, boundaries: {rebuilt_bnds}{skip_note}")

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
                if mode == "empirical":
                    curve = emp_models[hp_name]
                    over_qmax = bool(measured and abs(qe) > curve.q_max * 1.001)
                    if over_qmax:
                        _log(
                            f"[warn] {hp_name}: |Q_evap|={abs(qe):.2f} W exceeds max experimental "
                            f"curve power Q_max={curve.q_max:.2f} W (possible dryout)!"
                        )
                    er = compute_empirical_resistances(
                        built_r[hp_name], pipe_faces[hp_name], evap_frac=built_evap_frac.get(hp_name)
                    )
                    shape_val = "empirical"
                    r_evap_val = er["R_evap"]
                    r_cond_val = er["R_cond"]
                    r_wax_val = None
                    r_kax_val = None
                    k_eff_val = None
                    q_max_val: float | None = curve.q_max
                elif mode == "2d":
                    over_qmax = False
                    q_max_val = None
                    r2d = res_2d_models[hp_name].summary(t_v)
                    shape_val = r2d["shape"]
                    r_evap_val = st.get("R_evap")
                    r_cond_val = st.get("R_cond")
                    r_wax_val = None
                    r_kax_val = None
                    k_eff_val = r2d["k_eff"]
                else:
                    over_qmax = False
                    q_max_val = None
                    r = res_models[hp_name].summary(t_v)
                    shape_val = r["shape"]
                    r_evap_val = r["R_evap"]
                    r_cond_val = r["R_cond"]
                    r_wax_val = r["R_wall_ax"]
                    r_kax_val = r["R_wick_ax"]
                    k_eff_val = r["k_eff"]

                summary_rows.append(
                    {
                        "pipe": hp_name,
                        "shape": shape_val,
                        "measured": measured,
                        "converged": converged,
                        "reverse_flow": reverse_flow,
                        "over_qmax": over_qmax,
                        "T_evap_C": (t_e - 273.15) if t_e is not None else None,
                        "T_adiab_C": (t_a - 273.15) if t_a is not None else None,
                        "T_cond_C": (t_c - 273.15) if t_c is not None else None,
                        "T_vapor_C": t_v - 273.15,
                        "T_vapor_K": t_v,
                        "Q_evap_W": qe,
                        "Q_adiab_W": qa,
                        "Q_cond_W": qc,
                        "R_eff_KW": r_eff,
                        "R_evap_KW": r_evap_val,
                        "R_cond_KW": r_cond_val,
                        "R_wall_ax_KW": r_wax_val,
                        "R_wick_ax_KW": r_kax_val,
                        "k_eff": k_eff_val,
                        "Q_max_W": q_max_val,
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
