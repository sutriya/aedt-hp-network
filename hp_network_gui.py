#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
hp_network_gui.py
=================
Native Ansys-themed Tkinter/ttk GUI toolkit for ``hp_network.py``.

Designed to be launched directly from an active Ansys AEDT Icepak session via:
    Automation -> Run PyAEDT Script  (select ``hp_network_gui.py``)
or pinned via:
    Automation -> Extension Manager -> Custom

Requires only PyAEDT and the Python standard library (``tkinter``, ``ttk``,
``json``, ``csv``, ``threading``, ``queue``).
"""

from __future__ import annotations

import copy
import csv
import json
import os
import queue
import sys
import threading
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any


def _script_dir() -> str:
    """Directory of this script, robust to AEDT exec/runpy runners."""
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:
        return os.getcwd()


_SCRIPT_DIR = _script_dir()
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import hp_network as hp  # noqa: E402


# ---------------------------------------------------------------------------
# Ansys / PyAEDT Extension Theme (with standalone fallback)
# ---------------------------------------------------------------------------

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
            "combobox_readonly_bg": "#262829",
            "checkbutton_bg": "#2D2F31",
            "checkbutton_fg": "#E4E4E4",
            "checkbutton_indicator_bg": "#262829",
            "checkbutton_active_bg": "#4A4D50",
        }
        self.default_font = ("Segoe UI", 10)

    def apply_light_theme(self, style: ttk.Style) -> None:
        self._apply_theme(style, self.light)

    def apply_dark_theme(self, style: ttk.Style) -> None:
        self._apply_theme(style, self.dark)

    def _apply_theme(self, style: ttk.Style, colors: dict[str, str]) -> None:
        style.theme_use("clam")
        style.configure(
            "PyAEDT.TFrame",
            background=colors["widget_bg"],
            borderwidth=0,
            relief="flat",
        )
        style.configure(
            "PyAEDT.TLabel",
            background=colors["label_bg"],
            foreground=colors["label_fg"],
            font=self.default_font,
        )
        style.configure(
            "PyAEDT.TLabelframe",
            background=colors["labelframe_bg"],
            foreground=colors["labelframe_fg"],
            borderwidth=1,
            relief="groove",
            bordercolor=colors["tab_border"],
            font=self.default_font,
        )
        style.configure(
            "PyAEDT.TLabelframe.Label",
            background=colors["labelframe_title_bg"],
            foreground=colors["labelframe_title_fg"],
            font=self.default_font,
        )
        style.configure(
            "PyAEDT.TButton",
            background=colors["button_bg"],
            foreground=colors["text"],
            borderwidth=1,
            relief="flat",
            focuscolor="none",
            font=self.default_font,
            padding=(10, 5),
            bordercolor=colors["button_border"],
        )
        style.map(
            "PyAEDT.TButton",
            background=[
                ("disabled", colors["button_disabled_bg"]),
                ("active", colors["button_active_bg"]),
                ("!active", colors["button_bg"]),
            ],
            foreground=[
                ("disabled", colors["button_disabled_fg"]),
                ("active", colors["text"]),
                ("!active", colors["text"]),
            ],
        )
        style.configure(
            "PyAEDT.ActionLaunch.TButton",
            background=self._ANSYS_GOLD,
            foreground="black",
            borderwidth=0,
            relief="flat",
            focuscolor="none",
            font=("Segoe UI", 10, "bold"),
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
            background="#CF222E",
            foreground="white",
            borderwidth=0,
            relief="flat",
            focuscolor="none",
            font=self.default_font,
            padding=(8, 4),
        )
        style.map(
            "PyAEDT.Danger.TButton",
            background=[
                ("disabled", colors["button_disabled_bg"]),
                ("active", "#B3151E"),
                ("!active", "#CF222E"),
            ],
            foreground=[
                ("disabled", colors["button_disabled_fg"]),
                ("active", "white"),
                ("!active", "white"),
            ],
        )
        style.configure(
            "TNotebook",
            background=colors["tab_bg_inactive"],
            bordercolor=colors["tab_border"],
            lightcolor=colors["tab_bg_inactive"],
            darkcolor=colors["tab_bg_inactive"],
            tabmargins=(2, 2, 2, 0),
        )
        style.configure(
            "TNotebook.Tab",
            background=colors["tab_bg_inactive"],
            foreground=colors["text"],
            bordercolor=colors["tab_border"],
            font=self.default_font,
            padding=(12, 5),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", colors["tab_bg_active"])],
            foreground=[("selected", colors["text"])],
        )
        style.configure(
            "PyAEDT.TRadiobutton",
            background=colors["radiobutton_bg"],
            foreground=colors["radiobutton_fg"],
            focuscolor="none",
            font=self.default_font,
        )
        style.map(
            "PyAEDT.TRadiobutton",
            background=[
                ("active", colors["radiobutton_selected"]),
                ("selected", colors["radiobutton_selected"]),
                ("!selected", colors["radiobutton_unselected"]),
            ],
        )
        style.configure(
            "PyAEDT.TCheckbutton",
            background=colors["checkbutton_bg"],
            foreground=colors["checkbutton_fg"],
            font=self.default_font,
            indicatorcolor=colors["checkbutton_indicator_bg"],
            focuscolor="none",
        )
        style.map(
            "PyAEDT.TCheckbutton",
            background=[("active", colors["checkbutton_active_bg"])],
        )
        for style_name in ("TCombobox", "PyAEDT.TCombobox"):
            style.configure(
                style_name,
                fieldbackground=colors["combobox_bg"],
                background=colors["combobox_arrow_bg"],
                foreground=colors["text"],
                font=self.default_font,
                arrowcolor=colors["combobox_arrow_fg"],
                bordercolor=colors["button_border"],
                padding=(4, 2),
            )
            style.map(
                style_name,
                fieldbackground=[("readonly", colors["combobox_readonly_bg"])],
                foreground=[("readonly", colors["text"])],
            )
        for style_name in ("TEntry", "PyAEDT.TEntry"):
            style.configure(
                style_name,
                fieldbackground=colors["combobox_bg"],
                foreground=colors["text"],
                font=self.default_font,
                bordercolor=colors["button_border"],
                padding=(4, 2),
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


# ---------------------------------------------------------------------------
# Built-in Material Templates & Config Defaults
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

# Rescaled from Thercon RDTU.067314.200-04 (D=5mm, L=300mm, sintered wick, water, horizontal):
# Reference 60/180/60 mm (L_eff=240 mm) -> Target 150/50/100 mm (L_eff=175 mm, k_Q=240/175=1.3714)
# Columns: [Q_W, dT_total_K (T_evap - T_cond), dT_evap_K (T_evap - T_adiab)]
SAMPLE_EMPIRICAL_POINTS: list[list[float]] = [
    [13.7, 3.05, 0.82],
    [20.6, 3.83, 1.05],
    [27.4, 5.23, 1.51],
    [34.3, 12.63, 5.67],
    [41.1, 27.37, 17.49],
]


def _default_config() -> dict[str, Any]:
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
        },
        "output": {
            "log": "results/iter_log.csv",
            "summary": "results/pipes_summary.csv",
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


def _pipe_shape(dims: dict[str, Any]) -> str:
    if "width" in dims and "height" in dims:
        return "rounded_rect"
    if "r_wall_out" in dims:
        return "circle"
    return "rounded_rect"


def _fmt_num(val: Any, digits: int = 3) -> str:
    if val is None or val == "":
        return "—"
    try:
        return f"{float(val):.{digits}f}"
    except (TypeError, ValueError):
        return str(val)


def _fmt_sci(val: Any) -> str:
    if val is None or val == "":
        return "—"
    try:
        f = float(val)
        if abs(f) >= 1e3 or (0 < abs(f) < 1e-2):
            return f"{f:.3e}"
        return f"{f:.4f}"
    except (TypeError, ValueError):
        return str(val)


def _dim_to_mm_str(val: Any) -> str:
    """Format a config dimension as a plain millimeter number string for GUI entry fields."""
    if val is None or val == "":
        return ""
    try:
        mm = hp.to_meter(val) * 1e3
        return f"{mm:.10g}"
    except Exception:
        return str(val).strip()


def _mm_entry_to_dim(raw: str) -> str:
    """Convert a plain millimeter number typed in the GUI into a ``<val>mm`` config string."""
    s = raw.strip().replace(",", ".")
    if not s:
        return ""
    try:
        val = float(s)
    except ValueError:
        return s
    return f"{val:.10g}mm"


# ---------------------------------------------------------------------------
# Main GUI Application
# ---------------------------------------------------------------------------


class HPNetworkGUI:
    """Ansys-themed Tkinter GUI for configuring, previewing, and running ``hp_network.py``."""

    NO_PRESET_LABEL = "(none)"

    def __init__(
        self,
        config_path: str | None = None,
        auto_refresh_aedt: bool = True,
        show_dialogs: bool = True,
    ) -> None:
        self.show_dialogs = show_dialogs
        self._busy = False
        self._loading_pipe = False
        self._selected_pipe: str | None = None
        self._active_mode: str = "analytical"
        self._current_fluid_k_points: list[list[float]] | None = None
        self._current_dt_vs_q: list[list[float]] = []
        self._msg_queue: queue.Queue[tuple] = queue.Queue()
        self._poll_id: str | None = None

        self.aedt_project: str = ""
        self.aedt_design: str = ""
        self.aedt_setups: list[str] = []
        self.aedt_ns: list[str] = []

        # Resolve initial config file
        if config_path is None:
            cand = os.path.join(_SCRIPT_DIR, "hp_config.json")
            self.config_path = cand
        else:
            self.config_path = os.path.abspath(config_path)

        if os.path.isfile(self.config_path):
            try:
                self.cfg = hp.load_config(self.config_path)
            except Exception:
                self.cfg = _default_config()
        else:
            self.cfg = _default_config()

        # Root window & Ansys theme
        self.root = tk.Tk()
        self.root.title("HP-Network — Icepak Heat-Pipe Toolkit")
        self.root.geometry("1120x740")
        self.root.minsize(960, 640)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        ThemeCls, get_theme_fn = _load_theme_helpers()
        self.theme = ThemeCls()
        self.style = ttk.Style(self.root)
        raw_theme = str(get_theme_fn() or "light").lower()
        self.theme_name = "dark" if "dark" in raw_theme else "light"

        # Tkinter variables
        self._init_vars()

        # Build layout
        self._build_ui()
        self.apply_theme(self.theme_name)

        # Populate UI from config & any existing summary CSV
        self._load_solver_fields_from_cfg()
        self._apply_mode_visibility()
        self._refresh_preset_combo_values()
        self._refresh_pipes_tree(select_first=True)
        self._load_existing_summary_csv()

        # Start thread-safe queue poller
        self._poll_id = self.root.after(80, self._poll_queue)

        if auto_refresh_aedt:
            self.root.after(150, self.refresh_from_aedt)

    # ------------------------------------------------------------------
    # Tk Variables
    # ------------------------------------------------------------------

    def _init_vars(self) -> None:
        # Top status
        self.var_aedt_status = tk.StringVar(value="AEDT: not queried")
        self.var_config_label = tk.StringVar(value=os.path.basename(self.config_path))

        # Global calculation mode
        self.var_mode = tk.StringVar(value="analytical")
        self.var_global_init_q = tk.StringVar(value="")

        # Pipe settings
        self.var_pipe_name = tk.StringVar()
        self.var_pipe_enabled = tk.BooleanVar(value=True)
        self.var_pipe_preset = tk.StringVar(value=self.NO_PRESET_LABEL)
        self.var_pipe_init_t = tk.StringVar()
        self.var_pipe_init_q = tk.StringVar()
        self.var_ns_evap = tk.StringVar()
        self.var_ns_adiab = tk.StringVar()
        self.var_ns_cond = tk.StringVar()
        self.var_ns_faces = tk.StringVar()
        self.var_ns_hint = tk.StringVar(value="")

        # Empirical point editor inputs
        self.var_pt_q = tk.StringVar(value="")
        self.var_pt_dt = tk.StringVar(value="")
        self.var_pt_dte = tk.StringVar(value="")

        # Geometry
        self.var_shape = tk.StringVar(value="rounded_rect")
        self.var_L_evap = tk.StringVar()
        self.var_L_adiab = tk.StringVar()
        self.var_L_cond = tk.StringVar()

        self.var_width = tk.StringVar()
        self.var_height = tk.StringVar()
        self.var_r_corner = tk.StringVar()
        self.var_t_wall = tk.StringVar()
        self.var_t_wick = tk.StringVar()
        self.var_cfd_sharp_box = tk.BooleanVar(value=True)

        self.var_r_wall_out = tk.StringVar()
        self.var_r_wall_in = tk.StringVar()
        self.var_r_vapor = tk.StringVar()

        # Materials
        self.var_mat_template = tk.StringVar(value=list(MATERIAL_TEMPLATES.keys())[0])
        self.var_wall_k = tk.StringVar()
        self.var_k_wick_solid = tk.StringVar()
        self.var_porosity = tk.StringVar()
        self.var_fluid_k_const = tk.StringVar()
        self.var_include_axial = tk.BooleanVar(value=True)
        self.var_use_kl_curve = tk.BooleanVar(value=True)
        self.var_kl_curve_info = tk.StringVar(value="")

        # Live physics preview
        self.var_preview_text = tk.StringVar(value="Select a pipe to preview thermal resistances.")

        # Solver & Output
        self.var_setup = tk.StringVar(value="Setup1")
        self.var_project = tk.StringVar(value="")
        self.var_design = tk.StringVar(value="")
        self.var_global_init_t = tk.StringVar(value="350")
        self.var_ns_pattern = tk.StringVar(value="NS_{SEC}_{PIPE}")
        self.var_n_max_iter = tk.StringVar(value="15")
        self.var_dT_tol = tk.StringVar(value="0.5")
        self.var_dQ_tol = tk.StringVar(value="1.0")
        self.var_relaxation = tk.StringVar(value="1.0")
        self.var_rebuild_dT_min = tk.StringVar(value="0.05")
        self.var_continue_prev = tk.BooleanVar(value=True)
        self.var_frozen_flow = tk.BooleanVar(value=True)
        self.var_out_log = tk.StringVar(value="results/iter_log.csv")
        self.var_out_summary = tk.StringVar(value="results/pipes_summary.csv")
        self.var_save_project = tk.BooleanVar(value=False)

        # Results banner & bottom status
        self.var_ensemble_summary = tk.StringVar(
            value="No solve results yet. Click 'Build Only', 'Solve Only', or 'Build & Solve (Iterate)'."
        )
        self.var_status = tk.StringVar(value="Ready.")

        # Bind live preview updates to geometry/material/temperature variables
        preview_vars = (
            self.var_pipe_init_t,
            self.var_L_evap,
            self.var_L_adiab,
            self.var_L_cond,
            self.var_width,
            self.var_height,
            self.var_r_corner,
            self.var_t_wall,
            self.var_t_wick,
            self.var_cfd_sharp_box,
            self.var_r_wall_out,
            self.var_r_wall_in,
            self.var_r_vapor,
            self.var_wall_k,
            self.var_k_wick_solid,
            self.var_porosity,
            self.var_fluid_k_const,
            self.var_include_axial,
            self.var_use_kl_curve,
            self.var_global_init_t,
            self.var_pipe_init_q,
            self.var_global_init_q,
        )
        for v in preview_vars:
            v.trace_add("write", lambda *_args: self._on_editor_changed())

    # ------------------------------------------------------------------
    # Theme Application
    # ------------------------------------------------------------------

    def apply_theme(self, theme_name: str) -> None:
        self.theme_name = "dark" if str(theme_name).lower() == "dark" else "light"
        if self.theme_name == "dark":
            self.theme.apply_dark_theme(self.style)
            colors = self.theme.dark
            self.btn_theme.configure(text=f"{ICON_SUN} Light")
        else:
            self.theme.apply_light_theme(self.style)
            colors = self.theme.light
            self.btn_theme.configure(text=f"{ICON_MOON} Dark")

        self.root.configure(bg=colors["widget_bg"])

        # Ensure extra styles exist even on older PyAEDT versions
        font_base = getattr(self.theme, "default_font", ("Segoe UI", 10))
        muted_fg = "#A0A4A8" if self.theme_name == "dark" else "#5A5A5A"
        accent_bg = "#FFB71B"
        accent_hover = "#E6A200"

        self.style.configure(
            "PyAEDT.Title.TLabel",
            background=colors["label_bg"],
            foreground=colors["label_fg"],
            font=(font_base[0], 12, "bold"),
        )
        self.style.configure(
            "PyAEDT.Muted.TLabel",
            background=colors["label_bg"],
            foreground=muted_fg,
            font=(font_base[0], 9),
        )
        self.style.configure(
            "PyAEDT.Preview.TLabel",
            background=colors["pane_bg"],
            foreground=colors["text"],
            font=("Consolas", 9),
            padding=(8, 6),
        )
        self.style.configure(
            "PyAEDT.ActionLaunch.TButton",
            background=accent_bg,
            foreground="black",
            borderwidth=0,
            relief="flat",
            focuscolor="none",
            font=(font_base[0], 10, "bold"),
            padding=(12, 5),
        )
        self.style.map(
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
        self.style.configure(
            "Treeview",
            background=colors["pane_bg"],
            fieldbackground=colors["pane_bg"],
            foreground=colors["text"],
            bordercolor=colors["button_border"],
            rowheight=23,
            font=font_base,
        )
        self.style.configure(
            "Treeview.Heading",
            background=colors["button_bg"],
            foreground=colors["text"],
            bordercolor=colors["button_border"],
            font=(font_base[0], 9, "bold"),
        )
        self.style.map(
            "Treeview",
            background=[("selected", colors["button_active_bg"])],
            foreground=[("selected", colors["text"])],
        )
        self.style.configure(
            "PyAEDT.Horizontal.TProgressbar",
            troughcolor=colors["pane_bg"],
            background=accent_bg,
            bordercolor=colors["tab_border"],
        )

        # Update raw tk.Text log console
        if hasattr(self, "txt_log"):
            self.txt_log.configure(
                bg=colors["pane_bg"],
                fg=colors["text"],
                insertbackground=colors["text"],
                selectbackground=colors["button_active_bg"],
                selectforeground=colors["text"],
            )

    def toggle_theme(self) -> None:
        self.apply_theme("dark" if self.theme_name == "light" else "light")

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self.root.grid_rowconfigure(1, weight=1)
        self.root.grid_columnconfigure(0, weight=1)

        # --- Top Bar ---
        top = ttk.Frame(self.root, style="PyAEDT.TFrame", padding=(10, 8, 10, 4))
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)

        ttk.Label(top, text="HP-Network Toolkit", style="PyAEDT.Title.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 12)
        )

        status_wrap = ttk.Frame(top, style="PyAEDT.TFrame")
        status_wrap.grid(row=0, column=1, sticky="w")
        ttk.Label(status_wrap, textvariable=self.var_aedt_status, style="PyAEDT.Muted.TLabel").pack(
            side="left", padx=(0, 12)
        )
        ttk.Label(status_wrap, textvariable=self.var_config_label, style="PyAEDT.Muted.TLabel").pack(
            side="left"
        )

        btns_top = ttk.Frame(top, style="PyAEDT.TFrame")
        btns_top.grid(row=0, column=2, sticky="e")

        self.btn_refresh = ttk.Button(
            btns_top,
            text="Refresh from AEDT",
            style="PyAEDT.TButton",
            command=self.refresh_from_aedt,
        )
        self.btn_refresh.pack(side="left", padx=3)

        self.btn_load = ttk.Button(
            btns_top, text="Load JSON", style="PyAEDT.TButton", command=self.load_json_dialog
        )
        self.btn_load.pack(side="left", padx=3)

        self.btn_save = ttk.Button(
            btns_top, text="Save JSON", style="PyAEDT.TButton", command=self.save_json_dialog
        )
        self.btn_save.pack(side="left", padx=3)

        self.btn_theme = ttk.Button(
            btns_top, text=f"{ICON_MOON} Dark", style="PyAEDT.TButton", command=self.toggle_theme, width=9
        )
        self.btn_theme.pack(side="left", padx=(3, 0))

        # --- Main Notebook ---
        self.notebook = ttk.Notebook(self.root)
        self.notebook.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)

        self.tab_pipes = ttk.Frame(self.notebook, style="PyAEDT.TFrame", padding=8)
        self.tab_solver = ttk.Frame(self.notebook, style="PyAEDT.TFrame", padding=12)
        self.tab_run = ttk.Frame(self.notebook, style="PyAEDT.TFrame", padding=8)

        self.notebook.add(self.tab_pipes, text="Pipes & Geometry")
        self.notebook.add(self.tab_solver, text="Solver & Output")
        self.notebook.add(self.tab_run, text="Run & Results")

        self._build_tab_pipes()
        self._build_tab_solver()
        self._build_tab_run()

        # --- Bottom Action Bar ---
        bottom = ttk.Frame(self.root, style="PyAEDT.TFrame", padding=(10, 6, 10, 10))
        bottom.grid(row=2, column=0, sticky="ew")
        bottom.grid_columnconfigure(0, weight=1)

        ttk.Label(bottom, textvariable=self.var_status, style="PyAEDT.Muted.TLabel").grid(
            row=0, column=0, sticky="w"
        )

        self.progress = ttk.Progressbar(
            bottom,
            mode="indeterminate",
            length=150,
            style="PyAEDT.Horizontal.TProgressbar",
        )
        self.progress.grid(row=0, column=1, padx=10)

        self.btn_build_only = ttk.Button(
            bottom,
            text="Build Only",
            style="PyAEDT.TButton",
            command=lambda: self.start_run(build_only=True, solve_only=False),
        )
        self.btn_build_only.grid(row=0, column=2, padx=(0, 6))

        self.btn_solve_only = ttk.Button(
            bottom,
            text="Solve Only",
            style="PyAEDT.TButton",
            command=lambda: self.start_run(build_only=False, solve_only=True),
        )
        self.btn_solve_only.grid(row=0, column=3, padx=(0, 6))

        self.btn_solve = ttk.Button(
            bottom,
            text="Build & Solve (Iterate)",
            style="PyAEDT.ActionLaunch.TButton",
            command=lambda: self.start_run(build_only=False, solve_only=False),
        )
        self.btn_solve.grid(row=0, column=4)

    # ------------------------------------------------------------------
    # Tab 1: Pipes & Geometry
    # ------------------------------------------------------------------

    def _build_tab_pipes(self) -> None:
        self.tab_pipes.grid_rowconfigure(1, weight=1)
        self.tab_pipes.grid_columnconfigure(0, weight=0, minsize=315)
        self.tab_pipes.grid_columnconfigure(1, weight=1)

        # Top global mode selector bar (one mode for the entire calculation)
        mode_bar = ttk.LabelFrame(
            self.tab_pipes, text="Calculation Mode (applies to all pipes)", style="PyAEDT.TLabelframe", padding=(8, 4)
        )
        mode_bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        mode_bar.grid_columnconfigure(3, weight=1)

        ttk.Radiobutton(
            mode_bar,
            text="Analytical 1D (Evap / Adiab / Cond)",
            value="analytical",
            variable=self.var_mode,
            style="PyAEDT.TRadiobutton",
            command=self._on_mode_changed,
        ).grid(row=0, column=0, sticky="w", padx=(0, 14))
        ttk.Radiobutton(
            mode_bar,
            text="2D Face-Based (Single Vapor Node)",
            value="2d",
            variable=self.var_mode,
            style="PyAEDT.TRadiobutton",
            command=self._on_mode_changed,
        ).grid(row=0, column=1, sticky="w", padx=(0, 14))
        ttk.Radiobutton(
            mode_bar,
            text="Empirical Curve dT(Q) (Evap / [Adiab] / Cond)",
            value="empirical",
            variable=self.var_mode,
            style="PyAEDT.TRadiobutton",
            command=self._on_mode_changed,
        ).grid(row=0, column=2, sticky="w", padx=(0, 14))

        self.frm_global_q0 = ttk.Frame(mode_bar, style="PyAEDT.TFrame")
        ttk.Label(self.frm_global_q0, text="Global Initial Q0 (W, blank=auto):", style="PyAEDT.TLabel").pack(
            side="left", padx=(0, 6)
        )
        ttk.Entry(self.frm_global_q0, textvariable=self.var_global_init_q, style="PyAEDT.TEntry", width=9).pack(
            side="left"
        )

        # Left column: Pipe List & Controls
        left = ttk.LabelFrame(
            self.tab_pipes, text="Heat Pipes", style="PyAEDT.TLabelframe", padding=6
        )
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        left.grid_rowconfigure(0, weight=1)
        left.grid_columnconfigure(0, weight=1)

        tree_frame = ttk.Frame(left, style="PyAEDT.TFrame")
        tree_frame.grid(row=0, column=0, sticky="nsew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        cols = ("on", "pipe", "preset", "shape", "ns")
        self.tree_pipes = ttk.Treeview(
            tree_frame, columns=cols, show="headings", selectmode="browse", height=16
        )
        self.tree_pipes.heading("on", text="On")
        self.tree_pipes.heading("pipe", text="Pipe")
        self.tree_pipes.heading("preset", text="Preset")
        self.tree_pipes.heading("shape", text="Type")
        self.tree_pipes.heading("ns", text="NS")

        self.tree_pipes.column("on", width=32, anchor="center", stretch=False)
        self.tree_pipes.column("pipe", width=68, anchor="w")
        self.tree_pipes.column("preset", width=102, anchor="w")
        self.tree_pipes.column("shape", width=64, anchor="center")
        self.tree_pipes.column("ns", width=48, anchor="center")

        sb_pipes = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree_pipes.yview)
        self.tree_pipes.configure(yscrollcommand=sb_pipes.set)
        self.tree_pipes.grid(row=0, column=0, sticky="nsew")
        sb_pipes.grid(row=0, column=1, sticky="ns")
        self.tree_pipes.bind("<<TreeviewSelect>>", self._on_pipe_selected)

        # Pipe list action buttons
        btn_row1 = ttk.Frame(left, style="PyAEDT.TFrame")
        btn_row1.grid(row=1, column=0, sticky="ew", pady=(6, 2))
        ttk.Button(btn_row1, text="+ Add", style="PyAEDT.TButton", command=self.add_pipe).pack(
            side="left", expand=True, fill="x", padx=(0, 2)
        )
        ttk.Button(btn_row1, text="Clone", style="PyAEDT.TButton", command=self.clone_pipe).pack(
            side="left", expand=True, fill="x", padx=2
        )
        ttk.Button(btn_row1, text="Delete", style="PyAEDT.Danger.TButton", command=self.delete_pipe).pack(
            side="left", expand=True, fill="x", padx=(2, 0)
        )

        btn_row2 = ttk.Frame(left, style="PyAEDT.TFrame")
        btn_row2.grid(row=2, column=0, sticky="ew", pady=(2, 2))
        ttk.Button(
            btn_row2, text="Enable / Disable", style="PyAEDT.TButton", command=self.toggle_pipe_enabled
        ).pack(side="left", expand=True, fill="x", padx=(0, 2))
        self.btn_autodetect = ttk.Button(
            btn_row2,
            text="Auto-detect NS",
            style="PyAEDT.TButton",
            command=self.autodetect_pipes_from_ns,
        )
        self.btn_autodetect.pack(side="left", expand=True, fill="x", padx=(2, 0))

        btn_row3 = ttk.Frame(left, style="PyAEDT.TFrame")
        btn_row3.grid(row=3, column=0, sticky="ew", pady=(2, 0))
        self.btn_split_bulk = ttk.Button(
            btn_row3,
            text="Split Bulk NS (Evap / Cond)...",
            style="PyAEDT.TButton",
            command=self.open_split_bulk_ns_dialog,
        )
        self.btn_split_bulk.pack(side="left", expand=True, fill="x")

        # Right column: Selected Pipe Editor + Live Preview
        right = ttk.Frame(self.tab_pipes, style="PyAEDT.TFrame")
        right.grid(row=1, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(2, weight=1)

        # --- Card 1: Pipe Identity, Preset & Named Selections ---
        grp_id = ttk.LabelFrame(
            right, text="Pipe Settings & Named Selections", style="PyAEDT.TLabelframe", padding=8
        )
        grp_id.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        for c in (1, 3, 5):
            grp_id.grid_columnconfigure(c, weight=1)

        ttk.Label(grp_id, text="Pipe Name:", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w", pady=2)
        name_box = ttk.Frame(grp_id, style="PyAEDT.TFrame")
        name_box.grid(row=0, column=1, sticky="ew", padx=(4, 10), pady=2)
        name_box.grid_columnconfigure(0, weight=1)
        ttk.Entry(name_box, textvariable=self.var_pipe_name, style="PyAEDT.TEntry", width=12).grid(
            row=0, column=0, sticky="ew"
        )
        ttk.Button(name_box, text="Rename", style="PyAEDT.TButton", command=self.rename_pipe).grid(
            row=0, column=1, padx=(4, 0)
        )

        ttk.Checkbutton(
            grp_id,
            text="Enabled",
            variable=self.var_pipe_enabled,
            style="PyAEDT.TCheckbutton",
            command=self._on_enabled_checkbox,
        ).grid(row=0, column=2, sticky="w", padx=(0, 8))

        ttk.Label(grp_id, text="Initial T (K):", style="PyAEDT.TLabel").grid(row=0, column=3, sticky="e")
        ttk.Entry(grp_id, textvariable=self.var_pipe_init_t, style="PyAEDT.TEntry", width=10).grid(
            row=0, column=4, columnspan=2, sticky="ew", padx=(4, 0), pady=2
        )

        # Preset row
        ttk.Label(grp_id, text="Preset:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        self.cb_preset = ttk.Combobox(
            grp_id, textvariable=self.var_pipe_preset, state="readonly", style="PyAEDT.TCombobox"
        )
        self.cb_preset.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(4, 8), pady=2)
        self.cb_preset.bind("<<ComboboxSelected>>", self._on_preset_changed)

        preset_btns = ttk.Frame(grp_id, style="PyAEDT.TFrame")
        preset_btns.grid(row=1, column=3, columnspan=3, sticky="e", pady=2)
        ttk.Button(
            preset_btns, text="Save to Preset", style="PyAEDT.TButton", command=self.save_to_preset
        ).pack(side="left", padx=(0, 4))
        ttk.Button(
            preset_btns, text="+ New Preset", style="PyAEDT.TButton", command=self.create_preset_dialog
        ).pack(side="left")

        # Named Selections row (swaps between 1D Evap/Adiab/Cond and 2D Active Faces)
        self.frm_ns_1d = ttk.Frame(grp_id, style="PyAEDT.TFrame")
        self.frm_ns_1d.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(4, 2))
        for col_i in (1, 3, 5):
            self.frm_ns_1d.grid_columnconfigure(col_i, weight=1)

        ttk.Label(self.frm_ns_1d, text="Evap NS:", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w")
        self.cb_ns_evap = ttk.Combobox(self.frm_ns_1d, textvariable=self.var_ns_evap, style="PyAEDT.TCombobox")
        self.cb_ns_evap.grid(row=0, column=1, sticky="ew", padx=(4, 8))

        ttk.Label(self.frm_ns_1d, text="Adiab NS:", style="PyAEDT.TLabel").grid(row=0, column=2, sticky="e")
        self.cb_ns_adiab = ttk.Combobox(self.frm_ns_1d, textvariable=self.var_ns_adiab, style="PyAEDT.TCombobox")
        self.cb_ns_adiab.grid(row=0, column=3, sticky="ew", padx=(4, 8))

        ttk.Label(self.frm_ns_1d, text="Cond NS:", style="PyAEDT.TLabel").grid(row=0, column=4, sticky="e")
        self.cb_ns_cond = ttk.Combobox(self.frm_ns_1d, textvariable=self.var_ns_cond, style="PyAEDT.TCombobox")
        self.cb_ns_cond.grid(row=0, column=5, sticky="ew", padx=(4, 0))

        self.frm_ns_2d = ttk.Frame(grp_id, style="PyAEDT.TFrame")
        self.frm_ns_2d.grid_columnconfigure(1, weight=1)
        ttk.Label(self.frm_ns_2d, text="Active Faces NS:", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w")
        self.cb_ns_faces = ttk.Combobox(self.frm_ns_2d, textvariable=self.var_ns_faces, style="PyAEDT.TCombobox")
        self.cb_ns_faces.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        ttk.Label(grp_id, textvariable=self.var_ns_hint, style="PyAEDT.Muted.TLabel").grid(
            row=3, column=0, columnspan=6, sticky="w", pady=(2, 0)
        )

        # --- Card 2A: Analytical Geometry & Materials ---
        self.grp_gm = ttk.LabelFrame(
            right, text="Cross-Section Geometry (mm) & Materials", style="PyAEDT.TLabelframe", padding=8
        )
        grp_gm = self.grp_gm
        grp_gm.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        grp_gm.grid_columnconfigure(0, weight=1)
        grp_gm.grid_columnconfigure(1, weight=1)

        # Left sub-panel: Geometry
        geo = ttk.Frame(grp_gm, style="PyAEDT.TFrame")
        geo.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        geo.grid_columnconfigure(1, weight=1)
        geo.grid_columnconfigure(3, weight=1)

        shape_row = ttk.Frame(geo, style="PyAEDT.TFrame")
        shape_row.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 4))
        ttk.Label(shape_row, text="Cross-section:", style="PyAEDT.TLabel").pack(side="left", padx=(0, 8))
        ttk.Radiobutton(
            shape_row,
            text="Rounded Rect (CFD Box)",
            value="rounded_rect",
            variable=self.var_shape,
            style="PyAEDT.TRadiobutton",
            command=self._on_shape_changed,
        ).pack(side="left", padx=(0, 8))
        ttk.Radiobutton(
            shape_row,
            text="Circular",
            value="circle",
            variable=self.var_shape,
            style="PyAEDT.TRadiobutton",
            command=self._on_shape_changed,
        ).pack(side="left")

        # Axial lengths (1D analytical only; disabled in 2D mode)
        ttk.Label(geo, text="L_evap:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        self.ent_L_evap = ttk.Entry(geo, textvariable=self.var_L_evap, style="PyAEDT.TEntry", width=11)
        self.ent_L_evap.grid(row=1, column=1, sticky="ew", padx=(4, 8), pady=2)
        ttk.Label(geo, text="L_adiab:", style="PyAEDT.TLabel").grid(row=1, column=2, sticky="w", pady=2)
        self.ent_L_adiab = ttk.Entry(geo, textvariable=self.var_L_adiab, style="PyAEDT.TEntry", width=11)
        self.ent_L_adiab.grid(row=1, column=3, sticky="ew", padx=(4, 0), pady=2)

        ttk.Label(geo, text="L_cond:", style="PyAEDT.TLabel").grid(row=2, column=0, sticky="w", pady=2)
        self.ent_L_cond = ttk.Entry(geo, textvariable=self.var_L_cond, style="PyAEDT.TEntry", width=11)
        self.ent_L_cond.grid(row=2, column=1, sticky="ew", padx=(4, 8), pady=2)

        # Dynamic shape container
        self.frm_rect_dims = ttk.Frame(geo, style="PyAEDT.TFrame")
        self.frm_rect_dims.grid_columnconfigure(1, weight=1)
        self.frm_rect_dims.grid_columnconfigure(3, weight=1)

        ttk.Label(self.frm_rect_dims, text="width:", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w", pady=2)
        self.ent_width = ttk.Entry(self.frm_rect_dims, textvariable=self.var_width, style="PyAEDT.TEntry", width=11)
        self.ent_width.grid(row=0, column=1, sticky="ew", padx=(4, 8), pady=2)
        ttk.Label(self.frm_rect_dims, text="height:", style="PyAEDT.TLabel").grid(row=0, column=2, sticky="w", pady=2)
        self.ent_height = ttk.Entry(self.frm_rect_dims, textvariable=self.var_height, style="PyAEDT.TEntry", width=11)
        self.ent_height.grid(row=0, column=3, sticky="ew", padx=(4, 0), pady=2)

        ttk.Label(self.frm_rect_dims, text="r_corner:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        self.ent_r_corner = ttk.Entry(self.frm_rect_dims, textvariable=self.var_r_corner, style="PyAEDT.TEntry", width=11)
        self.ent_r_corner.grid(row=1, column=1, sticky="ew", padx=(4, 8), pady=2)
        ttk.Label(self.frm_rect_dims, text="t_wall:", style="PyAEDT.TLabel").grid(row=1, column=2, sticky="w", pady=2)
        ttk.Entry(self.frm_rect_dims, textvariable=self.var_t_wall, style="PyAEDT.TEntry", width=11).grid(
            row=1, column=3, sticky="ew", padx=(4, 0), pady=2
        )

        ttk.Label(self.frm_rect_dims, text="t_wick:", style="PyAEDT.TLabel").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Entry(self.frm_rect_dims, textvariable=self.var_t_wick, style="PyAEDT.TEntry", width=11).grid(
            row=2, column=1, sticky="ew", padx=(4, 8), pady=2
        )
        self.chk_cfd_sharp_box = ttk.Checkbutton(
            self.frm_rect_dims,
            text="CFD sharp box",
            variable=self.var_cfd_sharp_box,
            style="PyAEDT.TCheckbutton",
        )
        self.chk_cfd_sharp_box.grid(row=2, column=2, columnspan=2, sticky="w", pady=2)

        self.frm_circ_dims = ttk.Frame(geo, style="PyAEDT.TFrame")
        self.frm_circ_dims.grid_columnconfigure(1, weight=1)
        self.frm_circ_dims.grid_columnconfigure(3, weight=1)

        ttk.Label(self.frm_circ_dims, text="r_wall_out:", style="PyAEDT.TLabel").grid(
            row=0, column=0, sticky="w", pady=2
        )
        ttk.Entry(self.frm_circ_dims, textvariable=self.var_r_wall_out, style="PyAEDT.TEntry", width=11).grid(
            row=0, column=1, sticky="ew", padx=(4, 8), pady=2
        )
        ttk.Label(self.frm_circ_dims, text="r_wall_in:", style="PyAEDT.TLabel").grid(
            row=0, column=2, sticky="w", pady=2
        )
        ttk.Entry(self.frm_circ_dims, textvariable=self.var_r_wall_in, style="PyAEDT.TEntry", width=11).grid(
            row=0, column=3, sticky="ew", padx=(4, 0), pady=2
        )

        ttk.Label(self.frm_circ_dims, text="r_vapor:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(self.frm_circ_dims, textvariable=self.var_r_vapor, style="PyAEDT.TEntry", width=11).grid(
            row=1, column=1, sticky="ew", padx=(4, 8), pady=2
        )

        self.frm_rect_dims.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 0))

        # Right sub-panel: Materials
        mat = ttk.Frame(grp_gm, style="PyAEDT.TFrame")
        mat.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        mat.grid_columnconfigure(1, weight=1)
        mat.grid_columnconfigure(3, weight=1)

        tpl_row = ttk.Frame(mat, style="PyAEDT.TFrame")
        tpl_row.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 4))
        tpl_row.grid_columnconfigure(0, weight=1)
        self.cb_mat_template = ttk.Combobox(
            tpl_row,
            textvariable=self.var_mat_template,
            values=list(MATERIAL_TEMPLATES.keys()),
            state="readonly",
            style="PyAEDT.TCombobox",
        )
        self.cb_mat_template.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ttk.Button(
            tpl_row, text="Apply Template", style="PyAEDT.TButton", command=self.apply_material_template
        ).grid(row=0, column=1)

        ttk.Label(mat, text="wall_k (W/mK):", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(mat, textvariable=self.var_wall_k, style="PyAEDT.TEntry", width=10).grid(
            row=1, column=1, sticky="ew", padx=(4, 8), pady=2
        )
        ttk.Label(mat, text="k_wick_solid:", style="PyAEDT.TLabel").grid(row=1, column=2, sticky="w", pady=2)
        ttk.Entry(mat, textvariable=self.var_k_wick_solid, style="PyAEDT.TEntry", width=10).grid(
            row=1, column=3, sticky="ew", padx=(4, 0), pady=2
        )

        ttk.Label(mat, text="porosity (0-1):", style="PyAEDT.TLabel").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Entry(mat, textvariable=self.var_porosity, style="PyAEDT.TEntry", width=10).grid(
            row=2, column=1, sticky="ew", padx=(4, 8), pady=2
        )
        ttk.Label(mat, text="fluid_k_const:", style="PyAEDT.TLabel").grid(row=2, column=2, sticky="w", pady=2)
        ttk.Entry(mat, textvariable=self.var_fluid_k_const, style="PyAEDT.TEntry", width=10).grid(
            row=2, column=3, sticky="ew", padx=(4, 0), pady=2
        )

        self.chk_include_axial = ttk.Checkbutton(
            mat,
            text="Include axial wall/wick conduction",
            variable=self.var_include_axial,
            style="PyAEDT.TCheckbutton",
        )
        self.chk_include_axial.grid(row=3, column=0, columnspan=4, sticky="w", pady=(4, 2))

        ttk.Checkbutton(
            mat,
            text="Use k_l(T) temperature curve",
            variable=self.var_use_kl_curve,
            style="PyAEDT.TCheckbutton",
        ).grid(row=4, column=0, columnspan=4, sticky="w", pady=2)

        ttk.Label(mat, textvariable=self.var_kl_curve_info, style="PyAEDT.Muted.TLabel").grid(
            row=5, column=0, columnspan=4, sticky="w"
        )

        # --- Card 2B: Empirical dT(Q) Curve Editor ---
        self.grp_emp = ttk.LabelFrame(
            right, text="Experimental Characteristic Curve dT(Q)  [Optional Adiabatic Split]", style="PyAEDT.TLabelframe", padding=8
        )
        self.grp_emp.grid_columnconfigure(0, weight=1)
        self.grp_emp.grid_columnconfigure(1, weight=1)

        # Left sub-panel: (Q, dT, dT_evap, R) table
        emp_tbl = ttk.Frame(self.grp_emp, style="PyAEDT.TFrame")
        emp_tbl.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        emp_tbl.grid_rowconfigure(0, weight=1)
        emp_tbl.grid_columnconfigure(0, weight=1)

        self.tree_curve = ttk.Treeview(
            emp_tbl, columns=("q", "dt", "dte", "r"), show="headings", selectmode="browse", height=6
        )
        self.tree_curve.heading("q", text="Q (W)")
        self.tree_curve.heading("dt", text="dT (K/°C)")
        self.tree_curve.heading("dte", text="dT_e (opt)")
        self.tree_curve.heading("r", text="R (K/W)")
        self.tree_curve.column("q", width=70, anchor="e")
        self.tree_curve.column("dt", width=78, anchor="e")
        self.tree_curve.column("dte", width=78, anchor="e")
        self.tree_curve.column("r", width=84, anchor="e")

        sb_curve = ttk.Scrollbar(emp_tbl, orient="vertical", command=self.tree_curve.yview)
        self.tree_curve.configure(yscrollcommand=sb_curve.set)
        self.tree_curve.grid(row=0, column=0, sticky="nsew")
        sb_curve.grid(row=0, column=1, sticky="ns")
        self.tree_curve.bind("<<TreeviewSelect>>", self._on_curve_point_selected)

        # Right sub-panel: point edit & import controls
        emp_ctrl = ttk.Frame(self.grp_emp, style="PyAEDT.TFrame")
        emp_ctrl.grid(row=0, column=1, sticky="nsew")
        emp_ctrl.grid_columnconfigure(1, weight=1)
        emp_ctrl.grid_columnconfigure(3, weight=1)
        emp_ctrl.grid_columnconfigure(5, weight=1)

        ttk.Label(emp_ctrl, text="Q (W):", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(emp_ctrl, textvariable=self.var_pt_q, style="PyAEDT.TEntry", width=7).grid(
            row=0, column=1, sticky="ew", padx=(4, 6), pady=2
        )
        ttk.Label(emp_ctrl, text="dT (K):", style="PyAEDT.TLabel").grid(row=0, column=2, sticky="w", pady=2)
        ttk.Entry(emp_ctrl, textvariable=self.var_pt_dt, style="PyAEDT.TEntry", width=7).grid(
            row=0, column=3, sticky="ew", padx=(4, 6), pady=2
        )
        ttk.Label(emp_ctrl, text="dT_e (opt):", style="PyAEDT.TLabel").grid(row=0, column=4, sticky="w", pady=2)
        ttk.Entry(emp_ctrl, textvariable=self.var_pt_dte, style="PyAEDT.TEntry", width=7).grid(
            row=0, column=5, sticky="ew", padx=(4, 0), pady=2
        )

        pt_btns = ttk.Frame(emp_ctrl, style="PyAEDT.TFrame")
        pt_btns.grid(row=1, column=0, columnspan=6, sticky="ew", pady=(6, 4))
        ttk.Button(
            pt_btns, text="+ Add / Update", style="PyAEDT.TButton", command=self.add_or_update_curve_point
        ).pack(side="left", expand=True, fill="x", padx=(0, 3))
        ttk.Button(
            pt_btns, text="Delete Point", style="PyAEDT.TButton", command=self.delete_selected_curve_point
        ).pack(side="left", expand=True, fill="x", padx=3)
        ttk.Button(
            pt_btns, text="Clear", style="PyAEDT.Danger.TButton", command=self.clear_curve_points
        ).pack(side="left", padx=(3, 0))

        imp_btns = ttk.Frame(emp_ctrl, style="PyAEDT.TFrame")
        imp_btns.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(2, 6))
        ttk.Button(
            imp_btns, text="Import CSV / TXT...", style="PyAEDT.TButton", command=self.import_curve_dialog
        ).pack(side="left", expand=True, fill="x", padx=(0, 3))
        ttk.Button(
            imp_btns, text="Paste (Excel)", style="PyAEDT.TButton", command=self.paste_curve_from_clipboard
        ).pack(side="left", expand=True, fill="x", padx=3)
        ttk.Button(
            imp_btns, text="Sample Curve", style="PyAEDT.TButton", command=self.load_sample_curve
        ).pack(side="left", padx=(3, 0))

        q0_row = ttk.Frame(emp_ctrl, style="PyAEDT.TFrame")
        q0_row.grid(row=3, column=0, columnspan=6, sticky="ew", pady=(2, 4))
        ttk.Label(q0_row, text="Pipe Initial Q0 (W, blank=auto):", style="PyAEDT.TLabel").pack(side="left")
        ttk.Entry(q0_row, textvariable=self.var_pipe_init_q, style="PyAEDT.TEntry", width=10).pack(
            side="left", padx=(6, 0)
        )

        ttk.Label(
            emp_ctrl,
            text=(
                "Anchored at (0, 0). Optional dT_e = T_evap - T_adiab sets adiabatic split (blank = CAD area).\n"
                "Supports 2- or 3-col CSV / TSV / Russian Excel (comma decimals)."
            ),
            style="PyAEDT.Muted.TLabel",
            justify="left",
        ).grid(row=4, column=0, columnspan=6, sticky="w", pady=(2, 0))

        # --- Card 3: Live Resistance Preview ---
        self.grp_prev = ttk.LabelFrame(
            right, text="Live Physics Preview (Zuo & Faghri / Guo et al.)", style="PyAEDT.TLabelframe", padding=6
        )
        self.grp_prev.grid(row=2, column=0, sticky="nsew")
        self.grp_prev.grid_rowconfigure(0, weight=1)
        self.grp_prev.grid_columnconfigure(0, weight=1)

        self.lbl_preview = ttk.Label(
            self.grp_prev,
            textvariable=self.var_preview_text,
            style="PyAEDT.Preview.TLabel",
            justify="left",
            anchor="nw",
        )
        self.lbl_preview.grid(row=0, column=0, sticky="nsew")

    # ------------------------------------------------------------------
    # Tab 2: Solver & Output
    # ------------------------------------------------------------------

    def _build_tab_solver(self) -> None:
        self.tab_solver.grid_columnconfigure(0, weight=1)
        self.tab_solver.grid_columnconfigure(1, weight=1)

        # AEDT Target & Naming
        grp_aedt = ttk.LabelFrame(
            self.tab_solver, text="AEDT Target & Naming", style="PyAEDT.TLabelframe", padding=10
        )
        grp_aedt.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 10))
        grp_aedt.grid_columnconfigure(1, weight=1)

        ttk.Label(grp_aedt, text="Icepak Setup:", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w", pady=4)
        self.cb_setup = ttk.Combobox(grp_aedt, textvariable=self.var_setup, style="PyAEDT.TCombobox")
        self.cb_setup.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=4)

        ttk.Label(grp_aedt, text="Project (blank = active):", style="PyAEDT.TLabel").grid(
            row=1, column=0, sticky="w", pady=4
        )
        ttk.Entry(grp_aedt, textvariable=self.var_project, style="PyAEDT.TEntry").grid(
            row=1, column=1, sticky="ew", padx=(8, 0), pady=4
        )

        ttk.Label(grp_aedt, text="Design (blank = active):", style="PyAEDT.TLabel").grid(
            row=2, column=0, sticky="w", pady=4
        )
        ttk.Entry(grp_aedt, textvariable=self.var_design, style="PyAEDT.TEntry").grid(
            row=2, column=1, sticky="ew", padx=(8, 0), pady=4
        )

        ttk.Label(grp_aedt, text="Global Initial Temp (K):", style="PyAEDT.TLabel").grid(
            row=3, column=0, sticky="w", pady=4
        )
        ttk.Entry(grp_aedt, textvariable=self.var_global_init_t, style="PyAEDT.TEntry").grid(
            row=3, column=1, sticky="ew", padx=(8, 0), pady=4
        )

        ttk.Label(grp_aedt, text="NS Pattern:", style="PyAEDT.TLabel").grid(row=4, column=0, sticky="w", pady=4)
        ttk.Entry(grp_aedt, textvariable=self.var_ns_pattern, style="PyAEDT.TEntry").grid(
            row=4, column=1, sticky="ew", padx=(8, 0), pady=4
        )
        ttk.Label(
            grp_aedt,
            text="Placeholders: {PIPE}, {pipe}, {SEC}, {sec} (e.g. NS_{SEC}_{PIPE})",
            style="PyAEDT.Muted.TLabel",
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=(2, 0))
        ttk.Checkbutton(
            grp_aedt,
            text="Auto-save AEDT project after run (off avoids .asol_priv locks)",
            variable=self.var_save_project,
            style="PyAEDT.TCheckbutton",
        ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(8, 0))

        # Convergence Settings
        grp_conv = ttk.LabelFrame(
            self.tab_solver, text="Coupled Iteration & Convergence", style="PyAEDT.TLabelframe", padding=10
        )
        grp_conv.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=(0, 10))
        grp_conv.grid_columnconfigure(1, weight=1)

        conv_fields = [
            ("Max Iterations:", self.var_n_max_iter),
            ("dT Tolerance (K):", self.var_dT_tol),
            ("dQ Tolerance (W):", self.var_dQ_tol),
            ("Relaxation (0 < alpha <= 1):", self.var_relaxation),
            ("Min Rebuild dT (K):", self.var_rebuild_dT_min),
        ]
        for idx, (label, var) in enumerate(conv_fields):
            ttk.Label(grp_conv, text=label, style="PyAEDT.TLabel").grid(row=idx, column=0, sticky="w", pady=4)
            ttk.Entry(grp_conv, textvariable=var, style="PyAEDT.TEntry").grid(
                row=idx, column=1, sticky="ew", padx=(8, 0), pady=4
            )

        ttk.Checkbutton(
            grp_conv,
            text="Preserve mesh & continue from previous solution",
            variable=self.var_continue_prev,
            style="PyAEDT.TCheckbutton",
            command=self._on_continue_prev_toggled,
        ).grid(row=len(conv_fields), column=0, columnspan=2, sticky="w", pady=(8, 2))

        ttk.Checkbutton(
            grp_conv,
            text="Frozen flow after iteration 1 (energy only on iter ≥ 2)",
            variable=self.var_frozen_flow,
            style="PyAEDT.TCheckbutton",
            command=self._on_frozen_flow_toggled,
        ).grid(row=len(conv_fields) + 1, column=0, columnspan=2, sticky="w", pady=(2, 0))

        # Output CSVs
        grp_out = ttk.LabelFrame(self.tab_solver, text="CSV Outputs", style="PyAEDT.TLabelframe", padding=10)
        grp_out.grid(row=1, column=0, columnspan=2, sticky="ew")
        grp_out.grid_columnconfigure(1, weight=1)

        ttk.Label(grp_out, text="Iteration Log CSV:", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(grp_out, textvariable=self.var_out_log, style="PyAEDT.TEntry").grid(
            row=0, column=1, sticky="ew", padx=(8, 0), pady=4
        )

        ttk.Label(grp_out, text="Pipes Summary CSV:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(grp_out, textvariable=self.var_out_summary, style="PyAEDT.TEntry").grid(
            row=1, column=1, sticky="ew", padx=(8, 0), pady=4
        )

    # ------------------------------------------------------------------
    # Tab 3: Run & Results
    # ------------------------------------------------------------------

    def _build_tab_run(self) -> None:
        self.tab_run.grid_rowconfigure(1, weight=1)
        self.tab_run.grid_rowconfigure(2, weight=1)
        self.tab_run.grid_columnconfigure(0, weight=1)

        # Ensemble summary banner
        banner = ttk.Frame(self.tab_run, style="PyAEDT.TFrame", padding=(4, 2, 4, 6))
        banner.grid(row=0, column=0, sticky="ew")
        ttk.Label(banner, textvariable=self.var_ensemble_summary, style="PyAEDT.TLabel").pack(side="left")

        # Results table
        grp_res = ttk.LabelFrame(self.tab_run, text="Per-Pipe Summary", style="PyAEDT.TLabelframe", padding=6)
        grp_res.grid(row=1, column=0, sticky="nsew", pady=(0, 6))
        grp_res.grid_rowconfigure(0, weight=1)
        grp_res.grid_columnconfigure(0, weight=1)

        res_cols = (
            "pipe",
            "shape",
            "conv",
            "T_evap",
            "T_adiab",
            "T_cond",
            "T_vapor",
            "Q_evap",
            "Q_adiab",
            "Q_cond",
            "R_eff",
            "k_eff",
        )
        headings = {
            "pipe": ("Pipe", 70),
            "shape": ("Shape", 88),
            "conv": ("Conv", 48),
            "T_evap": ("T_evap °C", 76),
            "T_adiab": ("T_adiab °C", 78),
            "T_cond": ("T_cond °C", 76),
            "T_vapor": ("T_vap °C", 74),
            "Q_evap": ("Q_evap W", 76),
            "Q_adiab": ("Q_adiab W", 78),
            "Q_cond": ("Q_cond W", 76),
            "R_eff": ("R_eff K/W", 80),
            "k_eff": ("k_eff", 68),
        }
        self.tree_results = ttk.Treeview(grp_res, columns=res_cols, show="headings", height=8)
        for col, (title, width) in headings.items():
            self.tree_results.heading(col, text=title)
            self.tree_results.column(col, width=width, anchor="center" if col != "pipe" else "w")
        self.tree_results.tag_configure("reverse", foreground="#CF222E")
        self.tree_results.tag_configure("dryout", foreground="#D97706")

        sb_res = ttk.Scrollbar(grp_res, orient="vertical", command=self.tree_results.yview)
        self.tree_results.configure(yscrollcommand=sb_res.set)
        self.tree_results.grid(row=0, column=0, sticky="nsew")
        sb_res.grid(row=0, column=1, sticky="ns")

        # Live log console
        grp_log = ttk.LabelFrame(self.tab_run, text="Live Execution Log", style="PyAEDT.TLabelframe", padding=6)
        grp_log.grid(row=2, column=0, sticky="nsew")
        grp_log.grid_rowconfigure(0, weight=1)
        grp_log.grid_columnconfigure(0, weight=1)

        self.txt_log = tk.Text(
            grp_log,
            height=12,
            wrap="word",
            font=("Consolas", 9),
            relief="flat",
            borderwidth=0,
            state="disabled",
        )
        sb_log = ttk.Scrollbar(grp_log, orient="vertical", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=sb_log.set)
        self.txt_log.grid(row=0, column=0, sticky="nsew")
        sb_log.grid(row=0, column=1, sticky="ns")

        log_bar = ttk.Frame(grp_log, style="PyAEDT.TFrame")
        log_bar.grid(row=1, column=0, columnspan=2, sticky="e", pady=(4, 0))
        ttk.Button(log_bar, text="Clear Log", style="PyAEDT.TButton", command=self.clear_log).pack(side="right")

    # ------------------------------------------------------------------
    # Config <-> UI Synchronization
    # ------------------------------------------------------------------

    def _effective_pipe_dict(self, hp_name: str) -> dict[str, Any]:
        """Return the merged (defaults + preset + pipe) config dict for UI display."""
        defaults = self.cfg.get("defaults") or {}
        presets = self.cfg.get("presets") or {}
        raw = (self.cfg.get("pipes") or {}).get(hp_name, {})
        merged = copy.deepcopy(defaults)
        preset_name = raw.get("preset")
        if preset_name and preset_name in presets:
            merged = hp._deep_merge(merged, presets[preset_name])
        merged = hp._deep_merge(merged, raw)
        return merged

    def _refresh_preset_combo_values(self) -> None:
        presets = sorted((self.cfg.get("presets") or {}).keys())
        self.cb_preset["values"] = [self.NO_PRESET_LABEL] + presets

    def _pipe_type_label(self, eff: dict[str, Any]) -> str:
        if self._active_mode == "empirical":
            pts = eff.get("dT_vs_Q") or []
            return f"{len(pts)} pts" if pts else "No pts"
        is_rect = _pipe_shape(eff.get("dims") or {}) == "rounded_rect"
        if self._active_mode == "2d":
            return "2D Flat" if is_rect else "2D Circ"
        return "Rect" if is_rect else "Circ"

    def _apply_mode_visibility(self) -> None:
        mode = self._active_mode
        if mode == "empirical":
            self.grp_gm.grid_forget()
            self.grp_emp.grid(row=1, column=0, sticky="ew", pady=(0, 6))
            self.frm_global_q0.grid(row=0, column=3, sticky="e")
            self.frm_ns_2d.grid_forget()
            self.frm_ns_1d.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(4, 2))
            self.cb_ns_adiab.configure(state="normal")
            self.btn_split_bulk.configure(text="Split Bulk NS (Evap / Adiab / Cond)...")
            self.grp_prev.configure(text="Live Physics Preview (Empirical dT(Q) Curve)")
        elif mode == "2d":
            self.grp_emp.grid_forget()
            self.grp_gm.grid(row=1, column=0, sticky="ew", pady=(0, 6))
            self.frm_global_q0.grid_forget()
            self.frm_ns_1d.grid_forget()
            self.frm_ns_2d.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(4, 2))
            for w in (
                self.ent_L_evap,
                self.ent_L_adiab,
                self.ent_L_cond,
                self.ent_width,
                self.ent_height,
                self.ent_r_corner,
                self.chk_cfd_sharp_box,
                self.chk_include_axial,
            ):
                w.configure(state="disabled")
            self.btn_split_bulk.configure(text="Split Bulk NS (2D Faces)...")
            self.grp_prev.configure(text="Live Physics Preview (2D Face-Based -> Single Vapor Node)")
        else:
            self.grp_emp.grid_forget()
            self.grp_gm.grid(row=1, column=0, sticky="ew", pady=(0, 6))
            self.frm_global_q0.grid_forget()
            self.frm_ns_2d.grid_forget()
            self.frm_ns_1d.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(4, 2))
            self.cb_ns_adiab.configure(state="normal")
            for w in (
                self.ent_L_evap,
                self.ent_L_adiab,
                self.ent_L_cond,
                self.ent_width,
                self.ent_height,
                self.ent_r_corner,
                self.chk_cfd_sharp_box,
                self.chk_include_axial,
            ):
                w.configure(state="normal")
            self.btn_split_bulk.configure(text="Split Bulk NS (Evap / Cond)...")
            self.grp_prev.configure(text="Live Physics Preview (Zuo & Faghri / Guo et al.)")
        if self._selected_pipe:
            self._update_ns_hint(self._selected_pipe)

    def _on_mode_changed(self) -> None:
        new_mode = self.var_mode.get()
        if new_mode == self._active_mode:
            return
        if self._selected_pipe and self._selected_pipe in (self.cfg.get("pipes") or {}):
            self._commit_current_pipe(refresh_tree=False)
        self._active_mode = new_mode
        self.cfg["mode"] = new_mode
        self._apply_mode_visibility()
        self._refresh_pipes_tree(select_name=self._selected_pipe, select_first=True)
        self.var_status.set(f"Calculation mode switched to '{new_mode}'.")

    def _refresh_pipes_tree(self, select_name: str | None = None, select_first: bool = False) -> None:
        prev_sel = select_name or self._selected_pipe
        for item in self.tree_pipes.get_children():
            self.tree_pipes.delete(item)

        pipes = self.cfg.get("pipes") or {}
        for hp_name, raw in pipes.items():
            eff = self._effective_pipe_dict(hp_name)
            enabled = bool(eff.get("enabled", True))
            on_str = "✓" if enabled else "—"
            preset_str = raw.get("preset") or "—"
            type_str = self._pipe_type_label(eff)
            ns = raw.get("named_selections") or {}
            ns_str = "Custom" if ns else "Auto"
            self.tree_pipes.insert("", "end", iid=hp_name, values=(on_str, hp_name, preset_str, type_str, ns_str))

        children = self.tree_pipes.get_children()
        target = None
        if prev_sel and prev_sel in children:
            target = prev_sel
        elif select_first and children:
            target = children[0]

        if target:
            self.tree_pipes.selection_set(target)
            self.tree_pipes.focus(target)
            self._load_pipe_into_editor(target)
        else:
            self._selected_pipe = None
            self.var_preview_text.set("No heat pipes configured. Click '+ Add' or 'Auto-detect NS'.")

    def _on_pipe_selected(self, _event=None) -> None:
        sel = self.tree_pipes.selection()
        if not sel:
            return
        new_name = sel[0]
        if new_name == self._selected_pipe:
            return
        if self._selected_pipe and self._selected_pipe in (self.cfg.get("pipes") or {}):
            self._commit_current_pipe(refresh_tree=False)
            self._update_tree_row(self._selected_pipe)
        self._load_pipe_into_editor(new_name)

    def _update_tree_row(self, hp_name: str) -> None:
        if not self.tree_pipes.exists(hp_name):
            return
        raw = (self.cfg.get("pipes") or {}).get(hp_name, {})
        eff = self._effective_pipe_dict(hp_name)
        on_str = "✓" if bool(eff.get("enabled", True)) else "—"
        preset_str = raw.get("preset") or "—"
        type_str = self._pipe_type_label(eff)
        ns_str = "Custom" if (raw.get("named_selections") or {}) else "Auto"
        self.tree_pipes.item(hp_name, values=(on_str, hp_name, preset_str, type_str, ns_str))

    def _load_pipe_into_editor(self, hp_name: str) -> None:
        self._loading_pipe = True
        try:
            self._selected_pipe = hp_name
            raw = (self.cfg.get("pipes") or {}).get(hp_name, {})
            eff = self._effective_pipe_dict(hp_name)
            dims = eff.get("dims") or {}
            mats = eff.get("materials") or {}
            ns = raw.get("named_selections") or {}

            self.var_pipe_name.set(hp_name)
            self.var_pipe_enabled.set(bool(eff.get("enabled", True)))
            preset = raw.get("preset")
            self.var_pipe_preset.set(preset if preset else self.NO_PRESET_LABEL)
            init_t = raw.get("initial_temperature")
            self.var_pipe_init_t.set("" if init_t is None else str(init_t))
            init_q = raw.get("initial_power")
            self.var_pipe_init_q.set("" if init_q is None else str(init_q))

            self.var_ns_evap.set(self._format_ns_value(ns.get("evap", "")))
            self.var_ns_adiab.set(self._format_ns_value(ns.get("adiab", "")))
            self.var_ns_cond.set(self._format_ns_value(ns.get("cond", "")))
            self.var_ns_faces.set(self._format_ns_value(ns.get("faces", "")))
            self._update_ns_hint(hp_name)

            shape = _pipe_shape(dims)
            self.var_shape.set(shape)
            self._show_shape_frame(shape)

            self.var_L_evap.set(_dim_to_mm_str(dims.get("L_evap", DEFAULT_ROUNDED_RECT_DIMS["L_evap"])))
            self.var_L_adiab.set(_dim_to_mm_str(dims.get("L_adiab", DEFAULT_ROUNDED_RECT_DIMS["L_adiab"])))
            self.var_L_cond.set(_dim_to_mm_str(dims.get("L_cond", DEFAULT_ROUNDED_RECT_DIMS["L_cond"])))

            self.var_width.set(_dim_to_mm_str(dims.get("width", DEFAULT_ROUNDED_RECT_DIMS["width"])))
            self.var_height.set(_dim_to_mm_str(dims.get("height", DEFAULT_ROUNDED_RECT_DIMS["height"])))
            rc_val = dims.get("r_corner", DEFAULT_ROUNDED_RECT_DIMS["r_corner"])
            self.var_r_corner.set("" if rc_val is None else _dim_to_mm_str(rc_val))
            self.var_t_wall.set(_dim_to_mm_str(dims.get("t_wall", DEFAULT_ROUNDED_RECT_DIMS["t_wall"])))
            self.var_t_wick.set(_dim_to_mm_str(dims.get("t_wick", DEFAULT_ROUNDED_RECT_DIMS["t_wick"])))
            self.var_cfd_sharp_box.set(bool(dims.get("cfd_sharp_box", True)))

            self.var_r_wall_out.set(_dim_to_mm_str(dims.get("r_wall_out", DEFAULT_CIRCULAR_DIMS["r_wall_out"])))
            self.var_r_wall_in.set(_dim_to_mm_str(dims.get("r_wall_in", DEFAULT_CIRCULAR_DIMS["r_wall_in"])))
            self.var_r_vapor.set(_dim_to_mm_str(dims.get("r_vapor", DEFAULT_CIRCULAR_DIMS["r_vapor"])))

            self.var_wall_k.set(str(mats.get("wall_k", 385.0)))
            self.var_k_wick_solid.set(str(mats.get("k_wick_solid", 385.0)))
            self.var_porosity.set(str(mats.get("porosity", 0.6)))
            self.var_fluid_k_const.set(str(mats.get("fluid_k_constant", 0.65)))
            if "include_axial" in eff:
                inc_ax_val = bool(eff["include_axial"])
            elif "include_axial_conduction" in eff:
                inc_ax_val = bool(eff["include_axial_conduction"])
            else:
                inc_ax_val = bool(eff.get("include_axial_adiabatic", True))
            self.var_include_axial.set(inc_ax_val)

            pts = mats.get("fluid_k_points")
            if pts:
                self._current_fluid_k_points = copy.deepcopy(pts)
                self.var_use_kl_curve.set(True)
            else:
                self._current_fluid_k_points = copy.deepcopy(
                    MATERIAL_TEMPLATES["Copper + Water (273-373 K)"]["fluid_k_points"]
                )
                self.var_use_kl_curve.set(False)
            self._update_kl_curve_info()

            raw_emp = eff.get("dT_vs_Q") or []
            parsed_emp: list[list[float]] = []
            for p in raw_emp:
                if len(p) >= 3 and p[2] is not None and str(p[2]).strip() != "":
                    parsed_emp.append([float(p[0]), float(p[1]), float(p[2])])
                else:
                    parsed_emp.append([float(p[0]), float(p[1])])
            self._current_dt_vs_q = sorted(parsed_emp, key=lambda x: x[0])
            self.var_pt_q.set("")
            self.var_pt_dt.set("")
            self.var_pt_dte.set("")
            self._refresh_curve_tree()
        finally:
            self._loading_pipe = False

        self.update_live_preview()

    def _update_ns_hint(self, hp_name: str) -> None:
        pat = self.var_ns_pattern.get().strip() or "NS_{SEC}_{PIPE}"
        try:
            if self._active_mode == "2d":
                pat_2d = str(self.cfg.get("ns_2d_pattern") or "NS_{PIPE}")
                f_auto = pat_2d.format(PIPE=hp_name, pipe=hp_name.lower())
                self.var_ns_hint.set(
                    f"2D mode: select all active heat-exchange faces (e.g. top + bottom). "
                    f"Blank auto-resolves -> {f_auto} (or comma-separated NS names)."
                )
                return
            e = pat.format(PIPE=hp_name, pipe=hp_name.lower(), SEC="EVAP", sec="evap")
            a = pat.format(PIPE=hp_name, pipe=hp_name.lower(), SEC="ADIAB", sec="adiab")
            c = pat.format(PIPE=hp_name, pipe=hp_name.lower(), SEC="COND", sec="cond")
            if self._active_mode == "empirical":
                self.var_ns_hint.set(
                    f"Empirical mode: Blank NS auto-resolves -> {e} / {a} (optional) / {c}"
                )
            else:
                self.var_ns_hint.set(f"Blank NS auto-resolves via pattern -> {e} / {a} (optional) / {c}")
        except Exception:
            self.var_ns_hint.set("Blank NS auto-resolves via ns_pattern.")

    def _update_kl_curve_info(self) -> None:
        if self.var_use_kl_curve.get() and self._current_fluid_k_points:
            pts = sorted(self._current_fluid_k_points)
            self.var_kl_curve_info.set(
                f"Curve active: {len(pts)} pts ({pts[0][0]:.0f}–{pts[-1][0]:.0f} K)"
            )
        else:
            self.var_kl_curve_info.set("Curve disabled (using constant fluid_k_const).")

    def _show_shape_frame(self, shape: str) -> None:
        if shape == "circle":
            self.frm_rect_dims.grid_forget()
            self.frm_circ_dims.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        else:
            self.frm_circ_dims.grid_forget()
            self.frm_rect_dims.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 0))

    def _on_shape_changed(self) -> None:
        shape = self.var_shape.get()
        self._show_shape_frame(shape)
        if not self._loading_pipe and self._selected_pipe:
            # If assigned preset has a different shape, detach preset to prevent key mixing
            preset_name = self.var_pipe_preset.get()
            presets = self.cfg.get("presets") or {}
            if preset_name in presets:
                p_shape = _pipe_shape((presets[preset_name] or {}).get("dims") or {})
                if p_shape != shape:
                    self.var_pipe_preset.set(self.NO_PRESET_LABEL)
            self._commit_current_pipe(refresh_tree=False)
            self._update_tree_row(self._selected_pipe)
            self.update_live_preview()

    def _on_enabled_checkbox(self) -> None:
        if not self._loading_pipe and self._selected_pipe:
            self._commit_current_pipe(refresh_tree=False)
            self._update_tree_row(self._selected_pipe)

    def _on_preset_changed(self, _event=None) -> None:
        if self._loading_pipe or not self._selected_pipe:
            return
        preset_name = self.var_pipe_preset.get()
        raw = self.cfg.setdefault("pipes", {}).setdefault(self._selected_pipe, {})
        if preset_name == self.NO_PRESET_LABEL:
            # Materialize current effective values directly onto pipe before removing preset
            self._commit_current_pipe(refresh_tree=False, detach_preset=True)
        else:
            raw["preset"] = preset_name
            if self._active_mode == "empirical":
                raw.pop("dT_vs_Q", None)
                raw.pop("initial_power", None)
            else:
                raw.pop("dims", None)
                raw.pop("materials", None)
                raw.pop("include_axial_adiabatic", None)
            self._load_pipe_into_editor(self._selected_pipe)
        self._update_tree_row(self._selected_pipe)

    # ------------------------------------------------------------------
    # Empirical dT(Q) Curve Table Operations
    # ------------------------------------------------------------------

    def _refresh_curve_tree(self) -> None:
        for item in self.tree_curve.get_children():
            self.tree_curve.delete(item)
        for idx, pt in enumerate(self._current_dt_vs_q):
            q, dt = pt[0], pt[1]
            dte_str = f"{pt[2]:.4g}" if len(pt) >= 3 and pt[2] is not None else "auto"
            r_val = dt / q if q > 0 else 0.0
            self.tree_curve.insert("", "end", iid=str(idx), values=(f"{q:.3g}", f"{dt:.4g}", dte_str, f"{r_val:.4f}"))

    def _on_curve_point_selected(self, _event=None) -> None:
        sel = self.tree_curve.selection()
        if not sel:
            return
        try:
            idx = int(sel[0])
            pt = self._current_dt_vs_q[idx]
            self.var_pt_q.set(f"{pt[0]:g}")
            self.var_pt_dt.set(f"{pt[1]:g}")
            self.var_pt_dte.set(f"{pt[2]:g}" if len(pt) >= 3 and pt[2] is not None else "")
        except Exception:
            pass

    def set_curve_points(self, points: list[list[float]], commit: bool = True) -> None:
        cleaned: list[list[float]] = []
        for entry in points:
            q = float(entry[0])
            dt = float(entry[1])
            dte: float | None = None
            if len(entry) >= 3 and entry[2] is not None and str(entry[2]).strip() != "":
                dte = float(entry[2])
            if abs(q) < 1e-12 and abs(dt) < 1e-12:
                continue
            if q <= 0.0 or dt <= 0.0:
                raise ValueError(f"Q and dT must be positive (got Q={q}, dT={dt}).")
            if dte is not None:
                if dte <= 0.0 or dte >= dt:
                    raise ValueError(f"dT_evap must satisfy 0 < dT_evap < dT (got Q={q}, dT={dt}, dT_e={dte}).")
                cleaned.append([q, dt, dte])
            else:
                cleaned.append([q, dt])
        cleaned.sort(key=lambda p: p[0])
        for a, b in zip(cleaned, cleaned[1:]):
            if abs(b[0] - a[0]) < 1e-9:
                raise ValueError(f"Duplicate Q={a[0]} W in dT(Q) table.")
        self._current_dt_vs_q = cleaned
        self._refresh_curve_tree()
        if commit and self._selected_pipe:
            self._commit_current_pipe(refresh_tree=True)
        self.update_live_preview()

    def add_or_update_curve_point(
        self,
        q_val: float | None = None,
        dt_val: float | None = None,
        dte_val: float | None = None,
    ) -> bool:
        try:
            q_str = str(q_val) if q_val is not None else self.var_pt_q.get().strip().replace(",", ".")
            dt_str = str(dt_val) if dt_val is not None else self.var_pt_dt.get().strip().replace(",", ".")
            dte_str = str(dte_val) if dte_val is not None else self.var_pt_dte.get().strip().replace(",", ".")
            q = float(q_str)
            dt = float(dt_str)
            if q <= 0.0 or dt <= 0.0:
                raise ValueError("Both Q (W) and dT (K/°C) must be strictly positive (> 0).")
            dte: float | None = None
            if dte_str and dte_str.lower() not in ("auto", "none", "-", "—"):
                dte = float(dte_str)
                if dte <= 0.0 or dte >= dt:
                    raise ValueError(f"dT_e must satisfy 0 < dT_e < dT ({dt:g} K).")
        except Exception as exc:
            self.var_status.set(f"Invalid point: {exc}")
            if self.show_dialogs:
                messagebox.showerror("Add / Update Point", str(exc), parent=self.root)
            return False

        new_row = [q, dt, dte] if dte is not None else [q, dt]
        updated = False
        new_pts = []
        for ex in self._current_dt_vs_q:
            if abs(ex[0] - q) < 1e-9:
                new_pts.append(new_row)
                updated = True
            else:
                new_pts.append(list(ex))
        if not updated:
            new_pts.append(new_row)
        self.set_curve_points(new_pts, commit=True)
        self.var_pt_q.set("")
        self.var_pt_dt.set("")
        self.var_pt_dte.set("")
        dte_note = f", dT_e={dte:g} K" if dte is not None else ""
        self.var_status.set(f"{'Updated' if updated else 'Added'} point ({q:g} W, {dt:g} K{dte_note}).")
        return True

    def delete_selected_curve_point(self) -> None:
        sel = self.tree_curve.selection()
        if not sel:
            return
        try:
            idx = int(sel[0])
            removed = self._current_dt_vs_q.pop(idx)
        except Exception:
            return
        self._refresh_curve_tree()
        if self._selected_pipe:
            self._commit_current_pipe(refresh_tree=True)
        self.update_live_preview()
        self.var_status.set(f"Deleted point ({removed[0]:g} W, {removed[1]:g} K).")

    def clear_curve_points(self) -> None:
        self._current_dt_vs_q = []
        self._refresh_curve_tree()
        if self._selected_pipe:
            self._commit_current_pipe(refresh_tree=True)
        self.update_live_preview()
        self.var_status.set("Cleared dT(Q) curve points.")

    def load_sample_curve(self) -> None:
        self.set_curve_points(copy.deepcopy(SAMPLE_EMPIRICAL_POINTS), commit=True)
        self.var_status.set(
            f"Loaded Thercon D=5mm L=300mm (150/50/100 mm) dT(Q) curve ({len(SAMPLE_EMPIRICAL_POINTS)} pts)."
        )

    def import_curve_file(self, path: str) -> int:
        raw_bytes = open(path, "rb").read()
        text = None
        for enc in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError(f"Could not decode file {path!r}")
        pts = hp.parse_dt_vs_q_text(text)
        self.set_curve_points(pts, commit=True)
        self.var_status.set(f"Imported {len(pts)} dT(Q) point(s) from {os.path.basename(path)}.")
        return len(pts)

    def import_curve_dialog(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Import dT(Q) Curve (CSV / TXT / TSV)",
            initialdir=os.path.dirname(self.config_path) or _SCRIPT_DIR,
            filetypes=[
                ("Table files", "*.csv *.txt *.tsv"),
                ("CSV files", "*.csv"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        try:
            self.import_curve_file(path)
        except Exception as exc:
            self.var_status.set(f"Import failed: {exc}")
            if self.show_dialogs:
                messagebox.showerror("Import dT(Q) Curve", f"Failed to import curve:\n{exc}", parent=self.root)

    def paste_curve_text(self, text: str) -> int:
        pts = hp.parse_dt_vs_q_text(text)
        self.set_curve_points(pts, commit=True)
        self.var_status.set(f"Pasted {len(pts)} dT(Q) point(s).")
        return len(pts)

    def paste_curve_from_clipboard(self) -> int:
        try:
            text = self.root.clipboard_get()
        except Exception as exc:
            msg = f"Clipboard is empty or unreadable: {exc}"
            self.var_status.set(msg)
            if self.show_dialogs:
                messagebox.showerror("Paste Curve", msg, parent=self.root)
            return 0
        try:
            return self.paste_curve_text(text)
        except Exception as exc:
            self.var_status.set(f"Paste failed: {exc}")
            if self.show_dialogs:
                messagebox.showerror("Paste Curve", f"Could not parse clipboard data:\n{exc}", parent=self.root)
            return 0

    def _on_editor_changed(self) -> None:
        if self._loading_pipe:
            return
        self._update_kl_curve_info()
        self.update_live_preview()

    def _collect_editor_dims_materials(self) -> tuple[dict[str, Any], dict[str, Any], bool]:
        """Collect dims, materials, include_axial from the current form fields."""
        shape = self.var_shape.get()
        dims: dict[str, Any] = {
            "L_evap": _mm_entry_to_dim(self.var_L_evap.get()),
            "L_adiab": _mm_entry_to_dim(self.var_L_adiab.get()) or "0mm",
            "L_cond": _mm_entry_to_dim(self.var_L_cond.get()),
        }
        if shape == "circle":
            dims["r_wall_out"] = _mm_entry_to_dim(self.var_r_wall_out.get())
            dims["r_wall_in"] = _mm_entry_to_dim(self.var_r_wall_in.get())
            dims["r_vapor"] = _mm_entry_to_dim(self.var_r_vapor.get())
        else:
            dims["width"] = _mm_entry_to_dim(self.var_width.get())
            dims["height"] = _mm_entry_to_dim(self.var_height.get())
            rc_str = _mm_entry_to_dim(self.var_r_corner.get())
            if rc_str:
                dims["r_corner"] = rc_str
            dims["t_wall"] = _mm_entry_to_dim(self.var_t_wall.get())
            dims["t_wick"] = _mm_entry_to_dim(self.var_t_wick.get())
            dims["cfd_sharp_box"] = bool(self.var_cfd_sharp_box.get())

        def _parse_float(s: str, default: float) -> float:
            try:
                return float(s.strip())
            except Exception:
                return default

        mats: dict[str, Any] = {
            "wall_k": _parse_float(self.var_wall_k.get(), 385.0),
            "k_wick_solid": _parse_float(self.var_k_wick_solid.get(), 385.0),
            "porosity": _parse_float(self.var_porosity.get(), 0.6),
            "fluid_k_constant": _parse_float(self.var_fluid_k_const.get(), 0.65),
        }
        if self.var_use_kl_curve.get() and self._current_fluid_k_points:
            mats["fluid_k_points"] = copy.deepcopy(self._current_fluid_k_points)

        return dims, mats, bool(self.var_include_axial.get())

    def _commit_current_pipe(self, refresh_tree: bool = False, detach_preset: bool = False) -> None:
        if not self._selected_pipe:
            return
        pipes = self.cfg.setdefault("pipes", {})
        if self._selected_pipe not in pipes:
            return

        prev_raw = copy.deepcopy(pipes[self._selected_pipe])
        presets = self.cfg.get("presets") or {}
        preset_name = None if detach_preset else self.var_pipe_preset.get()
        if preset_name == self.NO_PRESET_LABEL or preset_name not in presets:
            preset_name = None

        entry: dict[str, Any] = {"enabled": bool(self.var_pipe_enabled.get())}

        init_t_str = self.var_pipe_init_t.get().strip()
        if init_t_str:
            try:
                entry["initial_temperature"] = float(init_t_str)
            except ValueError:
                entry["initial_temperature"] = init_t_str

        ns: dict[str, Any] = {}
        for key, var in (
            ("evap", self.var_ns_evap),
            ("adiab", self.var_ns_adiab),
            ("cond", self.var_ns_cond),
            ("faces", self.var_ns_faces),
        ):
            parsed_ns = self._parse_ns_value(var.get())
            if parsed_ns:
                ns[key] = parsed_ns
        if ns:
            entry["named_selections"] = ns

        if self._active_mode == "empirical":
            # Preserve analytical keys when switching back later
            for keep_k in ("dims", "materials", "include_axial_adiabatic"):
                if keep_k in prev_raw:
                    entry[keep_k] = prev_raw[keep_k]

            init_q_str = self.var_pipe_init_q.get().strip().replace(",", ".")
            if init_q_str:
                try:
                    entry["initial_power"] = float(init_q_str)
                except ValueError:
                    entry["initial_power"] = init_q_str

            pts = copy.deepcopy(self._current_dt_vs_q)
            if preset_name is not None:
                entry["preset"] = preset_name
                base_pts = (presets[preset_name] or {}).get("dT_vs_Q") or []
                if pts != base_pts:
                    entry["dT_vs_Q"] = pts
            else:
                if pts:
                    entry["dT_vs_Q"] = pts
        else:
            # Preserve empirical keys when switching back later
            for keep_k in ("dT_vs_Q", "initial_power"):
                if keep_k in prev_raw:
                    entry[keep_k] = prev_raw[keep_k]

            dims, mats, inc_ax = self._collect_editor_dims_materials()
            # Detach preset automatically if shape mismatches an analytical preset's shape
            if preset_name is not None:
                p_dims = (presets[preset_name] or {}).get("dims")
                if p_dims and _pipe_shape(p_dims) != _pipe_shape(dims):
                    preset_name = None
                    self.var_pipe_preset.set(self.NO_PRESET_LABEL)

            if preset_name is not None:
                entry["preset"] = preset_name
                base = presets[preset_name]
                base_dims = base.get("dims") or {}
                diff_dims = {k: v for k, v in dims.items() if base_dims.get(k) != v}
                if diff_dims:
                    entry["dims"] = diff_dims

                base_mats = base.get("materials") or {}
                diff_mats = {}
                for k, v in mats.items():
                    if base_mats.get(k) != v:
                        diff_mats[k] = v
                if "fluid_k_points" in base_mats and "fluid_k_points" not in mats:
                    diff_mats["fluid_k_points"] = None
                if diff_mats:
                    entry["materials"] = diff_mats

                if bool(base.get("include_axial_adiabatic", True)) != inc_ax:
                    entry["include_axial_adiabatic"] = inc_ax
            else:
                entry["include_axial_adiabatic"] = inc_ax
                entry["dims"] = dims
                entry["materials"] = mats

        pipes[self._selected_pipe] = entry
        if refresh_tree:
            self._update_tree_row(self._selected_pipe)

    def _load_solver_fields_from_cfg(self) -> None:
        self._loading_pipe = True
        try:
            try:
                mode = hp.get_calc_mode(self.cfg)
            except Exception:
                mode = "analytical"
            self._active_mode = mode
            self.var_mode.set(mode)
            init_q = self.cfg.get("initial_power")
            self.var_global_init_q.set("" if init_q is None else str(init_q))

            self.var_setup.set(str(self.cfg.get("setup") or "Setup1"))
            self.var_project.set(str(self.cfg.get("project") or ""))
            self.var_design.set(str(self.cfg.get("design") or ""))
            self.var_global_init_t.set(str(self.cfg.get("initial_temperature", 350.0)))
            self.var_ns_pattern.set(str(self.cfg.get("ns_pattern", "NS_{SEC}_{PIPE}")))

            conv = self.cfg.get("convergence") or {}
            self.var_n_max_iter.set(str(conv.get("n_max_iter", 15)))
            self.var_dT_tol.set(str(conv.get("dT_tol", 0.5)))
            self.var_dQ_tol.set(str(conv.get("dQ_tol", 1.0)))
            self.var_relaxation.set(str(conv.get("relaxation", 1.0)))
            self.var_rebuild_dT_min.set(str(conv.get("rebuild_dT_min", 0.05)))
            frozen = bool(conv.get("frozen_flow", self.cfg.get("frozen_flow", True)))
            cont = bool(conv.get("continue_from_previous", self.cfg.get("continue_from_previous", True))) or frozen
            self.var_continue_prev.set(cont)
            self.var_frozen_flow.set(frozen)

            out = self.cfg.get("output") or {}
            self.var_out_log.set(str(out.get("log", "results/iter_log.csv")))
            self.var_out_summary.set(str(out.get("summary", "results/pipes_summary.csv")))
            self.var_save_project.set(bool(self.cfg.get("save_project", False)))
        finally:
            self._loading_pipe = False

    def _commit_solver_fields_to_cfg(self) -> None:
        self.cfg["mode"] = self._active_mode
        gq_str = self.var_global_init_q.get().strip().replace(",", ".")
        if gq_str:
            try:
                self.cfg["initial_power"] = float(gq_str)
            except ValueError:
                self.cfg["initial_power"] = gq_str
        else:
            self.cfg["initial_power"] = None

        proj = self.var_project.get().strip()
        des = self.var_design.get().strip()
        self.cfg["project"] = proj if proj else None
        self.cfg["design"] = des if des else None
        self.cfg["setup"] = self.var_setup.get().strip() or "Setup1"
        self.cfg["ns_pattern"] = self.var_ns_pattern.get().strip() or "NS_{SEC}_{PIPE}"
        try:
            self.cfg["initial_temperature"] = float(self.var_global_init_t.get().strip())
        except ValueError:
            self.cfg["initial_temperature"] = self.var_global_init_t.get().strip() or 350.0

        conv = self.cfg.setdefault("convergence", {})
        conv["n_max_iter"] = int(float(self.var_n_max_iter.get().strip() or 15))
        conv["dT_tol"] = float(self.var_dT_tol.get().strip() or 0.5)
        conv["dQ_tol"] = float(self.var_dQ_tol.get().strip() or 1.0)
        conv["relaxation"] = float(self.var_relaxation.get().strip() or 1.0)
        conv["rebuild_dT_min"] = float(self.var_rebuild_dT_min.get().strip() or 0.05)
        frozen = bool(self.var_frozen_flow.get())
        cont = bool(self.var_continue_prev.get()) or frozen
        conv["continue_from_previous"] = cont
        conv["frozen_flow"] = frozen

        out = self.cfg.setdefault("output", {})
        out["log"] = self.var_out_log.get().strip() or "results/iter_log.csv"
        out["summary"] = self.var_out_summary.get().strip() or "results/pipes_summary.csv"
        self.cfg["save_project"] = bool(self.var_save_project.get())

    def sync_all_to_cfg(self) -> dict[str, Any]:
        """Commit both the active pipe editor and solver settings into ``self.cfg``."""
        self._commit_current_pipe(refresh_tree=True)
        self._commit_solver_fields_to_cfg()
        return self.cfg

    # ------------------------------------------------------------------
    # Live Resistance Preview
    # ------------------------------------------------------------------

    def update_live_preview(self) -> None:
        if not self._selected_pipe:
            self.var_preview_text.set("No pipe selected.")
            return
        if self._active_mode == "empirical":
            if not self._current_dt_vs_q:
                self.var_preview_text.set(
                    f"Pipe: {self._selected_pipe}   Mode: empirical (Evap / [Adiab] / Cond)\n"
                    "No dT(Q) points configured yet. Add points, click 'Sample Curve', 'Paste (Excel)', or 'Import CSV'."
                )
                return
            try:
                pq_str = self.var_pipe_init_q.get().strip().replace(",", ".")
                gq_str = self.var_global_init_q.get().strip().replace(",", ".")
                q0_raw = pq_str or gq_str or None
                temp_cfg = {
                    "mode": "empirical",
                    "initial_power": float(gq_str) if gq_str else None,
                    "pipes": {
                        self._selected_pipe: {
                            "enabled": True,
                            "dT_vs_Q": copy.deepcopy(self._current_dt_vs_q),
                            "initial_power": float(q0_raw) if q0_raw else None,
                        }
                    },
                }
                active, _ = hp.normalize_pipe_configs(temp_cfg)
                curve = hp.EmpiricalHeatPipeCurve(active[self._selected_pipe])
                s = curve.summary(curve.initial_power)
                mono_note = "" if curve.strictly_increasing_dt else "   [warn: dT not strictly increasing]"
                samples = sorted({curve.q_min, curve.initial_power, curve.q_max})
                sample_str = "   |   ".join(
                    f"Q={q:.1f}W -> dT={curve.delta_t(q):.2f}K, R={_fmt_sci(curve.r_total(q))} K/W"
                    for q in samples
                )
                if s["has_evap_split"]:
                    ef = s["evap_fraction"]
                    split_line = (
                        f"Adiabatic split at Q0: dT_evap = {s['dT_evap_eval']:.2f} K ({ef * 100:.0f}%), "
                        f"dT_cond = {s['dT_cond_eval']:.2f} K ({(1.0 - ef) * 100:.0f}%)   |   "
                        "Optional Adiab NS connects to Core (T_adiab ≈ T_core)."
                    )
                else:
                    split_line = (
                        "Note: R_evap / R_cond split automatically by CAD areas; "
                        "optional Adiab NS connects to Core (T_adiab ≈ T_core)."
                    )
                lines = [
                    f"Pipe: {self._selected_pipe}   Mode: empirical (Evap <-> Core <-> Cond + opt. Adiab)   "
                    f"Points: {s['n_points']}{mono_note}",
                    f"Power range: Q = {s['Q_min']:.2f} .. {s['Q_max']:.2f} W   |   "
                    f"R_tot range: {_fmt_sci(s['R_min'])} .. {_fmt_sci(s['R_max'])} K/W",
                    f"Initial Q0 = {s['Q_eval']:.2f} W   ->   dT(Q0) = {s['dT_eval']:.3f} K   |   "
                    f"R_tot(Q0) = {_fmt_sci(s['R_tot'])} K/W",
                    f"Curve check: {sample_str}",
                    split_line,
                ]
                self.var_preview_text.set("\n".join(lines))
            except Exception as exc:
                self.var_preview_text.set(f"[Invalid empirical curve] {exc}")
            return

        if self._active_mode == "2d":
            try:
                dims, mats, _ = self._collect_editor_dims_materials()
                t_str = self.var_pipe_init_t.get().strip() or self.var_global_init_t.get().strip() or "350"
                t_eval = hp.to_kelvin(t_str)
                res_2d = hp.HeatPipe2DResistance({"dims": dims, "materials": mats})
                s = res_2d.summary(t_eval)
                lines = [
                    f"Pipe: {self._selected_pipe}   Mode: 2D Face-Based ({s['shape']})   "
                    f"T_eval: {s['T_eval']:.1f} K ({s['T_eval'] - 273.15:.1f} °C)",
                    f"k_w = {s['k_wall']:.1f} W/mK   |   k_l = {s['k_liquid']:.4f} W/mK   |   "
                    f"k_eff (Zuo Eq.21) = {s['k_eff']:.4f} W/mK",
                    f"t_wall_eff = {s['t_wall_eff'] * 1e3:.3f} mm   |   t_wick_eff = {s['t_wick_eff'] * 1e3:.3f} mm",
                    f"r''_wall = {s['r_spec_wall'] * 1e4:.4f} cm²·K/W   |   "
                    f"r''_wick = {s['r_spec_wick'] * 1e4:.4f} cm²·K/W   |   "
                    f"r''_tot = {s['r_spec_total'] * 1e4:.4f} cm²·K/W",
                    "Per-face branch: R_i = r''_tot / A_i -> single Vapor node (Evap/Cond detected automatically).",
                ]
                self.var_preview_text.set("\n".join(lines))
            except Exception as exc:
                self.var_preview_text.set(f"[Invalid 2D parameters] {exc}")
            return

        try:
            dims, mats, inc_ax = self._collect_editor_dims_materials()
            t_str = self.var_pipe_init_t.get().strip() or self.var_global_init_t.get().strip() or "350"
            t_eval = hp.to_kelvin(t_str)
            temp_cfg = {
                "mode": "analytical",
                "initial_temperature": t_eval,
                "pipes": {
                    self._selected_pipe: {
                        "enabled": True,
                        "initial_temperature": t_eval,
                        "include_axial_adiabatic": inc_ax,
                        "dims": dims,
                        "materials": mats,
                    }
                },
            }
            active, _ = hp.normalize_pipe_configs(temp_cfg)
            pcfg = active[self._selected_pipe]
            res = hp.HeatPipeResistance(pcfg)
            s = res.summary(t_eval)
            p_ratio = (s["P_real"] / s["P_cad"]) if s["P_cad"] > 0 else 1.0
            r_adiab_str = f"{_fmt_sci(s['R_adiab'])} K/W" if s["R_adiab"] is not None else "— (2-sec)"
            r_wax_str = f"{_fmt_sci(s['R_wall_ax'])} K/W" if s["R_wall_ax"] is not None else "off"
            r_kax_str = f"{_fmt_sci(s['R_wick_ax'])} K/W" if s["R_wick_ax"] is not None else "off"
            lines = [
                f"Pipe: {self._selected_pipe}   Shape: {s['shape']}   "
                f"L = {res.L_evap * 1e3:.1f} / {res.L_adiab * 1e3:.1f} / {res.L_cond * 1e3:.1f} mm   "
                f"T_eval: {s['T_eval']:.1f} K ({s['T_eval'] - 273.15:.1f} °C)",
                f"k_l = {s['k_liquid']:.4f} W/mK   |   k_eff (Zuo Eq.21) = {s['k_eff']:.4f} W/mK",
                f"R_evap  = {_fmt_sci(s['R_evap'])} K/W   |   R_adiab = {r_adiab_str}   |   "
                f"R_cond = {_fmt_sci(s['R_cond'])} K/W",
                f"R_wall_ax = {r_wax_str}   |   R_wick_ax = {r_kax_str}   |   Vapor: single node",
                f"P_real / P_cad = {s['P_real'] * 1e3:.2f} / {s['P_cad'] * 1e3:.2f} mm ({p_ratio:.3f})   |   "
                f"A_wall = {s['A_wall'] * 1e6:.2f} mm²   A_wick = {s['A_wick'] * 1e6:.2f} mm²",
            ]
            self.var_preview_text.set("\n".join(lines))
        except Exception as exc:
            self.var_preview_text.set(f"[Invalid parameters] {exc}")

    # ------------------------------------------------------------------
    # Pipe & Preset Operations
    # ------------------------------------------------------------------

    def _next_pipe_name(self, base: str = "HP") -> str:
        existing = set((self.cfg.get("pipes") or {}).keys())
        idx = 1
        while f"{base}{idx}" in existing:
            idx += 1
        return f"{base}{idx}"

    def _default_new_pipe_entry(self) -> dict[str, Any]:
        presets = self.cfg.get("presets") or {}
        if self._active_mode == "empirical":
            emp_preset = next((k for k, v in presets.items() if (v or {}).get("dT_vs_Q")), None)
            if emp_preset:
                return {"preset": emp_preset, "enabled": True}
            return {"enabled": True, "dT_vs_Q": copy.deepcopy(SAMPLE_EMPIRICAL_POINTS)}
        ana_preset = next((k for k, v in presets.items() if (v or {}).get("dims")), None)
        if ana_preset:
            return {"preset": ana_preset, "enabled": True}
        return {
            "enabled": True,
            "include_axial_adiabatic": True,
            "dims": copy.deepcopy(DEFAULT_ROUNDED_RECT_DIMS),
            "materials": copy.deepcopy(MATERIAL_TEMPLATES["Copper + Water (273-373 K)"]),
        }

    def add_pipe(self) -> None:
        self._commit_current_pipe(refresh_tree=True)
        name = self._next_pipe_name("HP")
        self.cfg.setdefault("pipes", {})[name] = self._default_new_pipe_entry()
        self._refresh_pipes_tree(select_name=name)
        self.var_status.set(f"Added pipe '{name}'.")

    def clone_pipe(self) -> None:
        if not self._selected_pipe:
            return
        self._commit_current_pipe(refresh_tree=True)
        src = copy.deepcopy(self.cfg["pipes"][self._selected_pipe])
        src.pop("named_selections", None)
        name = self._next_pipe_name("HP")
        self.cfg["pipes"][name] = src
        self._refresh_pipes_tree(select_name=name)
        self.var_status.set(f"Cloned '{self._selected_pipe}' -> '{name}'.")

    def delete_pipe(self) -> None:
        if not self._selected_pipe:
            return
        target = self._selected_pipe
        pipes = self.cfg.get("pipes") or {}
        if target in pipes:
            del pipes[target]
        self._selected_pipe = None
        self._refresh_pipes_tree(select_first=True)
        self.var_status.set(f"Deleted pipe '{target}'.")

    def rename_pipe(self, new_name: str | None = None) -> None:
        if not self._selected_pipe:
            return
        old_name = self._selected_pipe
        target = (new_name if new_name is not None else self.var_pipe_name.get()).strip()
        if not target or target == old_name:
            return
        pipes = self.cfg.get("pipes") or {}
        if target in pipes:
            if self.show_dialogs:
                messagebox.showerror("Rename Pipe", f"Pipe '{target}' already exists.", parent=self.root)
            self.var_pipe_name.set(old_name)
            return
        self._commit_current_pipe(refresh_tree=False)
        reordered = {}
        for k, v in pipes.items():
            reordered[target if k == old_name else k] = v
        self.cfg["pipes"] = reordered
        self._selected_pipe = target
        self._refresh_pipes_tree(select_name=target)
        self.var_status.set(f"Renamed '{old_name}' -> '{target}'.")

    def toggle_pipe_enabled(self) -> None:
        if not self._selected_pipe:
            return
        self.var_pipe_enabled.set(not self.var_pipe_enabled.get())
        self._commit_current_pipe(refresh_tree=True)

    def apply_material_template(self, template_name: str | None = None) -> None:
        key = template_name or self.var_mat_template.get()
        tpl = MATERIAL_TEMPLATES.get(key)
        if not tpl:
            return
        self._loading_pipe = True
        try:
            self.var_wall_k.set(str(tpl["wall_k"]))
            self.var_k_wick_solid.set(str(tpl["k_wick_solid"]))
            self.var_porosity.set(str(tpl["porosity"]))
            self.var_fluid_k_const.set(str(tpl["fluid_k_constant"]))
            self._current_fluid_k_points = copy.deepcopy(tpl["fluid_k_points"])
            self.var_use_kl_curve.set(True)
            self._update_kl_curve_info()
        finally:
            self._loading_pipe = False
        self._commit_current_pipe(refresh_tree=True)
        self.update_live_preview()
        self.var_status.set(f"Applied material template '{key}'.")

    def save_to_preset(self, preset_name: str | None = None) -> None:
        if not self._selected_pipe:
            return
        target = preset_name or self.var_pipe_preset.get()
        if not target or target == self.NO_PRESET_LABEL:
            self.create_preset_dialog()
            return
        presets = self.cfg.setdefault("presets", {})
        if self._active_mode == "empirical":
            existing = copy.deepcopy(presets.get(target) or {})
            existing["dT_vs_Q"] = copy.deepcopy(self._current_dt_vs_q)
            presets[target] = existing
            msg = f"Saved dT(Q) curve ({len(self._current_dt_vs_q)} pts) to preset '{target}'."
        else:
            dims, mats, inc_ax = self._collect_editor_dims_materials()
            existing = copy.deepcopy(presets.get(target) or {})
            existing["include_axial_adiabatic"] = inc_ax
            existing["dims"] = copy.deepcopy(dims)
            existing["materials"] = copy.deepcopy(mats)
            presets[target] = existing
            msg = f"Saved geometry & materials to preset '{target}'."
        self._refresh_preset_combo_values()
        self.var_pipe_preset.set(target)
        self._commit_current_pipe(refresh_tree=True)
        self.var_status.set(msg)

    def create_preset_dialog(self, preset_name: str | None = None) -> None:
        if not self._selected_pipe:
            return
        name = preset_name
        if name is None:
            name = simpledialog.askstring(
                "New Preset", "Enter new preset name (e.g. cu_water_flat_15x4):", parent=self.root
            )
        if not name or not name.strip():
            return
        self.save_to_preset(preset_name=name.strip())

    def autodetect_pipes_from_ns(self) -> int:
        """Discover heat pipes from the fetched AEDT Named Selections using ``ns_pattern``."""
        if not self.aedt_ns:
            msg = "No Named Selections loaded from AEDT. Click 'Refresh from AEDT' first."
            self.var_status.set(msg)
            if self.show_dialogs:
                messagebox.showinfo("Auto-detect from NS", msg, parent=self.root)
            return 0

        self._commit_current_pipe(refresh_tree=False)
        pattern = self.var_ns_pattern.get().strip() or "NS_{SEC}_{PIPE}"
        discovered = hp.discover_pipes_from_named_selections(self.aedt_ns, ns_pattern=pattern)
        if not discovered:
            msg = f"No complete (evap + cond) pipes matched pattern '{pattern}'."
            self.var_status.set(msg)
            if self.show_dialogs:
                messagebox.showinfo("Auto-detect from NS", msg, parent=self.root)
            return 0

        pipes = self.cfg.setdefault("pipes", {})

        added = 0
        updated = 0
        for hp_name, sec_map in discovered.items():
            if hp_name in pipes:
                pipes[hp_name]["enabled"] = True
                pipes[hp_name]["named_selections"] = dict(sec_map)
                updated += 1
            else:
                entry = self._default_new_pipe_entry()
                entry["named_selections"] = dict(sec_map)
                pipes[hp_name] = entry
                added += 1

        first_found = next(iter(discovered.keys()))
        self._refresh_pipes_tree(select_name=first_found)
        self.var_status.set(f"Auto-detected {len(discovered)} pipe(s): {added} added, {updated} updated.")
        return len(discovered)

    @staticmethod
    def _format_ns_value(val: Any) -> str:
        if isinstance(val, list):
            if all(isinstance(x, int) for x in val):
                return "[" + ", ".join(str(int(x)) for x in val) + "]"
            return ", ".join(str(x) for x in val)
        return "" if val is None else str(val)

    @staticmethod
    def _parse_ns_value(raw: str) -> str | list[int] | list[str] | None:
        s = str(raw or "").strip()
        if not s:
            return None
        if s.startswith("[") and s.endswith("]"):
            inner = s[1:-1].strip()
            if inner:
                parts = [p.strip() for p in inner.split(",")]
                if all(p.lstrip("-").isdigit() for p in parts):
                    return [int(p) for p in parts]
        if "," in s:
            parts = [p.strip() for p in s.split(",") if p.strip()]
            if len(parts) > 1:
                return parts
            return parts[0] if parts else None
        return s

    @staticmethod
    def _guess_bulk_ns(ns_list: list[str], section_key: str) -> str:
        """Pick the most likely bulk Named Selection for ``section_key`` ('evap', 'cond', 'adiab')."""
        cands = [n for n in ns_list if section_key in n.lower()]
        if not cands:
            return ""
        for kw in ("all", "bulk", "array", "pipes"):
            for n in cands:
                if kw in n.lower():
                    return n
        return cands[0]

    def open_split_bulk_ns_dialog(self) -> None:
        """Open a modal dialog to split bulk Named Selections by owning 3D pipe body."""
        if self._busy:
            return

        is_2d = self._active_mode == "2d"
        colors = self.theme.dark if self.theme_name == "dark" else self.theme.light
        dlg = tk.Toplevel(self.root)
        dlg.title("Split Bulk Named Selections by Pipe Body (2D)" if is_2d else "Split Bulk Named Selections by Pipe Body")
        dlg.configure(bg=colors["widget_bg"])
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.resizable(False, False)

        frm = ttk.Frame(dlg, style="PyAEDT.TFrame", padding=14)
        frm.grid(row=0, column=0, sticky="nsew")
        frm.grid_columnconfigure(1, weight=1)

        if is_2d:
            hint_text = (
                "Select or type ONE bulk Named Selection containing all active heat-exchange faces\n"
                "(e.g. top + bottom faces of all heat pipes in the array). Faces are grouped\n"
                "automatically by their 3D pipe body (each pipe needs >= 2 active faces)."
            )
            if not self.aedt_ns:
                hint_text += (
                    "\n(AEDT 2026.1 may not list unsaved Named Selections — type the exact name,\n"
                    "e.g. NS_HP_ALL, or click Refresh from AEDT first.)"
                )
        else:
            hint_text = (
                "Select or type one bulk Named Selection for all evaporator faces and one for all\n"
                "condenser faces. Faces are grouped automatically by their 3D pipe body."
            )
            if not self.aedt_ns:
                hint_text += (
                    "\n(AEDT 2026.1 may not list unsaved Named Selections — type their exact names,\n"
                    "e.g. NS_EVAP_ALL and NS_COND_ALL, or click Refresh from AEDT first.)"
                )

        ttk.Label(
            frm,
            text=hint_text,
            style="PyAEDT.Muted.TLabel",
            justify="left",
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        presets = sorted((self.cfg.get("presets") or {}).keys())
        auto_preset_label = "(Default / Auto)"
        var_preset = tk.StringVar(value=auto_preset_label)
        var_create_ns = tk.BooleanVar(value=True)
        var_replace = tk.BooleanVar(value=False)

        if is_2d:
            var_faces = tk.StringVar(
                value=self._guess_bulk_ns(self.aedt_ns, "hp") or self._guess_bulk_ns(self.aedt_ns, "face")
            )
            ttk.Label(frm, text="Bulk Active Faces NS:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=4)
            ttk.Combobox(
                frm, textvariable=var_faces, values=self.aedt_ns, style="PyAEDT.TCombobox", width=34
            ).grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=4)
            row_preset = 2
        else:
            var_evap = tk.StringVar(value=self._guess_bulk_ns(self.aedt_ns, "evap"))
            var_cond = tk.StringVar(value=self._guess_bulk_ns(self.aedt_ns, "cond"))
            var_adiab = tk.StringVar(
                value=self._guess_bulk_ns(self.aedt_ns, "adiab")
            )

            ttk.Label(frm, text="Bulk Evaporator NS:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=4)
            ttk.Combobox(
                frm, textvariable=var_evap, values=self.aedt_ns, style="PyAEDT.TCombobox", width=34
            ).grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=4)

            ttk.Label(frm, text="Bulk Condenser NS:", style="PyAEDT.TLabel").grid(row=2, column=0, sticky="w", pady=4)
            ttk.Combobox(
                frm, textvariable=var_cond, values=self.aedt_ns, style="PyAEDT.TCombobox", width=34
            ).grid(row=2, column=1, sticky="ew", padx=(10, 0), pady=4)

            ttk.Label(frm, text="Bulk Adiabatic NS (opt.):", style="PyAEDT.TLabel").grid(
                row=3, column=0, sticky="w", pady=4
            )
            cb_adiab = ttk.Combobox(
                frm,
                textvariable=var_adiab,
                values=[""] + self.aedt_ns,
                style="PyAEDT.TCombobox",
                width=34,
                state="normal",
            )
            cb_adiab.grid(row=3, column=1, sticky="ew", padx=(10, 0), pady=4)
            row_preset = 4

        ttk.Label(frm, text="Preset for new pipes:", style="PyAEDT.TLabel").grid(
            row=row_preset, column=0, sticky="w", pady=4
        )
        ttk.Combobox(
            frm,
            textvariable=var_preset,
            values=[auto_preset_label] + presets,
            state="readonly",
            style="PyAEDT.TCombobox",
            width=34,
        ).grid(row=row_preset, column=1, sticky="ew", padx=(10, 0), pady=4)

        create_lbl = (
            "Create per-pipe Named Selections in AEDT (NS_{PIPE})"
            if is_2d
            else "Create per-pipe Named Selections in AEDT (NS_{SEC}_{PIPE})"
        )
        ttk.Checkbutton(
            frm,
            text=create_lbl,
            variable=var_create_ns,
            style="PyAEDT.TCheckbutton",
        ).grid(row=row_preset + 1, column=0, columnspan=2, sticky="w", pady=(8, 2))

        ttk.Checkbutton(
            frm,
            text="Replace existing pipe list in GUI",
            variable=var_replace,
            style="PyAEDT.TCheckbutton",
        ).grid(row=row_preset + 2, column=0, columnspan=2, sticky="w", pady=(2, 10))

        btns = ttk.Frame(frm, style="PyAEDT.TFrame")
        btns.grid(row=row_preset + 3, column=0, columnspan=2, sticky="e")

        def _on_ok() -> None:
            pr = var_preset.get()
            preset_val = None if pr == auto_preset_label else pr
            if is_2d:
                fc = var_faces.get().strip()
                if not fc:
                    if self.show_dialogs:
                        messagebox.showerror(
                            "Split Bulk NS", "Please select or enter the bulk Active Faces Named Selection.", parent=dlg
                        )
                    return
                dlg.destroy()
                self.split_bulk_2d_ns_async(
                    faces_ns=fc,
                    preset_name=preset_val,
                    create_ns_in_aedt=bool(var_create_ns.get()),
                    replace_existing=bool(var_replace.get()),
                )
            else:
                ev = var_evap.get().strip()
                co = var_cond.get().strip()
                ad = var_adiab.get().strip()
                if not ev or not co:
                    if self.show_dialogs:
                        messagebox.showerror(
                            "Split Bulk NS", "Please select both Evaporator and Condenser Named Selections.", parent=dlg
                        )
                    return
                dlg.destroy()
                self.split_bulk_ns_async(
                    evap_ns=ev,
                    cond_ns=co,
                    adiab_ns=ad or None,
                    preset_name=preset_val,
                    create_ns_in_aedt=bool(var_create_ns.get()),
                    replace_existing=bool(var_replace.get()),
                )

        ttk.Button(btns, text="Cancel", style="PyAEDT.TButton", command=dlg.destroy).pack(side="left", padx=(0, 6))
        ttk.Button(btns, text="Split & Import", style="PyAEDT.ActionLaunch.TButton", command=_on_ok).pack(side="left")

    def split_bulk_2d_ns_async(
        self,
        faces_ns: str,
        preset_name: str | None = None,
        create_ns_in_aedt: bool = True,
        replace_existing: bool = False,
    ) -> None:
        """Split a single 2D bulk Named Selection by owning 3D body in a background thread."""
        if self._busy:
            return
        self._commit_current_pipe(refresh_tree=False)
        proj = self.var_project.get().strip() or None
        des = self.var_design.get().strip() or None
        pattern_2d = str(self.cfg.get("ns_2d_pattern") or "NS_{PIPE}")

        self._set_busy(True, f"Splitting 2D bulk NS ({faces_ns}) by 3D pipe body...")

        def _worker() -> None:
            try:
                res = hp.inspect_and_split_bulk_2d_ns(
                    faces_ns=faces_ns,
                    ns_pattern=pattern_2d,
                    create_ns_in_aedt=create_ns_in_aedt,
                    project=proj,
                    design=des,
                )
                self._msg_queue.put(("bulk_split_done", True, res, (preset_name, replace_existing)))
            except Exception as exc:
                self._msg_queue.put(("bulk_split_done", False, str(exc), None))

        threading.Thread(target=_worker, daemon=True).start()

    def split_bulk_ns_async(
        self,
        evap_ns: str,
        cond_ns: str,
        adiab_ns: str | None = None,
        preset_name: str | None = None,
        create_ns_in_aedt: bool = True,
        replace_existing: bool = False,
    ) -> None:
        """Split bulk Named Selections by owning 3D body in a background thread."""
        if self._busy:
            return
        self._commit_current_pipe(refresh_tree=False)
        proj = self.var_project.get().strip() or None
        des = self.var_design.get().strip() or None
        pattern = self.var_ns_pattern.get().strip() or "NS_{SEC}_{PIPE}"
        eff_adiab = adiab_ns or None

        self._set_busy(True, f"Splitting bulk NS ({evap_ns}, {cond_ns}) by 3D pipe body...")

        def _worker() -> None:
            try:
                res = hp.inspect_and_split_bulk_ns(
                    evap_ns=evap_ns,
                    cond_ns=cond_ns,
                    adiab_ns=eff_adiab,
                    ns_pattern=pattern,
                    create_ns_in_aedt=create_ns_in_aedt,
                    project=proj,
                    design=des,
                )
                self._msg_queue.put(("bulk_split_done", True, res, (preset_name, replace_existing)))
            except Exception as exc:
                self._msg_queue.put(("bulk_split_done", False, str(exc), None))

        threading.Thread(target=_worker, daemon=True).start()

    # ------------------------------------------------------------------
    # JSON Load / Save
    # ------------------------------------------------------------------

    def load_json(self, path: str) -> None:
        self.cfg = hp.load_config(path)
        self.config_path = os.path.abspath(path)
        self.var_config_label.set(os.path.basename(self.config_path))
        self._selected_pipe = None
        self._load_solver_fields_from_cfg()
        self._apply_mode_visibility()
        self._refresh_preset_combo_values()
        self._refresh_pipes_tree(select_first=True)
        self._load_existing_summary_csv()
        self.var_status.set(f"Loaded config: {self.config_path}")

    def load_json_dialog(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Load hp_config.json",
            initialdir=os.path.dirname(self.config_path) or _SCRIPT_DIR,
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            self.load_json(path)
        except Exception as exc:
            if self.show_dialogs:
                messagebox.showerror("Load JSON", f"Failed to load config:\n{exc}", parent=self.root)

    def save_json(self, path: str | None = None) -> str:
        self.sync_all_to_cfg()
        target = os.path.abspath(path or self.config_path)
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, indent=2)
            f.write("\n")
        self.config_path = target
        self.var_config_label.set(os.path.basename(self.config_path))
        self.var_status.set(f"Saved config: {self.config_path}")
        return target

    def save_json_dialog(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save hp_config.json",
            initialdir=os.path.dirname(self.config_path) or _SCRIPT_DIR,
            initialfile=os.path.basename(self.config_path) or "hp_config.json",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            self.save_json(path)
        except Exception as exc:
            if self.show_dialogs:
                messagebox.showerror("Save JSON", f"Failed to save config:\n{exc}", parent=self.root)

    # ------------------------------------------------------------------
    # Results Table & Log Helpers
    # ------------------------------------------------------------------

    def append_log(self, msg: str) -> None:
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", msg + "\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def clear_log(self) -> None:
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    def populate_results(self, rows: list[dict[str, Any]]) -> None:
        for item in self.tree_results.get_children():
            self.tree_results.delete(item)

        if not rows:
            self.var_ensemble_summary.set("Run finished (no solved pipe rows — e.g. Build Only).")
            return

        n_conv = 0
        tot_qe = tot_qa = tot_qc = 0.0
        n_rev = 0
        n_dryout = 0

        for r in rows:
            conv = str(r.get("converged", "")).lower() in ("true", "1", "yes")
            meas = str(r.get("measured", "")).lower() in ("true", "1", "yes")
            rev = str(r.get("reverse_flow", "")).lower() in ("true", "1", "yes")
            dry = str(r.get("over_qmax", "")).lower() in ("true", "1", "yes")
            if conv:
                n_conv += 1
            if rev:
                n_rev += 1
            if dry:
                n_dryout += 1
            if meas:
                try:
                    tot_qe += float(r.get("Q_evap_W") or 0.0)
                    tot_qa += float(r.get("Q_adiab_W") or 0.0)
                    tot_qc += float(r.get("Q_cond_W") or 0.0)
                except (TypeError, ValueError):
                    pass

            tags = ("reverse",) if rev else (("dryout",) if dry else ())
            self.tree_results.insert(
                "",
                "end",
                values=(
                    r.get("pipe", ""),
                    r.get("shape", ""),
                    "✓" if conv else "✗",
                    _fmt_num(r.get("T_evap_C"), 2),
                    _fmt_num(r.get("T_adiab_C"), 2),
                    _fmt_num(r.get("T_cond_C"), 2),
                    _fmt_num(r.get("T_vapor_C"), 2),
                    _fmt_num(r.get("Q_evap_W"), 2),
                    _fmt_num(r.get("Q_adiab_W"), 2),
                    _fmt_num(r.get("Q_cond_W"), 2),
                    _fmt_sci(r.get("R_eff_KW")),
                    _fmt_num(r.get("k_eff"), 3),
                ),
                tags=tags,
            )

        rev_note = f"  |  ⚠ Reverse flow: {n_rev}" if n_rev else ""
        dry_note = f"  |  ⚠ Q > Q_max (dryout): {n_dryout}" if n_dryout else ""
        self.var_ensemble_summary.set(
            f"Active pipes: {len(rows)}   |   Converged: {n_conv}/{len(rows)}   |   "
            f"ΣQ_evap = {tot_qe:.2f} W, ΣQ_adiab = {tot_qa:+.2f} W, ΣQ_cond = {tot_qc:.2f} W{rev_note}{dry_note}"
        )

    def _load_existing_summary_csv(self) -> None:
        out_cfg = self.cfg.get("output") or {}
        rel = out_cfg.get("summary", "results/pipes_summary.csv")
        base_dir = os.path.dirname(self.config_path) or _SCRIPT_DIR
        csv_path = rel if os.path.isabs(rel) else os.path.join(base_dir, rel)
        if not os.path.isfile(csv_path):
            return
        try:
            with open(csv_path, "r", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            if rows:
                self.populate_results(rows)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Thread-Safe AEDT Refresh & Execution
    # ------------------------------------------------------------------

    def _on_continue_prev_toggled(self) -> None:
        if not self.var_continue_prev.get() and self.var_frozen_flow.get():
            self.var_frozen_flow.set(False)

    def _on_frozen_flow_toggled(self) -> None:
        if self.var_frozen_flow.get() and not self.var_continue_prev.get():
            self.var_continue_prev.set(True)

    def _set_busy(self, busy: bool, status_text: str = "") -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        for btn in (
            self.btn_refresh,
            self.btn_build_only,
            self.btn_solve_only,
            self.btn_solve,
            self.btn_load,
            self.btn_save,
            self.btn_split_bulk,
        ):
            btn.configure(state=state)
        if busy:
            self.progress.start(12)
        else:
            self.progress.stop()
        if status_text:
            self.var_status.set(status_text)

    def refresh_from_aedt(self) -> None:
        if self._busy:
            return
        proj = self.var_project.get().strip() or None
        des = self.var_design.get().strip() or None
        self._set_busy(True, "Querying active AEDT Icepak design...")

        def _worker() -> None:
            try:
                info = hp.inspect_active_design(project=proj, design=des)
                self._msg_queue.put(("refresh_done", True, info))
            except Exception as exc:
                self._msg_queue.put(("refresh_done", False, str(exc)))

        threading.Thread(target=_worker, daemon=True).start()

    def start_run(self, build_only: bool = False, solve_only: bool = False) -> None:
        if self._busy:
            return
        if build_only and solve_only:
            return
        try:
            self.sync_all_to_cfg()
            cfg_snapshot = copy.deepcopy(self.cfg)
            # Validate config & physics before connecting to AEDT
            mode = hp.get_calc_mode(cfg_snapshot)
            active_pipes, _ = hp.normalize_pipe_configs(cfg_snapshot)
            for hp_name, pcfg in active_pipes.items():
                if mode == "empirical":
                    hp.EmpiricalHeatPipeCurve(pcfg)
                elif mode == "2d":
                    hp.HeatPipe2DResistance(pcfg)
                else:
                    hp.HeatPipeResistance(pcfg)
        except Exception as exc:
            self.var_status.set(f"Configuration error: {exc}")
            if self.show_dialogs:
                messagebox.showerror("Configuration Error", str(exc), parent=self.root)
            return

        self.notebook.select(self.tab_run)
        if build_only:
            mode_str = "Build Only"
        elif solve_only:
            mode_str = "Solve Only (Existing Networks)"
        else:
            mode_str = "Build & Solve (Iterate)"
        self.append_log(f"=== Starting {mode_str} ({len(active_pipes)} active pipe(s)) ===")
        self._set_busy(True, f"Running {mode_str}...")

        def _log_cb(msg: str) -> None:
            self._msg_queue.put(("log", msg))

        def _worker() -> None:
            try:
                rows = hp.run(
                    cfg_snapshot,
                    build_only=build_only,
                    solve_only=solve_only,
                    log_callback=_log_cb,
                )
                self._msg_queue.put(("run_done", True, rows, (build_only, solve_only)))
            except Exception as exc:
                self._msg_queue.put(("run_done", False, str(exc), traceback.format_exc()))

        threading.Thread(target=_worker, daemon=True).start()

    def _poll_queue(self) -> None:
        try:
            while True:
                item = self._msg_queue.get_nowait()
                kind = item[0]
                if kind == "log":
                    self.append_log(item[1])
                elif kind == "refresh_done":
                    ok, payload = item[1], item[2]
                    self._handle_refresh_done(ok, payload)
                elif kind == "bulk_split_done":
                    self._handle_bulk_split_done(item[1], item[2], item[3])
                elif kind == "run_done":
                    ok = item[1]
                    if ok:
                        self._handle_run_done(True, item[2], item[3])
                    else:
                        self._handle_run_done(False, item[2], item[3])
        except queue.Empty:
            pass
        self._poll_id = self.root.after(80, self._poll_queue)

    def _handle_refresh_done(self, ok: bool, payload: Any) -> None:
        self._set_busy(False)
        if not ok:
            self.var_aedt_status.set("AEDT: offline / not attached")
            self.var_status.set(f"AEDT refresh failed: {payload}")
            return

        self.aedt_project = payload.get("project", "")
        self.aedt_design = payload.get("design", "")
        self.aedt_setups = list(payload.get("setups") or [])
        self.aedt_ns = list(payload.get("named_selections") or [])

        self.cb_setup["values"] = self.aedt_setups
        if self.aedt_setups and self.var_setup.get() not in self.aedt_setups:
            self.var_setup.set(self.aedt_setups[0])

        ns_vals = [""] + self.aedt_ns
        self.cb_ns_evap["values"] = ns_vals
        self.cb_ns_adiab["values"] = ns_vals
        self.cb_ns_cond["values"] = ns_vals
        self.cb_ns_faces["values"] = ns_vals

        self.var_aedt_status.set(
            f"AEDT: {self.aedt_project} / {self.aedt_design} "
            f"({len(self.aedt_setups)} setup, {len(self.aedt_ns)} NS)"
        )
        self.var_status.set(
            f"Connected to {self.aedt_project}/{self.aedt_design}: "
            f"{len(self.aedt_setups)} setup(s), {len(self.aedt_ns)} Named Selection(s)."
        )

    def _handle_bulk_split_done(self, ok: bool, payload: Any, meta: Any) -> None:
        self._set_busy(False)
        if not ok:
            self.var_status.set(f"Split Bulk NS failed: {payload}")
            if self.show_dialogs:
                messagebox.showerror("Split Bulk NS", str(payload), parent=self.root)
            return

        preset_name, replace_existing = meta if isinstance(meta, tuple) else (None, False)
        new_ns_list = list(payload.get("named_selections") or [])
        if new_ns_list:
            self.aedt_ns = new_ns_list
            ns_vals = [""] + self.aedt_ns
            self.cb_ns_evap["values"] = ns_vals
            self.cb_ns_adiab["values"] = ns_vals
            self.cb_ns_cond["values"] = ns_vals
            self.cb_ns_faces["values"] = ns_vals

        discovered: dict[str, dict[str, Any]] = payload.get("pipes") or {}
        if replace_existing:
            self.cfg["pipes"] = {}
            self._selected_pipe = None
        pipes = self.cfg.setdefault("pipes", {})

        added = 0
        updated = 0
        for hp_name, sec_map in discovered.items():
            if hp_name in pipes:
                pipes[hp_name]["enabled"] = True
                pipes[hp_name]["named_selections"] = dict(sec_map)
                if preset_name:
                    pipes[hp_name]["preset"] = preset_name
                updated += 1
            else:
                entry = self._default_new_pipe_entry()
                if preset_name:
                    entry = {"preset": preset_name, "enabled": True}
                entry["named_selections"] = dict(sec_map)
                pipes[hp_name] = entry
                added += 1

        first_found = next(iter(discovered.keys()), None)
        self._refresh_pipes_tree(select_name=first_found, select_first=True)

        incomplete = payload.get("incomplete_bodies") or {}
        created_ns = payload.get("created_ns") or []
        inc_note = f" (skipped incomplete bodies: {list(incomplete.keys())})" if incomplete else ""
        ns_note = f", created {len(created_ns)} NS in AEDT" if created_ns else " (face IDs stored directly)"
        summary = f"Bulk NS split: {len(discovered)} pipe(s) ({added} added, {updated} updated{ns_note}){inc_note}."
        self.var_status.set(summary)
        self.append_log(f"[bulk-ns] {summary}")
        if incomplete and self.show_dialogs:
            details = "\n".join(f"• {b}: only {', '.join(secs)}" for b, secs in incomplete.items())
            messagebox.showwarning(
                "Split Bulk NS — Incomplete Bodies",
                f"Imported {len(discovered)} complete pipe(s), skipped incomplete bodies:\n\n{details}",
                parent=self.root,
            )

    def _handle_run_done(self, ok: bool, payload: Any, extra: Any) -> None:
        self._set_busy(False)
        if ok:
            rows = payload or []
            if isinstance(extra, tuple) and len(extra) == 2:
                build_only, solve_only = bool(extra[0]), bool(extra[1])
            else:
                build_only, solve_only = bool(extra), False
            if not build_only:
                self.populate_results(rows)
            else:
                self.var_ensemble_summary.set("Build Only completed — networks created in Icepak.")
            if build_only:
                self.var_status.set("Build Only completed.")
            elif solve_only:
                self.var_status.set("Solve Only completed.")
            else:
                self.var_status.set("Build & Solve completed.")
        else:
            self.append_log(f"[ERROR] {payload}")
            if extra:
                self.append_log(str(extra))
            self.var_status.set(f"Run failed: {payload}")
            if self.show_dialogs:
                messagebox.showerror("HP-Network Error", str(payload), parent=self.root)

    def _on_close(self) -> None:
        if self._poll_id is not None:
            try:
                self.root.after_cancel(self._poll_id)
            except Exception:
                pass
            self._poll_id = None
        self.root.destroy()

    def run_mainloop(self) -> None:
        self.root.mainloop()


def launch_gui(config_path: str | None = None, auto_refresh_aedt: bool = True) -> None:
    app = HPNetworkGUI(config_path=config_path, auto_refresh_aedt=auto_refresh_aedt)
    app.run_mainloop()


if __name__ in ("__main__", "<run_path>", "<string>"):
    launch_gui()
