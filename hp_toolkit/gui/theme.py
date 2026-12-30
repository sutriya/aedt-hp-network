# -*- coding: utf-8 -*-
"""Ansys light/dark theme controller, built-in material templates, and GUI formatting helpers.

Layer 3 GUI foundation module: depends only on ``hp_toolkit.physics`` and Tkinter.
"""

from __future__ import annotations

import copy
import os
import tkinter as tk
from tkinter import ttk
from typing import Any

from hp_toolkit.physics import to_meter


ICON_SUN = "\u2600"
ICON_MOON = "\u263d"


class FallbackExtensionTheme:
    """Fallback matching PyAEDT's ``ExtensionTheme`` light/dark Ansys palettes."""

    _ANSYS_GOLD = "#FFB71B"
    _ANSYS_GOLD_HOVER = "#E6A200"

    def __init__(self) -> None:
        self.light = {
            "widget_bg": "#FAFAFA",
            "text": "#1E1E1E",
            "button_bg": "#E8E8E8",
            "button_hover_bg": "#DADADA",
            "button_active_bg": "#CACACA",
            "button_disabled_bg": "#D9D9D9",
            "button_disabled_fg": "#7A7A7A",
            "button_border": "#C0C0C0",
            "tab_bg_inactive": "#F0F0F0",
            "tab_bg_active": "#FAFAFA",
            "tab_border": "#D4D4D4",
            "label_bg": "#FAFAFA",
            "label_fg": "#1E1E1E",
            "labelframe_bg": "#FAFAFA",
            "labelframe_fg": "#1E1E1E",
            "labelframe_title_bg": "#FAFAFA",
            "labelframe_title_fg": "#1E1E1E",
            "radiobutton_bg": "#FAFAFA",
            "radiobutton_fg": "#1E1E1E",
            "radiobutton_selected": "#D6D6D6",
            "radiobutton_unselected": "#FAFAFA",
            "pane_bg": "#F2F2F2",
            "sash_color": "#C8C8C8",
            "combobox_bg": "#FFFFFF",
            "combobox_arrow_bg": "#E8E8E8",
            "combobox_arrow_fg": "#1E1E1E",
            "combobox_readonly_bg": "#F2F2F2",
            "checkbutton_bg": "#FAFAFA",
            "checkbutton_fg": "#1E1E1E",
            "checkbutton_indicator_bg": "#D4D4D4",
            "checkbutton_active_bg": "#CACACA",
        }
        self.dark = {
            "widget_bg": "#2D2F31",
            "text": "#E4E4E4",
            "button_bg": "#3C3F41",
            "button_hover_bg": "#4A4D50",
            "button_active_bg": "#575B5E",
            "button_disabled_bg": "#45484B",
            "button_disabled_fg": "#9A9A9A",
            "button_border": "#5C5F62",
            "tab_bg_inactive": "#2D2F31",
            "tab_bg_active": "#383A3C",
            "tab_border": "#3E4042",
            "label_bg": "#2D2F31",
            "label_fg": "#E4E4E4",
            "labelframe_bg": "#2D2F31",
            "labelframe_fg": "#E4E4E4",
            "labelframe_title_bg": "#2D2F31",
            "labelframe_title_fg": "#E4E4E4",
            "radiobutton_bg": "#2D2F31",
            "radiobutton_fg": "#E4E4E4",
            "radiobutton_selected": "#4A4D50",
            "radiobutton_unselected": "#2D2F31",
            "pane_bg": "#262829",
            "sash_color": "#3E4042",
            "combobox_bg": "#2D2F31",
            "combobox_arrow_bg": "#4A4D50",
            "combobox_arrow_fg": "#E4E4E4",
            "combobox_readonly_bg": "#3C3F41",
            "checkbutton_bg": "#2D2F31",
            "checkbutton_fg": "#E4E4E4",
            "checkbutton_indicator_bg": "#4A4D50",
            "checkbutton_active_bg": "#575B5E",
        }
        self.default_font = ("Segoe UI", 10)
        self.heading_font = ("Segoe UI", 11, "bold")

    def apply_light_theme(self, style: ttk.Style) -> None:
        self._apply_theme(style, self.light)

    def apply_dark_theme(self, style: ttk.Style) -> None:
        self._apply_theme(style, self.dark)

    def _apply_theme(self, style: ttk.Style, colors: dict[str, str]) -> None:
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", background=colors["widget_bg"], foreground=colors["text"], font=self.default_font)
        style.configure("PyAEDT.TFrame", background=colors["widget_bg"])
        style.configure(
            "PyAEDT.TLabel",
            background=colors["label_bg"],
            foreground=colors["label_fg"],
            font=self.default_font,
        )
        style.configure(
            "PyAEDT.Heading.TLabel",
            background=colors["label_bg"],
            foreground=colors["label_fg"],
            font=self.heading_font,
        )
        style.configure(
            "PyAEDT.TLabelframe",
            background=colors["labelframe_bg"],
            foreground=colors["labelframe_fg"],
            bordercolor=colors["tab_border"],
            relief="groove",
        )
        style.configure(
            "PyAEDT.TLabelframe.Label",
            background=colors["labelframe_title_bg"],
            foreground=colors["labelframe_title_fg"],
            font=(self.default_font[0], self.default_font[1], "bold"),
        )
        style.configure(
            "PyAEDT.TButton",
            background=colors["button_bg"],
            foreground=colors["text"],
            bordercolor=colors["button_border"],
            relief="flat",
            focuscolor="none",
            padding=(10, 5),
            font=self.default_font,
        )
        style.map(
            "PyAEDT.TButton",
            background=[
                ("disabled", colors["button_disabled_bg"]),
                ("pressed", colors["button_active_bg"]),
                ("active", colors["button_hover_bg"]),
                ("!active", colors["button_bg"]),
            ],
            foreground=[
                ("disabled", colors["button_disabled_fg"]),
                ("!disabled", colors["text"]),
            ],
        )
        style.configure(
            "PyAEDT.ActionLaunch.TButton",
            background=self._ANSYS_GOLD,
            foreground="black",
            borderwidth=0,
            relief="flat",
            focuscolor="none",
            font=(self.default_font[0], self.default_font[1], "bold"),
            padding=(12, 5),
        )
        style.map(
            "PyAEDT.ActionLaunch.TButton",
            background=[
                ("disabled", colors["button_disabled_bg"]),
                ("active", self._ANSYS_GOLD_HOVER),
                ("!active", self._ANSYS_GOLD),
            ],
            foreground=[
                ("disabled", colors["button_disabled_fg"]),
                ("active", "black"),
                ("!active", "black"),
            ],
        )
        style.configure(
            "PyAEDT.Danger.TButton",
            background=colors["button_bg"],
            foreground="#E05252" if colors is self.dark else "#C62828",
            bordercolor=colors["button_border"],
            relief="flat",
            focuscolor="none",
            padding=(8, 4),
            font=self.default_font,
        )
        style.configure(
            "PyAEDT.TEntry",
            fieldbackground=colors["combobox_bg"],
            foreground=colors["text"],
            insertcolor=colors["text"],
            bordercolor=colors["button_border"],
            padding=(4, 3),
        )
        style.configure(
            "PyAEDT.TCombobox",
            fieldbackground=colors["combobox_bg"],
            background=colors["combobox_arrow_bg"],
            foreground=colors["text"],
            arrowcolor=colors["combobox_arrow_fg"],
            bordercolor=colors["button_border"],
            padding=(4, 3),
        )
        style.map(
            "PyAEDT.TCombobox",
            fieldbackground=[("readonly", colors["combobox_readonly_bg"]), ("!readonly", colors["combobox_bg"])],
            foreground=[("readonly", colors["text"]), ("!readonly", colors["text"])],
        )
        style.configure(
            "PyAEDT.TRadiobutton",
            background=colors["radiobutton_bg"],
            foreground=colors["radiobutton_fg"],
            indicatorcolor=colors["radiobutton_unselected"],
            focuscolor="none",
        )
        style.map(
            "PyAEDT.TRadiobutton",
            background=[("active", colors["radiobutton_bg"])],
            indicatorcolor=[("selected", self._ANSYS_GOLD), ("!selected", colors["radiobutton_unselected"])],
        )
        style.configure(
            "PyAEDT.TCheckbutton",
            background=colors["checkbutton_bg"],
            foreground=colors["checkbutton_fg"],
            indicatorcolor=colors["checkbutton_indicator_bg"],
            focuscolor="none",
        )
        style.map(
            "PyAEDT.TCheckbutton",
            background=[("active", colors["checkbutton_bg"])],
            indicatorcolor=[("selected", self._ANSYS_GOLD), ("!selected", colors["checkbutton_indicator_bg"])],
        )
        style.configure("TNotebook", background=colors["widget_bg"], bordercolor=colors["tab_border"])
        style.configure(
            "TNotebook.Tab",
            background=colors["tab_bg_inactive"],
            foreground=colors["text"],
            bordercolor=colors["tab_border"],
            padding=(12, 6),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", colors["tab_bg_active"]), ("!selected", colors["tab_bg_inactive"])],
        )
        style.configure(
            "Treeview",
            background=colors["pane_bg"],
            fieldbackground=colors["pane_bg"],
            foreground=colors["text"],
            bordercolor=colors["button_border"],
            rowheight=23,
            font=self.default_font,
        )
        style.configure(
            "Treeview.Heading",
            background=colors["button_bg"],
            foreground=colors["text"],
            bordercolor=colors["button_border"],
            font=(self.default_font[0], 9, "bold"),
        )
        style.map(
            "Treeview",
            background=[("selected", colors["button_active_bg"])],
            foreground=[("selected", colors["text"])],
        )


def _load_theme_helpers():
    """Prefer PyAEDT's built-in ``ExtensionTheme`` & ``get_aedt_theme`` when available."""
    try:
        from ansys.aedt.core.extensions.misc import ExtensionTheme, get_aedt_theme

        return ExtensionTheme, get_aedt_theme
    except Exception:
        return FallbackExtensionTheme, lambda: os.getenv("PYAEDT_GLOBAL_THEME", "light")


class ThemeController:
    """Encapsulates light/dark Ansys theme state and ttk style configuration."""

    def __init__(self, root: tk.Tk) -> None:
        self._root = root
        theme_cls, get_theme_fn = _load_theme_helpers()
        self._theme = theme_cls()
        self._style = ttk.Style(root)
        raw_theme = str(get_theme_fn() or "light").lower()
        self._theme_name = "dark" if "dark" in raw_theme else "light"

    def theme_name(self) -> str:
        return self._theme_name

    def current_palette(self) -> dict[str, str]:
        return self._theme.dark if self._theme_name == "dark" else self._theme.light

    def toggle_button_label(self) -> str:
        return f"{ICON_SUN} Light" if self._theme_name == "dark" else f"{ICON_MOON} Dark"

    def apply(self, theme_name: str | None = None) -> dict[str, str]:
        if theme_name is not None:
            self._theme_name = "dark" if str(theme_name).lower() == "dark" else "light"
        if self._theme_name == "dark":
            self._theme.apply_dark_theme(self._style)
            colors = self._theme.dark
        else:
            self._theme.apply_light_theme(self._style)
            colors = self._theme.light

        self._root.configure(bg=colors["widget_bg"])
        font_base = getattr(self._theme, "default_font", ("Segoe UI", 10))
        muted_fg = "#A0A4A8" if self._theme_name == "dark" else "#5A5A5A"
        accent_bg = "#FFB71B"
        accent_hover = "#E6A200"

        self._style.configure(
            "PyAEDT.Title.TLabel",
            background=colors["label_bg"],
            foreground=colors["label_fg"],
            font=(font_base[0], 12, "bold"),
        )
        self._style.configure(
            "PyAEDT.Muted.TLabel",
            background=colors["label_bg"],
            foreground=muted_fg,
            font=(font_base[0], 9),
        )
        self._style.configure(
            "PyAEDT.Preview.TLabel",
            background=colors["pane_bg"],
            foreground=colors["text"],
            font=("Consolas", 9),
            padding=(8, 6),
        )
        self._style.configure(
            "PyAEDT.ActionLaunch.TButton",
            background=accent_bg,
            foreground="black",
            borderwidth=0,
            relief="flat",
            focuscolor="none",
            font=(font_base[0], 10, "bold"),
            padding=(12, 5),
        )
        self._style.map(
            "PyAEDT.ActionLaunch.TButton",
            background=[
                ("disabled", colors["button_disabled_bg"]),
                ("active", accent_hover),
                ("!active", accent_bg),
            ],
            foreground=[
                ("disabled", colors["button_disabled_fg"]),
                ("active", "black"),
                ("!active", "black"),
            ],
        )
        self._style.configure(
            "Treeview",
            background=colors["pane_bg"],
            fieldbackground=colors["pane_bg"],
            foreground=colors["text"],
            bordercolor=colors["button_border"],
            rowheight=23,
            font=font_base,
        )
        self._style.configure(
            "Treeview.Heading",
            background=colors["button_bg"],
            foreground=colors["text"],
            bordercolor=colors["button_border"],
            font=(font_base[0], 9, "bold"),
        )
        self._style.map(
            "Treeview",
            background=[("selected", colors["button_active_bg"])],
            foreground=[("selected", colors["text"])],
        )
        self._style.configure(
            "PyAEDT.Horizontal.TProgressbar",
            troughcolor=colors["pane_bg"],
            background=accent_bg,
            bordercolor=colors["tab_border"],
        )
        return colors

    def toggle(self) -> dict[str, str]:
        return self.apply("dark" if self._theme_name == "light" else "light")


# ---------------------------------------------------------------------------
# Built-in Material Templates, Defaults & Formatting Helpers
# ---------------------------------------------------------------------------

MATERIAL_TEMPLATES: dict[str, dict[str, Any]] = {
    "Copper + Water (273-373 K)": {
        "wall_k": 385.0,
        "k_wick_solid": 385.0,
        "porosity": 0.60,
        "fluid_k_constant": 0.65,
        "fluid_k_points": [
            [273, 0.561],
            [293, 0.598],
            [313, 0.628],
            [333, 0.651],
            [353, 0.670],
            [373, 0.681],
        ],
    },
    "Aluminum + Ammonia (220-313 K)": {
        "wall_k": 205.0,
        "k_wick_solid": 205.0,
        "porosity": 0.65,
        "fluid_k_constant": 0.52,
        "fluid_k_points": [
            [220, 0.661],
            [240, 0.614],
            [260, 0.568],
            [280, 0.521],
            [300, 0.475],
            [313, 0.445],
        ],
    },
    "SS316 + Sodium (800-1300 K)": {
        "wall_k": 21.5,
        "k_wick_solid": 21.5,
        "porosity": 0.70,
        "fluid_k_constant": 60.0,
        "fluid_k_points": [
            [800, 65.5],
            [900, 61.5],
            [1000, 57.5],
            [1100, 54.0],
            [1200, 51.0],
            [1300, 48.0],
        ],
    },
}

DEFAULT_ROUNDED_RECT_DIMS: dict[str, Any] = {
    "L_evap": "100mm",
    "L_adiab": "150mm",
    "L_cond": "100mm",
    "width": "12mm",
    "height": "4mm",
    "r_corner": "2mm",
    "t_wall": "0.5mm",
    "t_wick": "0.5mm",
    "cfd_sharp_box": True,
}

DEFAULT_CIRCULAR_DIMS: dict[str, Any] = {
    "L_evap": "300mm",
    "L_adiab": "200mm",
    "L_cond": "500mm",
    "r_wall_out": "12.5mm",
    "r_wall_in": "10.5mm",
    "r_vapor": "9.5mm",
}

SAMPLE_EMPIRICAL_POINTS: list[list[float]] = [
    [13.7, 3.05, 0.82],
    [20.6, 3.83, 1.05],
    [27.4, 5.23, 1.51],
    [34.3, 12.63, 5.67],
    [41.1, 27.37, 17.49],
]


def default_config() -> dict[str, Any]:
    return {
        "mode": "analytical",
        "project": None,
        "design": None,
        "setup": "Setup1",
        "build_only": False,
        "initial_temperature": 350.0,
        "initial_power": None,
        "ns_pattern": "NS_{SEC}_{PIPE}",
        "convergence": {
            "n_max_iter": 15,
            "dT_tol": 0.5,
            "dQ_tol": 1.0,
            "relaxation": 1.0,
            "rebuild_dT_min": 0.05,
            "iter_setup_convergence": {
                "copy_from_base": True,
                "criteria": {
                    "Max Iterations": None,
                    "Flow": None,
                    "Energy": None,
                    "Turbulent Kinetic Energy": None,
                    "Turbulent Dissipation Rate": None,
                    "Specific Dissipation Rate": None,
                    "Discrete Ordinates": None,
                },
            },
        },
        "output": {
            "log": "results/iter_log.csv",
            "summary": "results/pipes_summary.csv",
        },
        "mesh_refinement": {
            "enabled": False,
            "target": "objects",
            "min_level": 1,
            "max_level": 2,
            "name": "_HP_Network_Mesh",
        },
        "presets": {
            "cu_water_flat_12x4": {
                "include_axial_adiabatic": True,
                "dims": copy.deepcopy(DEFAULT_ROUNDED_RECT_DIMS),
                "materials": copy.deepcopy(MATERIAL_TEMPLATES["Copper + Water (273-373 K)"]),
            },
            "exp_terkon_d5_l300": {
                "dT_vs_Q": copy.deepcopy(SAMPLE_EMPIRICAL_POINTS),
            },
        },
        "pipes": {
            "HP1": {
                "preset": "cu_water_flat_12x4",
                "enabled": True,
            }
        },
    }


def pipe_shape(dims: dict[str, Any]) -> str:
    if "width" in dims and "height" in dims:
        return "rounded_rect"
    if "r_wall_out" in dims:
        return "circle"
    return "rounded_rect"


def fmt_num(val: Any, digits: int = 3) -> str:
    if val is None or val == "":
        return "—"
    try:
        return f"{float(val):.{digits}f}"
    except (TypeError, ValueError):
        return str(val)


def fmt_sci(val: Any) -> str:
    if val is None or val == "":
        return "—"
    try:
        f = float(val)
        if abs(f) >= 1e3 or (0 < abs(f) < 1e-2):
            return f"{f:.3e}"
        return f"{f:.4f}"
    except (TypeError, ValueError):
        return str(val)


def dim_to_mm_str(val: Any) -> str:
    """Format a config dimension as a plain millimeter number string for GUI entry fields."""
    if val is None or val == "":
        return ""
    try:
        mm = to_meter(val) * 1e3
        return f"{mm:.10g}"
    except Exception:
        return str(val).strip()


def mm_entry_to_dim(raw: str) -> str:
    """Convert a plain millimeter number typed in the GUI into a ``<val>mm`` config string."""
    s = raw.strip().replace(",", ".")
    if not s:
        return ""
    try:
        val = float(s)
    except ValueError:
        return s
    return f"{val:.10g}mm"
