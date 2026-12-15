# -*- coding: utf-8 -*-
"""Pure heat-pipe thermal resistance models, empirical curves, and Kirchhoff solvers.

Layer 0 domain module: depends only on the Python standard library so all
thermal calculations can be imported, previewed in the GUI, and unit-tested
without a live Ansys AEDT installation.

Implements:
- Analytical 1D cross-section resistances (Zuo & Faghri 1998, Guo et al. 2022)
  for rounded-rectangle / flat boxes and circular pipes;
- 2D per-face radial resistances to a single massless Vapor node;
- Empirical dT(Q) characteristic curves (2- or 3-column with optional adiabatic split);
- Exact steady-state nodal Kirchhoff balances for all three modeling regimes.
"""

from __future__ import annotations

import math
import re


# ---------------------------------------------------------------------------
# Unit parsing & SI conversion
# ---------------------------------------------------------------------------

LEN_SI: dict[str, float] = {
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


def parse_str_unit(value: str) -> tuple[float, str]:
    """Split a string like ``'12.5mm'`` into ``(magnitude, unit)``."""
    m = re.match(r"^\s*([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*([a-zA-Z_%]*)", str(value))
    if not m:
        raise ValueError(f"Cannot parse dimension value: {value!r}")
    return float(m.group(1)), (m.group(2) or "")


def to_meter(value) -> float:
    """Return length in metres from a float or a ``'12.5mm'``-style string."""
    if isinstance(value, (int, float)):
        return float(value)
    mag, unit = parse_str_unit(value)
    if unit not in LEN_SI:
        raise ValueError(f"Unknown length unit: {unit!r}")
    return mag * LEN_SI[unit]


def to_kelvin(value) -> float:
    """Return temperature in K.

    Plain numbers are treated as Kelvin. Strings may carry a unit suffix:
    ``kel``/``k`` -> Kelvin, ``cel``/``c`` -> Celsius (converted).
    """
    if isinstance(value, (int, float)):
        return float(value)
    mag, unit = parse_str_unit(str(value))
    if unit.lower() in ("cel", "c"):
        return mag + 273.15
    return mag


def parse_resistance_value(raw: str | None) -> float | None:
    """Parse a resistance design-variable string like ``'1.92e-1cel_per_w'`` into float K/W."""
    if not raw:
        return None
    try:
        mag, _ = parse_str_unit(str(raw))
        return float(mag) if mag > 0.0 else None
    except Exception:
        return None


def _float(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    return float(str(value).replace(",", "."))


# ---------------------------------------------------------------------------
# Fundamental correlations (Zuo & Faghri 1998 + Guo et al. 2022)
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
    """Piecewise-linear interpolation over a list of ``(x, y)`` points."""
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


# ---------------------------------------------------------------------------
# Analytical 1D cross-section resistance model
# ---------------------------------------------------------------------------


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
        self._L_evap = to_meter(dims["L_evap"])
        self._L_adiab = to_meter(dims.get("L_adiab", 0))
        self._L_cond = to_meter(dims["L_cond"])
        if self._L_evap <= 0 or self._L_cond <= 0 or self._L_adiab < 0:
            raise ValueError("L_evap and L_cond must be positive, and L_adiab must be >= 0")

        if "width" in dims and "height" in dims:
            self._shape = "rounded_rect"
            self._width = to_meter(dims["width"])
            self._height = to_meter(dims["height"])
            if self._width <= 0 or self._height <= 0:
                raise ValueError("width and height must be positive")
            max_rc = 0.5 * min(self._width, self._height)
            if dims.get("r_corner") is not None:
                rc = to_meter(dims["r_corner"])
                if rc < -1e-12 or rc > max_rc + 1e-12:
                    raise ValueError(
                        f"r_corner ({rc} m) must lie in [0, min(width, height)/2 = {max_rc} m]"
                    )
                self._r_corner = min(max(rc, 0.0), max_rc)
            else:
                self._r_corner = max_rc
            self._t_wall = to_meter(dims["t_wall"])
            self._t_wick = to_meter(dims["t_wick"])
            if self._t_wall <= 0 or self._t_wick <= 0:
                raise ValueError("t_wall and t_wick must be positive")
            if 2.0 * (self._t_wall + self._t_wick) >= min(self._width, self._height):
                raise ValueError("2 * (t_wall + t_wick) must be smaller than min(width, height)")
            self._cfd_sharp_box = bool(dims.get("cfd_sharp_box", True))
        elif "r_wall_out" in dims:
            self._shape = "circle"
            r_wall_out = to_meter(dims["r_wall_out"])
            r_wall_in = to_meter(dims["r_wall_in"])
            r_vapor = to_meter(dims["r_vapor"])
            if not (r_wall_out > r_wall_in > r_vapor > 0.0):
                raise ValueError("Circular dims must satisfy r_wall_out > r_wall_in > r_vapor > 0")
            self._width = 2.0 * r_wall_out
            self._height = 2.0 * r_wall_out
            self._r_corner = r_wall_out
            self._t_wall = r_wall_out - r_wall_in
            self._t_wick = r_wall_in - r_vapor
            self._cfd_sharp_box = bool(dims.get("cfd_sharp_box", False))
        else:
            raise ValueError(
                "dims must specify either ('width', 'height', 't_wall', 't_wick') "
                "or ('r_wall_out', 'r_wall_in', 'r_vapor')"
            )

        mat = cfg["materials"]
        self._porosity = float(mat.get("porosity", 0.7))
        self._k_solid = _float(mat.get("k_wick_solid", 16))
        self._k_liquid_points = mat.get("fluid_k_points", None)
        self._fluid_k_constant = _float(mat.get("fluid_k_constant", 60))
        self._k_wall_constant = _float(mat.get("wall_k", 385))
        self._wall_k_points = mat.get("wall_k_points", None)

        if "include_axial" in cfg:
            self._include_axial = bool(cfg["include_axial"])
        elif "include_axial_conduction" in cfg:
            self._include_axial = bool(cfg["include_axial_conduction"])
        else:
            self._include_axial = bool(cfg.get("include_axial_adiabatic", True))

    def _k_wall(self, t: float) -> float:
        if self._wall_k_points:
            return interpolate(self._wall_k_points, t)
        return self._k_wall_constant

    def _k_liquid(self, t: float) -> float:
        if self._k_liquid_points:
            return interpolate(self._k_liquid_points, t)
        return self._fluid_k_constant

    def _k_eff(self, t: float) -> float:
        return k_eff_porous(self._k_liquid(t), self._k_solid, self._porosity)

    def section_length(self, section: str) -> float:
        """Return axial length [m] for ``'evap'``, ``'adiab'``, or ``'cond'``."""
        return {"evap": self._L_evap, "adiab": self._L_adiab, "cond": self._L_cond}[section.lower()]

    def expected_lateral_area(self, section: str) -> float:
        """Return expected full CFD lateral surface area [m^2] for ``section``."""
        return self.p_cad_outer() * self.section_length(section)

    def includes_axial(self) -> bool:
        """Return True if axial wall/wick conduction links are enabled."""
        return self._include_axial

    def _perimeter_at_depth(self, xi: float) -> float:
        """Perimeter of the inward-offset contour at normal depth ``xi`` [m]."""
        if xi <= self._r_corner:
            return (
                2.0 * (self._width - 2.0 * self._r_corner)
                + 2.0 * (self._height - 2.0 * self._r_corner)
                + 2.0 * math.pi * (self._r_corner - xi)
            )
        return 2.0 * (self._width - 2.0 * xi) + 2.0 * (self._height - 2.0 * xi)

    def _enclosed_area_at_depth(self, xi: float) -> float:
        """Area enclosed by the inward-offset contour at normal depth ``xi`` [m^2]."""
        w_xi = self._width - 2.0 * xi
        h_xi = self._height - 2.0 * xi
        if xi <= self._r_corner:
            return w_xi * h_xi - (4.0 - math.pi) * ((self._r_corner - xi) ** 2)
        return w_xi * h_xi

    def p_real_outer(self) -> float:
        """Real outer perimeter of the heat pipe cross-section [m]."""
        return self._perimeter_at_depth(0.0)

    def p_cad_outer(self) -> float:
        """Expected outer perimeter of the CAD geometry in CFD [m]."""
        if self._cfd_sharp_box:
            return 2.0 * (self._width + self._height)
        return self.p_real_outer()

    def area_wall(self) -> float:
        """Exact wall cross-sectional area [m^2]."""
        return self._enclosed_area_at_depth(0.0) - self._enclosed_area_at_depth(self._t_wall)

    def area_wick(self) -> float:
        """Exact wick cross-sectional area [m^2]."""
        return self._enclosed_area_at_depth(self._t_wall) - self._enclosed_area_at_depth(
            self._t_wall + self._t_wick
        )

    def _log_mean_radial_resistance(self, xa: float, xb: float, length: float, k: float) -> float:
        """Radial resistance via exact logarithmic-mean perimeter integral on ``[xa, xb]``."""
        p1 = self._perimeter_at_depth(xa)
        p2 = self._perimeter_at_depth(xb)
        if abs(p1 - p2) < 1e-15:
            p_lm = 0.5 * (p1 + p2)
        else:
            p_lm = (p1 - p2) / math.log(p1 / p2)
        return (xb - xa) / (k * length * p_lm)

    def _radial_layer_resistance(self, xi1: float, xi2: float, length: float, k: float) -> float:
        """Radial conduction resistance [K/W] of a uniform-thickness layer ``[xi1, xi2]``."""
        if xi2 <= xi1:
            raise ValueError("xi2 must be greater than xi1")
        if length <= 0:
            raise ValueError("length must be positive")
        if k <= 0:
            raise ValueError("k must be positive")

        if xi2 < self._r_corner - 1e-12:
            s_flat = 2.0 * (self._width - 2.0 * self._r_corner) + 2.0 * (
                self._height - 2.0 * self._r_corner
            )
            r1 = self._r_corner - xi1
            r2 = self._r_corner - xi2
            g = k * length * (s_flat / (xi2 - xi1) + 2.0 * math.pi / math.log(r1 / r2))
            return 1.0 / g

        if xi1 < self._r_corner - 1e-12 < xi2:
            return self._log_mean_radial_resistance(xi1, self._r_corner, length, k) + (
                self._log_mean_radial_resistance(self._r_corner, xi2, length, k)
            )
        return self._log_mean_radial_resistance(xi1, xi2, length, k)

    def r_wall_section(self, section: str, t: float) -> float:
        """Full-perimeter radial wall resistance of one section, K/W."""
        return self._radial_layer_resistance(
            0.0, self._t_wall, self.section_length(section), self._k_wall(t)
        )

    def r_wick_section(self, section: str, t: float) -> float:
        """Full-perimeter radial wick resistance of one section, K/W."""
        return self._radial_layer_resistance(
            self._t_wall, self._t_wall + self._t_wick, self.section_length(section), self._k_eff(t)
        )

    def r_wall_axial(self, t: float) -> tuple[float, float]:
        """Axial wall resistances ``(R_evap_adiab, R_adiab_cond)`` in K/W."""
        a_wall = self.area_wall()
        k_w = self._k_wall(t)
        r1 = axial_resistance((self._L_evap + self._L_adiab) / 2.0, a_wall, k_w)
        r2 = axial_resistance((self._L_adiab + self._L_cond) / 2.0, a_wall, k_w)
        return r1, r2

    def r_wick_axial(self, t: float) -> tuple[float, float]:
        """Axial wick resistances ``(R_evap_adiab, R_adiab_cond)`` in K/W."""
        a_wick = self.area_wick()
        k = self._k_eff(t)
        r1 = axial_resistance((self._L_evap + self._L_adiab) / 2.0, a_wick, k)
        r2 = axial_resistance((self._L_adiab + self._L_cond) / 2.0, a_wick, k)
        return r1, r2

    def circumferential_coverage(
        self, section: str, cad_area_m2: float | None, t: float
    ) -> tuple[float, float]:
        """Return ``(phi_cov, psi_spread)`` for partial-perimeter face selection."""
        a_cad_full = self.expected_lateral_area(section)
        if cad_area_m2 is None or cad_area_m2 <= 0.0 or a_cad_full <= 0.0:
            return 1.0, 1.0
        phi_cov = min(1.0, cad_area_m2 / a_cad_full)
        if phi_cov >= 0.98:
            return 1.0, 1.0
        l_fin = 0.5 * (1.0 - phi_cov) * self.p_real_outer()
        m = math.sqrt((self._k_eff(t) / self._t_wick) / (self._k_wall(t) * self._t_wall))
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
        if self._L_adiab <= 0.0:
            return None
        return self.r_wall_section("adiab", t) + self.r_wick_section("adiab", t)

    def summary(self, t: float) -> dict:
        r_wall_ax = sum(self.r_wall_axial(t)) if self._include_axial else None
        r_wick_ax = sum(self.r_wick_axial(t)) if self._include_axial else None
        return {
            "T_eval": t,
            "shape": self._shape,
            "L_evap": self._L_evap,
            "L_adiab": self._L_adiab,
            "L_cond": self._L_cond,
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
# 2D face-based (patch) thermal resistance model
# ---------------------------------------------------------------------------


class HeatPipe2DResistance:
    """Computes per-face radial resistances to a single massless ``Vapor`` node.

    Each active CAD face ``i`` of area ``A_i`` connects directly to ``Vapor``
    with resistance ``R_i(T) = (r''_wall(T) + r''_wick(T)) / A_i``.
    """

    def __init__(self, cfg: dict):
        dims = cfg.get("dims") or {}
        if "t_wall" in dims and "t_wick" in dims:
            self._shape = "2d_flat"
            self._t_wall = to_meter(dims["t_wall"])
            self._t_wick = to_meter(dims["t_wick"])
            if self._t_wall <= 0.0 or self._t_wick <= 0.0:
                raise ValueError("t_wall and t_wick must be positive")
            self._t_wall_eff = self._t_wall
            self._t_wick_eff = self._t_wick
        elif "r_wall_out" in dims:
            self._shape = "2d_circle"
            r_wall_out = to_meter(dims["r_wall_out"])
            r_wall_in = to_meter(dims["r_wall_in"])
            r_vapor = to_meter(dims["r_vapor"])
            if not (r_wall_out > r_wall_in > r_vapor > 0.0):
                raise ValueError("Circular dims must satisfy r_wall_out > r_wall_in > r_vapor > 0")
            self._t_wall = r_wall_out - r_wall_in
            self._t_wick = r_wall_in - r_vapor
            self._t_wall_eff = r_wall_out * math.log(r_wall_out / r_wall_in)
            self._t_wick_eff = r_wall_out * math.log(r_wall_in / r_vapor)
        else:
            raise ValueError(
                "2D dims must specify either ('t_wall', 't_wick') "
                "or ('r_wall_out', 'r_wall_in', 'r_vapor')"
            )

        mat = cfg.get("materials") or {}
        self._porosity = float(mat.get("porosity", 0.7))
        self._k_solid = _float(mat.get("k_wick_solid", 16))
        self._k_liquid_points = mat.get("fluid_k_points", None)
        self._fluid_k_constant = _float(mat.get("fluid_k_constant", 60))
        self._k_wall_constant = _float(mat.get("wall_k", 385))
        self._wall_k_points = mat.get("wall_k_points", None)

    def _k_wall(self, t: float) -> float:
        if self._wall_k_points:
            return interpolate(self._wall_k_points, t)
        return self._k_wall_constant

    def _k_liquid(self, t: float) -> float:
        if self._k_liquid_points:
            return interpolate(self._k_liquid_points, t)
        return self._fluid_k_constant

    def _k_eff(self, t: float) -> float:
        return k_eff_porous(self._k_liquid(t), self._k_solid, self._porosity)

    def r_spec_wall(self, t: float) -> float:
        """Area-specific radial wall resistance [m^2*K/W]."""
        return self._t_wall_eff / self._k_wall(t)

    def r_spec_wick(self, t: float) -> float:
        """Area-specific radial wick resistance [m^2*K/W]."""
        return self._t_wick_eff / self._k_eff(t)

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
            "shape": self._shape,
            "k_wall": self._k_wall(t),
            "k_liquid": self._k_liquid(t),
            "k_eff": self._k_eff(t),
            "t_wall": self._t_wall,
            "t_wick": self._t_wick,
            "t_wall_eff": self._t_wall_eff,
            "t_wick_eff": self._t_wick_eff,
            "r_spec_wall": r_sw,
            "r_spec_wick": r_sk,
            "r_spec_total": r_sw + r_sk,
        }


# ---------------------------------------------------------------------------
# Empirical dT(Q) characteristic curve model
# ---------------------------------------------------------------------------


def parse_dt_vs_q_text(text: str) -> list[list[float]]:
    """Parse a 2- or 3-column ``(Q [W], dT [K or C][, dT_evap [K or C]])`` table."""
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
                raise ValueError(
                    f"Cannot parse 3rd column dT_evap in row: {raw_line!r}"
                ) from None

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

    Anchored at ``(0, 0)`` so ``R_tot(Q) = dT_1 / Q_1`` for ``0 <= |Q| <= Q_1``,
    piecewise-linear across ``[Q_1, Q_max]``, and linearly extrapolated with a
    non-decreasing resistance slope above ``Q_max`` (dryout region).
    """

    def __init__(self, cfg: dict):
        raw_pts = cfg.get("dT_vs_Q")
        if not raw_pts or not isinstance(raw_pts, (list, tuple)):
            raise ValueError("Empirical mode requires a non-empty 'dT_vs_Q' list of [Q_W, dT_K] points.")

        rows: list[tuple[float, float, float | None]] = []
        for idx, entry in enumerate(raw_pts):
            if not isinstance(entry, (list, tuple)) or len(entry) < 2:
                raise ValueError(
                    f"dT_vs_Q entry #{idx + 1} must be [Q_W, dT_K] or [Q_W, dT_K, dT_evap_K], got {entry!r}"
                )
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
        self._points: list[tuple[float, float]] = pts
        self._q_min = pts[0][0]
        self._q_max = pts[-1][0]
        self._dt_min = pts[0][1]
        self._dt_max = pts[-1][1]
        self._strictly_increasing_dt = all(b[1] > a[1] for a, b in zip(pts, pts[1:]))

        secant_last = self._dt_max / self._q_max
        if len(pts) >= 2:
            q_prev, dt_prev = pts[-2]
            self._slope_last = max((self._dt_max - dt_prev) / (self._q_max - q_prev), secant_last)
        else:
            self._slope_last = secant_last

        known_fracs = [(q, dte / dt) for q, dt, dte in rows if dte is not None]
        if known_fracs:
            evap_pts: list[tuple[float, float]] = []
            for q, dt, dte in rows:
                if dte is not None:
                    evap_pts.append((q, dte))
                else:
                    frac = interpolate(known_fracs, q)
                    evap_pts.append((q, min(max(frac, 1e-3), 1.0 - 1e-3) * dt))
            self._evap_dt_points: list[tuple[float, float]] | None = evap_pts
            self._has_evap_split = True
            self._dte_min: float | None = evap_pts[0][1]
            self._dte_max: float | None = evap_pts[-1][1]
            if len(evap_pts) >= 2:
                q_prev_e, dte_prev = evap_pts[-2]
                raw_slope_e = (self._dte_max - dte_prev) / (self._q_max - q_prev_e)
                self._slope_evap_last: float | None = min(max(raw_slope_e, 0.0), self._slope_last)
            else:
                self._slope_evap_last = self._dte_max / self._q_max
        else:
            self._evap_dt_points = None
            self._has_evap_split = False
            self._dte_min = None
            self._dte_max = None
            self._slope_evap_last = None

        default_q0 = 0.5 * (self._q_min + self._q_max)
        init_q = cfg.get("initial_power")
        if init_q is not None and str(init_q).strip() != "":
            q0 = float(init_q)
            if q0 <= 0.0:
                raise ValueError(f"initial_power must be positive, got {q0}")
            self._initial_power = q0
        else:
            self._initial_power = default_q0

    def initial_power_w(self) -> float:
        return self._initial_power

    def q_bounds(self) -> tuple[float, float]:
        return self._q_min, self._q_max

    def has_evap_split_curve(self) -> bool:
        return self._has_evap_split

    def is_strictly_increasing(self) -> bool:
        return self._strictly_increasing_dt

    def point_count(self) -> int:
        return len(self._points)

    def delta_t(self, q: float) -> float:
        """Return curve surface temperature drop ``dT(|Q|)`` [K] for power ``q`` [W]."""
        q_abs = abs(float(q))
        if q_abs <= self._q_min:
            return (self._dt_min / self._q_min) * q_abs
        if q_abs >= self._q_max:
            return self._dt_max + self._slope_last * (q_abs - self._q_max)
        for (q0, dt0), (q1, dt1) in zip(self._points, self._points[1:]):
            if q0 <= q_abs <= q1:
                return dt0 + (dt1 - dt0) * (q_abs - q0) / (q1 - q0)
        return self._dt_max

    def delta_t_evap(self, q: float) -> float | None:
        """Return evaporator-to-adiabatic drop ``dT_evap(|Q|)`` [K], or ``None``."""
        if not self._has_evap_split or self._evap_dt_points is None:
            return None
        q_abs = abs(float(q))
        if q_abs <= self._q_min:
            return (self._dte_min / self._q_min) * q_abs
        if q_abs >= self._q_max:
            return self._dte_max + self._slope_evap_last * (q_abs - self._q_max)
        for (q0, dte0), (q1, dte1) in zip(self._evap_dt_points, self._evap_dt_points[1:]):
            if q0 <= q_abs <= q1:
                return dte0 + (dte1 - dte0) * (q_abs - q0) / (q1 - q0)
        return self._dte_max

    def evap_fraction(self, q: float) -> float | None:
        """Return ``R_evap / R_tot = dT_evap(|Q|) / dT(|Q|)`` in ``(0, 1)``, or ``None``."""
        if not self._has_evap_split:
            return None
        q_abs = abs(float(q))
        if q_abs <= self._q_min:
            frac = self._dte_min / self._dt_min
        else:
            dt_tot = self.delta_t(q_abs)
            dte = self.delta_t_evap(q_abs)
            frac = (dte / dt_tot) if (dte is not None and dt_tot > 1e-12) else (self._dte_min / self._dt_min)
        return min(max(frac, 1e-3), 1.0 - 1e-3)

    def r_total(self, q: float) -> float:
        """Return total pipe thermal resistance ``R_tot(|Q|) = dT(|Q|)/|Q|`` [K/W]."""
        q_abs = abs(float(q))
        if q_abs <= self._q_min:
            return max(self._dt_min / self._q_min, 1e-7)
        return max(self.delta_t(q_abs) / q_abs, 1e-7)

    def q_from_delta_t(self, dt: float) -> float:
        """Inverse lookup ``Q(|dT|)`` [W] along a strictly increasing ``dT(Q)`` curve."""
        dt_abs = abs(float(dt))
        if dt_abs <= self._dt_min:
            return self._q_min * (dt_abs / self._dt_min)
        if dt_abs >= self._dt_max:
            return self._q_max + (dt_abs - self._dt_max) / self._slope_last
        for (q0, dt0), (q1, dt1) in zip(self._points, self._points[1:]):
            if dt0 <= dt_abs <= dt1:
                if dt1 == dt0:
                    return q0
                return q0 + (q1 - q0) * (dt_abs - dt0) / (dt1 - dt0)
        return self._q_max

    def _solve_load_line_q(self, dt_open: float, r_ext: float) -> float:
        """Intersect ``dT_curve(q) = dt_open - r_ext * q`` for ``q > 0`` via bisection."""

        def f(q: float) -> float:
            return self.delta_t(q) + r_ext * q - dt_open

        if r_ext > 0.0:
            q_hi = max(dt_open / r_ext, self._q_min)
        else:
            q_hi = max(self._q_max, self._q_min)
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

    def target_operating_point(
        self,
        q_cfd: float,
        dt_cfd: float,
        prev_q: float | None = None,
        prev_dt: float | None = None,
    ) -> tuple[float, float]:
        """Return stabilized ``(R_raw, Q_target)`` using 2-point CFD load-line intersection."""
        q1 = abs(float(q_cfd))
        dt1 = abs(float(dt_cfd))

        if prev_q is not None and prev_dt is not None and self._strictly_increasing_dt and dt1 > 1e-12:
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
        if not self._strictly_increasing_dt or dt1 <= 1e-12:
            return r_q, q1
        if dt1 <= self._dt_min:
            r_dt = max(self._dt_min / self._q_min, 1e-7)
            q_inv = self._q_min * (dt1 / self._dt_min)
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
        """Return stabilized next target resistance."""
        return self.target_operating_point(q_cfd, dt_cfd, prev_q=prev_q, prev_dt=prev_dt)[0]

    def summary(self, q_eval: float) -> dict:
        r_vals = [dt / q for q, dt in self._points]
        dt_ev = self.delta_t(q_eval)
        dte_ev = self.delta_t_evap(q_eval)
        return {
            "shape": "empirical",
            "Q_eval": abs(float(q_eval)),
            "dT_eval": dt_ev,
            "dT_evap_eval": dte_ev,
            "dT_cond_eval": (dt_ev - dte_ev) if dte_ev is not None else None,
            "evap_fraction": self.evap_fraction(q_eval),
            "has_evap_split": self._has_evap_split,
            "strictly_increasing_dt": self._strictly_increasing_dt,
            "initial_power": self._initial_power,
            "R_tot": self.r_total(q_eval),
            "Q_min": self._q_min,
            "Q_max": self._q_max,
            "R_min": min(r_vals),
            "R_max": max(r_vals),
            "n_points": len(self._points),
        }


# ---------------------------------------------------------------------------
# Network resistor graph assembly (pure math, shared by builders & solvers)
# ---------------------------------------------------------------------------


def compute_network_resistances(
    res: HeatPipeResistance,
    sec_areas: dict[str, dict[int, float]],
    t_eval: float,
) -> dict:
    """Compute all radial and optional axial link resistances at ``t_eval``."""
    adiab_faces = sec_areas.get("Adiab") or {}
    has_adiab_faces = bool(adiab_faces) and sum(adiab_faces.values()) > 0.0
    include_axial = res.includes_axial()
    has_adiab = res.section_length("adiab") > 0.0 and (include_axial or has_adiab_faces)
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

    if include_axial:
        rw1, rw2 = res.r_wall_axial(t_eval)
        rk1, rk2 = res.r_wick_axial(t_eval)
        r_wall_ax: tuple[float, ...] = (rw1, rw2) if has_adiab else (rw1 + rw2,)
        r_wick_ax: tuple[float, ...] = (rk1, rk2) if has_adiab else (rk1 + rk2,)
    else:
        r_wall_ax = ()
        r_wick_ax = ()

    return {
        "has_adiab": has_adiab,
        "include_axial": include_axial,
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


def compute_empirical_resistances(
    r_tot: float,
    sec_areas: dict[str, dict[int, float]],
    evap_frac: float | None = None,
) -> dict:
    """Split total empirical resistance ``r_tot`` [K/W] across Evap, Cond, and optional Adiab."""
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


# ---------------------------------------------------------------------------
# Exact steady-state nodal Kirchhoff state solvers
# ---------------------------------------------------------------------------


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
    """Solve the exact nodal Kirchhoff balance on the 1D analytical pipe resistor network."""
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
    n_nodes = 2 * m + 1

    G = [[0.0] * n_nodes for _ in range(n_nodes)]
    rhs = [0.0] * n_nodes

    def _stamp_r(i: int, j: int, r: float) -> None:
        g = 1.0 / r
        G[i][i] += g
        G[j][j] += g
        G[i][j] -= g
        G[j][i] -= g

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

    if nr["include_axial"]:
        for idx in range(m - 1):
            _stamp_r(idx, idx + 1, nr["axial"]["wall"][idx])
            _stamp_r(m + idx, m + idx + 1, nr["axial"]["wick"][idx])

    t_nodes = _solve_linear_system(G, rhs)
    t_vapor = t_nodes[v_idx]

    evap_idx = sections.index("Evap")
    cond_idx = sections.index("Cond")
    r_eq_evap = nr["radial"]["Evap"]["r_face_to_wall_eq"]
    r_eq_cond = nr["radial"]["Cond"]["r_face_to_wall_eq"]
    q_evap = (sec_t_k["Evap"] - t_nodes[evap_idx]) / r_eq_evap
    q_cond_out = (t_nodes[cond_idx] - sec_t_k["Cond"]) / r_eq_cond

    if (
        "Adiab" in sections
        and sec_t_k.get("Adiab") is not None
        and nr["radial"]["Adiab"]["r_face_to_wall_eq"] is not None
    ):
        adiab_idx = sections.index("Adiab")
        q_adiab = (sec_t_k["Adiab"] - t_nodes[adiab_idx]) / nr["radial"]["Adiab"]["r_face_to_wall_eq"]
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
    """Solve the exact nodal Kirchhoff balance for a 2D per-face star network."""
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
