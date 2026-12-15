# -*- coding: utf-8 -*-
"""Tab 1 ('Pipes & Geometry') self-contained Tkinter panel and Split Bulk NS dialog.

Layer 3 GUI panel: owns all pipe-list, geometry, material, Named Selection,
empirical dT(Q) curve, preset, live physics preview, and Bulk NS split UI state
behind a narrow load/commit/update interface.
"""

from __future__ import annotations

import copy
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Any, Callable

from hp_toolkit.config import deep_merge, discover_pipes_from_named_selections, get_calc_mode, normalize_pipe_configs
from hp_toolkit.gui.empirical_panel import EmpiricalCurvePanel
from hp_toolkit.gui.theme import (
    DEFAULT_CIRCULAR_DIMS,
    DEFAULT_ROUNDED_RECT_DIMS,
    MATERIAL_TEMPLATES,
    SAMPLE_EMPIRICAL_POINTS,
    dim_to_mm_str,
    fmt_sci,
    mm_entry_to_dim,
    pipe_shape,
)
from hp_toolkit.physics import (
    EmpiricalHeatPipeCurve,
    HeatPipe2DResistance,
    HeatPipeResistance,
    to_kelvin,
)


def _format_ns_value(val: Any) -> str:
    if isinstance(val, list):
        if all(isinstance(x, int) for x in val):
            return "[" + ", ".join(str(int(x)) for x in val) + "]"
        return ", ".join(str(x) for x in val)
    return "" if val is None else str(val)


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


def _guess_bulk_ns(ns_list: list[str], section_key: str) -> str:
    """Pick the most likely bulk Named Selection for ``section_key``."""
    cands = [n for n in ns_list if section_key in n.lower()]
    if not cands:
        return ""
    for kw in ("all", "bulk", "array", "pipes"):
        for n in cands:
            if kw in n.lower():
                return n
    return cands[0]


class PipesTab:
    """Self-contained Tkinter view for Tab 1 (Pipes, Geometry, Empirical Curve & Preview)."""

    _NO_PRESET_LABEL = "(none)"

    def __init__(
        self,
        parent: ttk.Frame,
        root: tk.Tk,
        get_cfg: Callable[[], dict[str, Any]],
        get_ns_pattern: Callable[[], str],
        get_global_init_temp: Callable[[], str],
        get_config_dir: Callable[[], str],
        get_theme_bg: Callable[[], str],
        on_status: Callable[[str], None],
        on_split_bulk_1d: Callable[[str, str, str | None, str | None, bool, bool], None],
        on_split_bulk_2d: Callable[[str, str | None, bool, bool], None],
        show_dialogs: bool = True,
    ) -> None:
        self._parent = parent
        self._root = root
        self._get_cfg = get_cfg
        self._get_ns_pattern = get_ns_pattern
        self._get_global_init_temp = get_global_init_temp
        self._get_config_dir = get_config_dir
        self._get_theme_bg = get_theme_bg
        self._on_status = on_status
        self._on_split_bulk_1d = on_split_bulk_1d
        self._on_split_bulk_2d = on_split_bulk_2d
        self._show_dialogs = show_dialogs

        self._busy = False
        self._loading_pipe = False
        self._selected_pipe: str | None = None
        self._active_mode: str = "analytical"
        self._aedt_ns: list[str] = []
        self._current_fluid_k_points: list[list[float]] | None = None

        self._init_vars()
        self._build_ui()

    def _init_vars(self) -> None:
        self._var_mode = tk.StringVar(value="analytical")
        self._var_global_init_q = tk.StringVar(value="")

        self._var_pipe_name = tk.StringVar()
        self._var_pipe_enabled = tk.BooleanVar(value=True)
        self._var_pipe_preset = tk.StringVar(value=self._NO_PRESET_LABEL)
        self._var_pipe_init_t = tk.StringVar()
        self._var_ns_evap = tk.StringVar()
        self._var_ns_adiab = tk.StringVar()
        self._var_ns_cond = tk.StringVar()
        self._var_ns_faces = tk.StringVar()
        self._var_ns_hint = tk.StringVar(value="")

        self._var_shape = tk.StringVar(value="rounded_rect")
        self._var_L_evap = tk.StringVar()
        self._var_L_adiab = tk.StringVar()
        self._var_L_cond = tk.StringVar()

        self._var_width = tk.StringVar()
        self._var_height = tk.StringVar()
        self._var_r_corner = tk.StringVar()
        self._var_t_wall = tk.StringVar()
        self._var_t_wick = tk.StringVar()
        self._var_cfd_sharp_box = tk.BooleanVar(value=True)

        self._var_r_wall_out = tk.StringVar()
        self._var_r_wall_in = tk.StringVar()
        self._var_r_vapor = tk.StringVar()

        self._var_mat_template = tk.StringVar(value=list(MATERIAL_TEMPLATES.keys())[0])
        self._var_wall_k = tk.StringVar()
        self._var_k_wick_solid = tk.StringVar()
        self._var_porosity = tk.StringVar()
        self._var_fluid_k_const = tk.StringVar()
        self._var_include_axial = tk.BooleanVar(value=True)
        self._var_use_kl_curve = tk.BooleanVar(value=True)
        self._var_kl_curve_info = tk.StringVar(value="")

        self._var_preview_text = tk.StringVar(value="Select a pipe to preview thermal resistances.")

        preview_vars = (
            self._var_pipe_init_t,
            self._var_L_evap,
            self._var_L_adiab,
            self._var_L_cond,
            self._var_width,
            self._var_height,
            self._var_r_corner,
            self._var_t_wall,
            self._var_t_wick,
            self._var_cfd_sharp_box,
            self._var_r_wall_out,
            self._var_r_wall_in,
            self._var_r_vapor,
            self._var_wall_k,
            self._var_k_wick_solid,
            self._var_porosity,
            self._var_fluid_k_const,
            self._var_include_axial,
            self._var_use_kl_curve,
            self._var_global_init_q,
        )
        for v in preview_vars:
            v.trace_add("write", lambda *_args: self._on_editor_changed())

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self._parent.grid_rowconfigure(1, weight=1)
        self._parent.grid_columnconfigure(0, weight=0, minsize=315)
        self._parent.grid_columnconfigure(1, weight=1)

        mode_bar = ttk.LabelFrame(
            self._parent, text="Calculation Mode (applies to all pipes)", style="PyAEDT.TLabelframe", padding=(8, 4)
        )
        mode_bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        mode_bar.grid_columnconfigure(3, weight=1)

        ttk.Radiobutton(
            mode_bar,
            text="Analytical 1D (Evap / Adiab / Cond)",
            value="analytical",
            variable=self._var_mode,
            style="PyAEDT.TRadiobutton",
            command=self._on_mode_changed,
        ).grid(row=0, column=0, sticky="w", padx=(0, 14))
        ttk.Radiobutton(
            mode_bar,
            text="2D Face-Based (Single Vapor Node)",
            value="2d",
            variable=self._var_mode,
            style="PyAEDT.TRadiobutton",
            command=self._on_mode_changed,
        ).grid(row=0, column=1, sticky="w", padx=(0, 14))
        ttk.Radiobutton(
            mode_bar,
            text="Empirical Curve dT(Q) (Evap / [Adiab] / Cond)",
            value="empirical",
            variable=self._var_mode,
            style="PyAEDT.TRadiobutton",
            command=self._on_mode_changed,
        ).grid(row=0, column=2, sticky="w", padx=(0, 14))

        self._frm_global_q0 = ttk.Frame(mode_bar, style="PyAEDT.TFrame")
        ttk.Label(self._frm_global_q0, text="Global Initial Q0 (W, blank=auto):", style="PyAEDT.TLabel").pack(
            side="left", padx=(0, 6)
        )
        ttk.Entry(self._frm_global_q0, textvariable=self._var_global_init_q, style="PyAEDT.TEntry", width=9).pack(
            side="left"
        )

        # Left column: Pipe List & Controls
        left = ttk.LabelFrame(self._parent, text="Heat Pipes", style="PyAEDT.TLabelframe", padding=6)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        left.grid_rowconfigure(0, weight=1)
        left.grid_columnconfigure(0, weight=1)

        tree_frame = ttk.Frame(left, style="PyAEDT.TFrame")
        tree_frame.grid(row=0, column=0, sticky="nsew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        cols = ("on", "pipe", "preset", "shape", "ns")
        self._tree_pipes = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse", height=16)
        self._tree_pipes.heading("on", text="On")
        self._tree_pipes.heading("pipe", text="Pipe")
        self._tree_pipes.heading("preset", text="Preset")
        self._tree_pipes.heading("shape", text="Type")
        self._tree_pipes.heading("ns", text="NS")

        self._tree_pipes.column("on", width=32, anchor="center", stretch=False)
        self._tree_pipes.column("pipe", width=68, anchor="w")
        self._tree_pipes.column("preset", width=102, anchor="w")
        self._tree_pipes.column("shape", width=64, anchor="center")
        self._tree_pipes.column("ns", width=48, anchor="center")

        sb_pipes = ttk.Scrollbar(tree_frame, orient="vertical", command=self._tree_pipes.yview)
        self._tree_pipes.configure(yscrollcommand=sb_pipes.set)
        self._tree_pipes.grid(row=0, column=0, sticky="nsew")
        sb_pipes.grid(row=0, column=1, sticky="ns")
        self._tree_pipes.bind("<<TreeviewSelect>>", self._on_pipe_selected)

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
        ttk.Button(btn_row2, text="Enable / Disable", style="PyAEDT.TButton", command=self.toggle_pipe_enabled).pack(
            side="left", expand=True, fill="x", padx=(0, 2)
        )
        ttk.Button(
            btn_row2, text="Auto-detect NS", style="PyAEDT.TButton", command=self.autodetect_pipes_from_ns
        ).pack(side="left", expand=True, fill="x", padx=(2, 0))

        btn_row3 = ttk.Frame(left, style="PyAEDT.TFrame")
        btn_row3.grid(row=3, column=0, sticky="ew", pady=(2, 0))
        self._btn_split_bulk = ttk.Button(
            btn_row3,
            text="Split Bulk NS (Evap / Cond)...",
            style="PyAEDT.TButton",
            command=self.open_split_bulk_ns_dialog,
        )
        self._btn_split_bulk.pack(side="left", expand=True, fill="x")

        # Right column: Pipe Settings, Geometry/Materials, Empirical Curve, Preview
        right = ttk.Frame(self._parent, style="PyAEDT.TFrame")
        right.grid(row=1, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(2, weight=1)

        self._build_identity_card(right)
        self._build_analytical_card(right)
        self._emp_panel = EmpiricalCurvePanel(
            parent=right,
            root=self._root,
            get_initial_dir=self._get_config_dir,
            on_points_changed=self._on_empirical_points_changed,
            on_init_power_changed=self._on_editor_changed,
            on_status=self._on_status,
            show_dialogs=self._show_dialogs,
        )
        self._build_preview_card(right)

    def _build_identity_card(self, right: ttk.Frame) -> None:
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
        ttk.Entry(name_box, textvariable=self._var_pipe_name, style="PyAEDT.TEntry", width=12).grid(
            row=0, column=0, sticky="ew"
        )
        ttk.Button(name_box, text="Rename", style="PyAEDT.TButton", command=self.rename_pipe).grid(
            row=0, column=1, padx=(4, 0)
        )

        ttk.Checkbutton(
            grp_id,
            text="Enabled",
            variable=self._var_pipe_enabled,
            style="PyAEDT.TCheckbutton",
            command=self._on_enabled_checkbox,
        ).grid(row=0, column=2, sticky="w", padx=(0, 8))

        ttk.Label(grp_id, text="Initial T (K):", style="PyAEDT.TLabel").grid(row=0, column=3, sticky="e")
        ttk.Entry(grp_id, textvariable=self._var_pipe_init_t, style="PyAEDT.TEntry", width=10).grid(
            row=0, column=4, columnspan=2, sticky="ew", padx=(4, 0), pady=2
        )

        ttk.Label(grp_id, text="Preset:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        self._cb_preset = ttk.Combobox(
            grp_id, textvariable=self._var_pipe_preset, state="readonly", style="PyAEDT.TCombobox"
        )
        self._cb_preset.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(4, 8), pady=2)
        self._cb_preset.bind("<<ComboboxSelected>>", self._on_preset_changed)

        preset_btns = ttk.Frame(grp_id, style="PyAEDT.TFrame")
        preset_btns.grid(row=1, column=3, columnspan=3, sticky="e", pady=2)
        ttk.Button(preset_btns, text="Save to Preset", style="PyAEDT.TButton", command=self.save_to_preset).pack(
            side="left", padx=(0, 4)
        )
        ttk.Button(preset_btns, text="+ New Preset", style="PyAEDT.TButton", command=self.create_preset_dialog).pack(
            side="left"
        )

        self._frm_ns_1d = ttk.Frame(grp_id, style="PyAEDT.TFrame")
        self._frm_ns_1d.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(4, 2))
        for col_i in (1, 3, 5):
            self._frm_ns_1d.grid_columnconfigure(col_i, weight=1)

        ttk.Label(self._frm_ns_1d, text="Evap NS:", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w")
        self._cb_ns_evap = ttk.Combobox(self._frm_ns_1d, textvariable=self._var_ns_evap, style="PyAEDT.TCombobox")
        self._cb_ns_evap.grid(row=0, column=1, sticky="ew", padx=(4, 8))

        ttk.Label(self._frm_ns_1d, text="Adiab NS:", style="PyAEDT.TLabel").grid(row=0, column=2, sticky="e")
        self._cb_ns_adiab = ttk.Combobox(self._frm_ns_1d, textvariable=self._var_ns_adiab, style="PyAEDT.TCombobox")
        self._cb_ns_adiab.grid(row=0, column=3, sticky="ew", padx=(4, 8))

        ttk.Label(self._frm_ns_1d, text="Cond NS:", style="PyAEDT.TLabel").grid(row=0, column=4, sticky="e")
        self._cb_ns_cond = ttk.Combobox(self._frm_ns_1d, textvariable=self._var_ns_cond, style="PyAEDT.TCombobox")
        self._cb_ns_cond.grid(row=0, column=5, sticky="ew", padx=(4, 0))

        self._frm_ns_2d = ttk.Frame(grp_id, style="PyAEDT.TFrame")
        self._frm_ns_2d.grid_columnconfigure(1, weight=1)
        ttk.Label(self._frm_ns_2d, text="Active Faces NS:", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w")
        self._cb_ns_faces = ttk.Combobox(self._frm_ns_2d, textvariable=self._var_ns_faces, style="PyAEDT.TCombobox")
        self._cb_ns_faces.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        ttk.Label(grp_id, textvariable=self._var_ns_hint, style="PyAEDT.Muted.TLabel").grid(
            row=3, column=0, columnspan=6, sticky="w", pady=(2, 0)
        )

    def _build_analytical_card(self, right: ttk.Frame) -> None:
        self._grp_gm = ttk.LabelFrame(
            right, text="Cross-Section Geometry (mm) & Materials", style="PyAEDT.TLabelframe", padding=8
        )
        self._grp_gm.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        self._grp_gm.grid_columnconfigure(0, weight=1)
        self._grp_gm.grid_columnconfigure(1, weight=1)

        geo = ttk.Frame(self._grp_gm, style="PyAEDT.TFrame")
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
            variable=self._var_shape,
            style="PyAEDT.TRadiobutton",
            command=self._on_shape_changed,
        ).pack(side="left", padx=(0, 8))
        ttk.Radiobutton(
            shape_row,
            text="Circular",
            value="circle",
            variable=self._var_shape,
            style="PyAEDT.TRadiobutton",
            command=self._on_shape_changed,
        ).pack(side="left")

        ttk.Label(geo, text="L_evap:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        self._ent_L_evap = ttk.Entry(geo, textvariable=self._var_L_evap, style="PyAEDT.TEntry", width=11)
        self._ent_L_evap.grid(row=1, column=1, sticky="ew", padx=(4, 8), pady=2)
        ttk.Label(geo, text="L_adiab:", style="PyAEDT.TLabel").grid(row=1, column=2, sticky="w", pady=2)
        self._ent_L_adiab = ttk.Entry(geo, textvariable=self._var_L_adiab, style="PyAEDT.TEntry", width=11)
        self._ent_L_adiab.grid(row=1, column=3, sticky="ew", padx=(4, 0), pady=2)

        ttk.Label(geo, text="L_cond:", style="PyAEDT.TLabel").grid(row=2, column=0, sticky="w", pady=2)
        self._ent_L_cond = ttk.Entry(geo, textvariable=self._var_L_cond, style="PyAEDT.TEntry", width=11)
        self._ent_L_cond.grid(row=2, column=1, sticky="ew", padx=(4, 8), pady=2)

        self._frm_rect_dims = ttk.Frame(geo, style="PyAEDT.TFrame")
        self._frm_rect_dims.grid_columnconfigure(1, weight=1)
        self._frm_rect_dims.grid_columnconfigure(3, weight=1)

        ttk.Label(self._frm_rect_dims, text="width:", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w", pady=2)
        self._ent_width = ttk.Entry(self._frm_rect_dims, textvariable=self._var_width, style="PyAEDT.TEntry", width=11)
        self._ent_width.grid(row=0, column=1, sticky="ew", padx=(4, 8), pady=2)
        ttk.Label(self._frm_rect_dims, text="height:", style="PyAEDT.TLabel").grid(row=0, column=2, sticky="w", pady=2)
        self._ent_height = ttk.Entry(self._frm_rect_dims, textvariable=self._var_height, style="PyAEDT.TEntry", width=11)
        self._ent_height.grid(row=0, column=3, sticky="ew", padx=(4, 0), pady=2)

        ttk.Label(self._frm_rect_dims, text="r_corner:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        self._ent_r_corner = ttk.Entry(
            self._frm_rect_dims, textvariable=self._var_r_corner, style="PyAEDT.TEntry", width=11
        )
        self._ent_r_corner.grid(row=1, column=1, sticky="ew", padx=(4, 8), pady=2)
        ttk.Label(self._frm_rect_dims, text="t_wall:", style="PyAEDT.TLabel").grid(row=1, column=2, sticky="w", pady=2)
        ttk.Entry(self._frm_rect_dims, textvariable=self._var_t_wall, style="PyAEDT.TEntry", width=11).grid(
            row=1, column=3, sticky="ew", padx=(4, 0), pady=2
        )

        ttk.Label(self._frm_rect_dims, text="t_wick:", style="PyAEDT.TLabel").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Entry(self._frm_rect_dims, textvariable=self._var_t_wick, style="PyAEDT.TEntry", width=11).grid(
            row=2, column=1, sticky="ew", padx=(4, 8), pady=2
        )
        self._chk_cfd_sharp_box = ttk.Checkbutton(
            self._frm_rect_dims,
            text="CFD sharp box",
            variable=self._var_cfd_sharp_box,
            style="PyAEDT.TCheckbutton",
        )
        self._chk_cfd_sharp_box.grid(row=2, column=2, columnspan=2, sticky="w", pady=2)

        self._frm_circ_dims = ttk.Frame(geo, style="PyAEDT.TFrame")
        self._frm_circ_dims.grid_columnconfigure(1, weight=1)
        self._frm_circ_dims.grid_columnconfigure(3, weight=1)

        ttk.Label(self._frm_circ_dims, text="r_wall_out:", style="PyAEDT.TLabel").grid(
            row=0, column=0, sticky="w", pady=2
        )
        ttk.Entry(self._frm_circ_dims, textvariable=self._var_r_wall_out, style="PyAEDT.TEntry", width=11).grid(
            row=0, column=1, sticky="ew", padx=(4, 8), pady=2
        )
        ttk.Label(self._frm_circ_dims, text="r_wall_in:", style="PyAEDT.TLabel").grid(
            row=0, column=2, sticky="w", pady=2
        )
        ttk.Entry(self._frm_circ_dims, textvariable=self._var_r_wall_in, style="PyAEDT.TEntry", width=11).grid(
            row=0, column=3, sticky="ew", padx=(4, 0), pady=2
        )

        ttk.Label(self._frm_circ_dims, text="r_vapor:", style="PyAEDT.TLabel").grid(
            row=1, column=0, sticky="w", pady=2
        )
        ttk.Entry(self._frm_circ_dims, textvariable=self._var_r_vapor, style="PyAEDT.TEntry", width=11).grid(
            row=1, column=1, sticky="ew", padx=(4, 8), pady=2
        )

        self._frm_rect_dims.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 0))

        mat = ttk.Frame(self._grp_gm, style="PyAEDT.TFrame")
        mat.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        mat.grid_columnconfigure(1, weight=1)
        mat.grid_columnconfigure(3, weight=1)

        tpl_row = ttk.Frame(mat, style="PyAEDT.TFrame")
        tpl_row.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 4))
        tpl_row.grid_columnconfigure(0, weight=1)
        ttk.Combobox(
            tpl_row,
            textvariable=self._var_mat_template,
            values=list(MATERIAL_TEMPLATES.keys()),
            state="readonly",
            style="PyAEDT.TCombobox",
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ttk.Button(tpl_row, text="Apply Template", style="PyAEDT.TButton", command=self.apply_material_template).grid(
            row=0, column=1
        )

        ttk.Label(mat, text="wall_k (W/mK):", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(mat, textvariable=self._var_wall_k, style="PyAEDT.TEntry", width=10).grid(
            row=1, column=1, sticky="ew", padx=(4, 8), pady=2
        )
        ttk.Label(mat, text="k_wick_solid:", style="PyAEDT.TLabel").grid(row=1, column=2, sticky="w", pady=2)
        ttk.Entry(mat, textvariable=self._var_k_wick_solid, style="PyAEDT.TEntry", width=10).grid(
            row=1, column=3, sticky="ew", padx=(4, 0), pady=2
        )

        ttk.Label(mat, text="porosity (0-1):", style="PyAEDT.TLabel").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Entry(mat, textvariable=self._var_porosity, style="PyAEDT.TEntry", width=10).grid(
            row=2, column=1, sticky="ew", padx=(4, 8), pady=2
        )
        ttk.Label(mat, text="fluid_k_const:", style="PyAEDT.TLabel").grid(row=2, column=2, sticky="w", pady=2)
        ttk.Entry(mat, textvariable=self._var_fluid_k_const, style="PyAEDT.TEntry", width=10).grid(
            row=2, column=3, sticky="ew", padx=(4, 0), pady=2
        )

        self._chk_include_axial = ttk.Checkbutton(
            mat,
            text="Include axial wall/wick conduction",
            variable=self._var_include_axial,
            style="PyAEDT.TCheckbutton",
        )
        self._chk_include_axial.grid(row=3, column=0, columnspan=4, sticky="w", pady=(4, 2))

        ttk.Checkbutton(
            mat,
            text="Use k_l(T) temperature curve",
            variable=self._var_use_kl_curve,
            style="PyAEDT.TCheckbutton",
        ).grid(row=4, column=0, columnspan=4, sticky="w", pady=2)

        ttk.Label(mat, textvariable=self._var_kl_curve_info, style="PyAEDT.Muted.TLabel").grid(
            row=5, column=0, columnspan=4, sticky="w"
        )

    def _build_preview_card(self, right: ttk.Frame) -> None:
        self._grp_prev = ttk.LabelFrame(
            right, text="Live Physics Preview (Zuo & Faghri / Guo et al.)", style="PyAEDT.TLabelframe", padding=6
        )
        self._grp_prev.grid(row=2, column=0, sticky="nsew")
        self._grp_prev.grid_rowconfigure(0, weight=1)
        self._grp_prev.grid_columnconfigure(0, weight=1)

        ttk.Label(
            self._grp_prev,
            textvariable=self._var_preview_text,
            style="PyAEDT.Preview.TLabel",
            justify="left",
            anchor="nw",
        ).grid(row=0, column=0, sticky="nsew")

    # ------------------------------------------------------------------
    # Public narrow interface for App Coordinator
    # ------------------------------------------------------------------

    def load_from_config(self, cfg: dict[str, Any], select_first: bool = True) -> None:
        self._loading_pipe = True
        try:
            self._selected_pipe = None
            try:
                mode = get_calc_mode(cfg)
            except Exception:
                mode = "analytical"
            self._active_mode = mode
            self._var_mode.set(mode)
            init_q = cfg.get("initial_power")
            self._var_global_init_q.set("" if init_q is None else str(init_q))
        finally:
            self._loading_pipe = False

        self._apply_mode_visibility()
        self._refresh_preset_combo_values()
        self._refresh_pipes_tree(select_first=select_first)

    def commit_to_config(self, cfg: dict[str, Any]) -> None:
        self._commit_current_pipe(refresh_tree=True)
        cfg["mode"] = self._active_mode
        gq_str = self._var_global_init_q.get().strip().replace(",", ".")
        if gq_str:
            try:
                cfg["initial_power"] = float(gq_str)
            except ValueError:
                cfg["initial_power"] = gq_str
        else:
            cfg["initial_power"] = None

    def set_aedt_named_selections(self, ns_list: list[str]) -> None:
        self._aedt_ns = list(ns_list)
        ns_vals = [""] + self._aedt_ns
        self._cb_ns_evap["values"] = ns_vals
        self._cb_ns_adiab["values"] = ns_vals
        self._cb_ns_cond["values"] = ns_vals
        self._cb_ns_faces["values"] = ns_vals

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._btn_split_bulk.configure(state="disabled" if busy else "normal")

    def refresh_live_preview(self) -> None:
        if self._selected_pipe:
            self._update_ns_hint(self._selected_pipe)
        self.update_live_preview()

    def apply_bulk_split_result(
        self,
        payload: dict[str, Any],
        preset_name: str | None,
        replace_existing: bool,
    ) -> str:
        cfg = self._get_cfg()
        new_ns_list = list(payload.get("named_selections") or [])
        if new_ns_list:
            self.set_aedt_named_selections(new_ns_list)

        discovered: dict[str, dict[str, Any]] = payload.get("pipes") or {}
        if replace_existing:
            cfg["pipes"] = {}
            self._selected_pipe = None
        pipes = cfg.setdefault("pipes", {})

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
                entry = {"preset": preset_name, "enabled": True} if preset_name else self._default_new_pipe_entry()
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
        if incomplete and self._show_dialogs:
            details = "\n".join(f"• {b}: only {', '.join(secs)}" for b, secs in incomplete.items())
            messagebox.showwarning(
                "Split Bulk NS — Incomplete Bodies",
                f"Imported {len(discovered)} complete pipe(s), skipped incomplete bodies:\n\n{details}",
                parent=self._root,
            )
        return summary

    # ------------------------------------------------------------------
    # Internal Pipe / Preset / Mode Synchronization
    # ------------------------------------------------------------------

    def _effective_pipe_dict(self, hp_name: str) -> dict[str, Any]:
        cfg = self._get_cfg()
        defaults = cfg.get("defaults") or {}
        presets = cfg.get("presets") or {}
        raw = (cfg.get("pipes") or {}).get(hp_name, {})
        merged = copy.deepcopy(defaults)
        preset_name = raw.get("preset")
        if preset_name and preset_name in presets:
            merged = deep_merge(merged, presets[preset_name])
        return deep_merge(merged, raw)

    def _refresh_preset_combo_values(self) -> None:
        presets = sorted((self._get_cfg().get("presets") or {}).keys())
        self._cb_preset["values"] = [self._NO_PRESET_LABEL] + presets

    def _pipe_type_label(self, eff: dict[str, Any]) -> str:
        if self._active_mode == "empirical":
            pts = eff.get("dT_vs_Q") or []
            return f"{len(pts)} pts" if pts else "No pts"
        is_rect = pipe_shape(eff.get("dims") or {}) == "rounded_rect"
        if self._active_mode == "2d":
            return "2D Flat" if is_rect else "2D Circ"
        return "Rect" if is_rect else "Circ"

    def _apply_mode_visibility(self) -> None:
        mode = self._active_mode
        if mode == "empirical":
            self._grp_gm.grid_forget()
            self._emp_panel.show()
            self._frm_global_q0.grid(row=0, column=3, sticky="e")
            self._frm_ns_2d.grid_forget()
            self._frm_ns_1d.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(4, 2))
            self._cb_ns_adiab.configure(state="normal")
            self._btn_split_bulk.configure(text="Split Bulk NS (Evap / Adiab / Cond)...")
            self._grp_prev.configure(text="Live Physics Preview (Empirical dT(Q) Curve)")
        elif mode == "2d":
            self._emp_panel.hide()
            self._grp_gm.grid(row=1, column=0, sticky="ew", pady=(0, 6))
            self._frm_global_q0.grid_forget()
            self._frm_ns_1d.grid_forget()
            self._frm_ns_2d.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(4, 2))
            for w in (
                self._ent_L_evap,
                self._ent_L_adiab,
                self._ent_L_cond,
                self._ent_width,
                self._ent_height,
                self._ent_r_corner,
                self._chk_cfd_sharp_box,
                self._chk_include_axial,
            ):
                w.configure(state="disabled")
            self._btn_split_bulk.configure(text="Split Bulk NS (2D Faces)...")
            self._grp_prev.configure(text="Live Physics Preview (2D Face-Based -> Single Vapor Node)")
        else:
            self._emp_panel.hide()
            self._grp_gm.grid(row=1, column=0, sticky="ew", pady=(0, 6))
            self._frm_global_q0.grid_forget()
            self._frm_ns_2d.grid_forget()
            self._frm_ns_1d.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(4, 2))
            self._cb_ns_adiab.configure(state="normal")
            for w in (
                self._ent_L_evap,
                self._ent_L_adiab,
                self._ent_L_cond,
                self._ent_width,
                self._ent_height,
                self._ent_r_corner,
                self._chk_cfd_sharp_box,
                self._chk_include_axial,
            ):
                w.configure(state="normal")
            self._btn_split_bulk.configure(text="Split Bulk NS (Evap / Cond)...")
            self._grp_prev.configure(text="Live Physics Preview (Zuo & Faghri / Guo et al.)")
        if self._selected_pipe:
            self._update_ns_hint(self._selected_pipe)

    def _on_mode_changed(self) -> None:
        new_mode = self._var_mode.get()
        if new_mode == self._active_mode:
            return
        cfg = self._get_cfg()
        if self._selected_pipe and self._selected_pipe in (cfg.get("pipes") or {}):
            self._commit_current_pipe(refresh_tree=False)
        self._active_mode = new_mode
        cfg["mode"] = new_mode
        self._apply_mode_visibility()
        self._refresh_pipes_tree(select_name=self._selected_pipe, select_first=True)
        self._on_status(f"Calculation mode switched to '{new_mode}'.")

    def _refresh_pipes_tree(self, select_name: str | None = None, select_first: bool = False) -> None:
        prev_sel = select_name or self._selected_pipe
        for item in self._tree_pipes.get_children():
            self._tree_pipes.delete(item)

        pipes = self._get_cfg().get("pipes") or {}
        for hp_name, raw in pipes.items():
            eff = self._effective_pipe_dict(hp_name)
            enabled = bool(eff.get("enabled", True))
            on_str = "✓" if enabled else "—"
            preset_str = raw.get("preset") or "—"
            type_str = self._pipe_type_label(eff)
            ns_str = "Custom" if (raw.get("named_selections") or {}) else "Auto"
            self._tree_pipes.insert("", "end", iid=hp_name, values=(on_str, hp_name, preset_str, type_str, ns_str))

        children = self._tree_pipes.get_children()
        target = None
        if prev_sel and prev_sel in children:
            target = prev_sel
        elif select_first and children:
            target = children[0]

        if target:
            self._tree_pipes.selection_set(target)
            self._tree_pipes.focus(target)
            self._load_pipe_into_editor(target)
        else:
            self._selected_pipe = None
            self._var_preview_text.set("No heat pipes configured. Click '+ Add' or 'Auto-detect NS'.")

    def _on_pipe_selected(self, _event=None) -> None:
        sel = self._tree_pipes.selection()
        if not sel:
            return
        new_name = sel[0]
        if new_name == self._selected_pipe:
            return
        if self._selected_pipe and self._selected_pipe in (self._get_cfg().get("pipes") or {}):
            self._commit_current_pipe(refresh_tree=False)
            self._update_tree_row(self._selected_pipe)
        self._load_pipe_into_editor(new_name)

    def _update_tree_row(self, hp_name: str) -> None:
        if hp_name not in self._tree_pipes.get_children():
            return
        raw = (self._get_cfg().get("pipes") or {}).get(hp_name, {})
        eff = self._effective_pipe_dict(hp_name)
        on_str = "✓" if bool(eff.get("enabled", True)) else "—"
        preset_str = raw.get("preset") or "—"
        type_str = self._pipe_type_label(eff)
        ns_str = "Custom" if (raw.get("named_selections") or {}) else "Auto"
        self._tree_pipes.item(hp_name, values=(on_str, hp_name, preset_str, type_str, ns_str))

    def _load_pipe_into_editor(self, hp_name: str) -> None:
        self._loading_pipe = True
        try:
            self._selected_pipe = hp_name
            raw = (self._get_cfg().get("pipes") or {}).get(hp_name, {})
            eff = self._effective_pipe_dict(hp_name)
            dims = eff.get("dims") or {}
            mats = eff.get("materials") or {}
            ns = raw.get("named_selections") or {}

            self._var_pipe_name.set(hp_name)
            self._var_pipe_enabled.set(bool(eff.get("enabled", True)))
            preset = raw.get("preset")
            self._var_pipe_preset.set(preset if preset else self._NO_PRESET_LABEL)
            init_t = raw.get("initial_temperature")
            self._var_pipe_init_t.set("" if init_t is None else str(init_t))

            self._var_ns_evap.set(_format_ns_value(ns.get("evap", "")))
            self._var_ns_adiab.set(_format_ns_value(ns.get("adiab", "")))
            self._var_ns_cond.set(_format_ns_value(ns.get("cond", "")))
            self._var_ns_faces.set(_format_ns_value(ns.get("faces", "")))
            self._update_ns_hint(hp_name)

            shape = pipe_shape(dims)
            self._var_shape.set(shape)
            self._show_shape_frame(shape)

            self._var_L_evap.set(dim_to_mm_str(dims.get("L_evap", DEFAULT_ROUNDED_RECT_DIMS["L_evap"])))
            self._var_L_adiab.set(dim_to_mm_str(dims.get("L_adiab", DEFAULT_ROUNDED_RECT_DIMS["L_adiab"])))
            self._var_L_cond.set(dim_to_mm_str(dims.get("L_cond", DEFAULT_ROUNDED_RECT_DIMS["L_cond"])))

            self._var_width.set(dim_to_mm_str(dims.get("width", DEFAULT_ROUNDED_RECT_DIMS["width"])))
            self._var_height.set(dim_to_mm_str(dims.get("height", DEFAULT_ROUNDED_RECT_DIMS["height"])))
            rc_val = dims.get("r_corner", DEFAULT_ROUNDED_RECT_DIMS["r_corner"])
            self._var_r_corner.set("" if rc_val is None else dim_to_mm_str(rc_val))
            self._var_t_wall.set(dim_to_mm_str(dims.get("t_wall", DEFAULT_ROUNDED_RECT_DIMS["t_wall"])))
            self._var_t_wick.set(dim_to_mm_str(dims.get("t_wick", DEFAULT_ROUNDED_RECT_DIMS["t_wick"])))
            self._var_cfd_sharp_box.set(bool(dims.get("cfd_sharp_box", True)))

            self._var_r_wall_out.set(dim_to_mm_str(dims.get("r_wall_out", DEFAULT_CIRCULAR_DIMS["r_wall_out"])))
            self._var_r_wall_in.set(dim_to_mm_str(dims.get("r_wall_in", DEFAULT_CIRCULAR_DIMS["r_wall_in"])))
            self._var_r_vapor.set(dim_to_mm_str(dims.get("r_vapor", DEFAULT_CIRCULAR_DIMS["r_vapor"])))

            self._var_wall_k.set(str(mats.get("wall_k", 385.0)))
            self._var_k_wick_solid.set(str(mats.get("k_wick_solid", 385.0)))
            self._var_porosity.set(str(mats.get("porosity", 0.6)))
            self._var_fluid_k_const.set(str(mats.get("fluid_k_constant", 0.65)))
            if "include_axial" in eff:
                inc_ax_val = bool(eff["include_axial"])
            elif "include_axial_conduction" in eff:
                inc_ax_val = bool(eff["include_axial_conduction"])
            else:
                inc_ax_val = bool(eff.get("include_axial_adiabatic", True))
            self._var_include_axial.set(inc_ax_val)

            pts = mats.get("fluid_k_points")
            if pts:
                self._current_fluid_k_points = copy.deepcopy(pts)
                self._var_use_kl_curve.set(True)
            else:
                self._current_fluid_k_points = copy.deepcopy(
                    MATERIAL_TEMPLATES["Copper + Water (273-373 K)"]["fluid_k_points"]
                )
                self._var_use_kl_curve.set(False)
            self._update_kl_curve_info()

            self._emp_panel.load(eff.get("dT_vs_Q") or [], raw.get("initial_power"))
        finally:
            self._loading_pipe = False

        self.update_live_preview()

    def _update_ns_hint(self, hp_name: str) -> None:
        pat = self._get_ns_pattern()
        try:
            if self._active_mode == "2d":
                pat_2d = str(self._get_cfg().get("ns_2d_pattern") or "NS_{PIPE}")
                f_auto = pat_2d.format(PIPE=hp_name, pipe=hp_name.lower())
                self._var_ns_hint.set(
                    f"2D mode: select all active heat-exchange faces (e.g. top + bottom). "
                    f"Blank auto-resolves -> {f_auto} (or comma-separated NS names)."
                )
                return
            e = pat.format(PIPE=hp_name, pipe=hp_name.lower(), SEC="EVAP", sec="evap")
            a = pat.format(PIPE=hp_name, pipe=hp_name.lower(), SEC="ADIAB", sec="adiab")
            c = pat.format(PIPE=hp_name, pipe=hp_name.lower(), SEC="COND", sec="cond")
            if self._active_mode == "empirical":
                self._var_ns_hint.set(f"Empirical mode: Blank NS auto-resolves -> {e} / {a} (optional) / {c}")
            else:
                self._var_ns_hint.set(f"Blank NS auto-resolves via pattern -> {e} / {a} (optional) / {c}")
        except Exception:
            self._var_ns_hint.set("Blank NS auto-resolves via ns_pattern.")

    def _update_kl_curve_info(self) -> None:
        if self._var_use_kl_curve.get() and self._current_fluid_k_points:
            pts = sorted(self._current_fluid_k_points)
            self._var_kl_curve_info.set(f"Curve active: {len(pts)} pts ({pts[0][0]:.0f}–{pts[-1][0]:.0f} K)")
        else:
            self._var_kl_curve_info.set("Curve disabled (using constant fluid_k_const).")

    def _show_shape_frame(self, shape: str) -> None:
        if shape == "circle":
            self._frm_rect_dims.grid_forget()
            self._frm_circ_dims.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        else:
            self._frm_circ_dims.grid_forget()
            self._frm_rect_dims.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 0))

    def _on_shape_changed(self) -> None:
        shape = self._var_shape.get()
        self._show_shape_frame(shape)
        if not self._loading_pipe and self._selected_pipe:
            preset_name = self._var_pipe_preset.get()
            presets = self._get_cfg().get("presets") or {}
            if preset_name in presets:
                p_shape = pipe_shape((presets[preset_name] or {}).get("dims") or {})
                if p_shape != shape:
                    self._var_pipe_preset.set(self._NO_PRESET_LABEL)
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
        preset_name = self._var_pipe_preset.get()
        raw = self._get_cfg().setdefault("pipes", {}).setdefault(self._selected_pipe, {})
        if preset_name == self._NO_PRESET_LABEL:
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

    def _on_empirical_points_changed(self, commit: bool) -> None:
        if commit and self._selected_pipe:
            self._commit_current_pipe(refresh_tree=True)
        self.update_live_preview()

    def _on_editor_changed(self) -> None:
        if self._loading_pipe:
            return
        self._update_kl_curve_info()
        self.update_live_preview()

    def _collect_editor_dims_materials(self) -> tuple[dict[str, Any], dict[str, Any], bool]:
        shape = self._var_shape.get()
        dims: dict[str, Any] = {
            "L_evap": mm_entry_to_dim(self._var_L_evap.get()),
            "L_adiab": mm_entry_to_dim(self._var_L_adiab.get()) or "0mm",
            "L_cond": mm_entry_to_dim(self._var_L_cond.get()),
        }
        if shape == "circle":
            dims["r_wall_out"] = mm_entry_to_dim(self._var_r_wall_out.get())
            dims["r_wall_in"] = mm_entry_to_dim(self._var_r_wall_in.get())
            dims["r_vapor"] = mm_entry_to_dim(self._var_r_vapor.get())
        else:
            dims["width"] = mm_entry_to_dim(self._var_width.get())
            dims["height"] = mm_entry_to_dim(self._var_height.get())
            rc_str = mm_entry_to_dim(self._var_r_corner.get())
            if rc_str:
                dims["r_corner"] = rc_str
            dims["t_wall"] = mm_entry_to_dim(self._var_t_wall.get())
            dims["t_wick"] = mm_entry_to_dim(self._var_t_wick.get())
            dims["cfd_sharp_box"] = bool(self._var_cfd_sharp_box.get())

        def _parse_float(s: str, default: float) -> float:
            try:
                return float(s.strip())
            except Exception:
                return default

        mats: dict[str, Any] = {
            "wall_k": _parse_float(self._var_wall_k.get(), 385.0),
            "k_wick_solid": _parse_float(self._var_k_wick_solid.get(), 385.0),
            "porosity": _parse_float(self._var_porosity.get(), 0.6),
            "fluid_k_constant": _parse_float(self._var_fluid_k_const.get(), 0.65),
        }
        if self._var_use_kl_curve.get() and self._current_fluid_k_points:
            mats["fluid_k_points"] = copy.deepcopy(self._current_fluid_k_points)

        return dims, mats, bool(self._var_include_axial.get())

    def _commit_current_pipe(self, refresh_tree: bool = False, detach_preset: bool = False) -> None:
        if not self._selected_pipe:
            return
        cfg = self._get_cfg()
        pipes = cfg.setdefault("pipes", {})
        if self._selected_pipe not in pipes:
            return

        prev_raw = copy.deepcopy(pipes[self._selected_pipe])
        presets = cfg.get("presets") or {}
        preset_name = None if detach_preset else self._var_pipe_preset.get()
        if preset_name == self._NO_PRESET_LABEL or preset_name not in presets:
            preset_name = None

        entry: dict[str, Any] = {"enabled": bool(self._var_pipe_enabled.get())}

        init_t_str = self._var_pipe_init_t.get().strip()
        if init_t_str:
            try:
                entry["initial_temperature"] = float(init_t_str)
            except ValueError:
                entry["initial_temperature"] = init_t_str

        ns: dict[str, Any] = {}
        for key, var in (
            ("evap", self._var_ns_evap),
            ("adiab", self._var_ns_adiab),
            ("cond", self._var_ns_cond),
            ("faces", self._var_ns_faces),
        ):
            parsed_ns = _parse_ns_value(var.get())
            if parsed_ns:
                ns[key] = parsed_ns
        if ns:
            entry["named_selections"] = ns

        if self._active_mode == "empirical":
            for keep_k in ("dims", "materials", "include_axial_adiabatic"):
                if keep_k in prev_raw:
                    entry[keep_k] = prev_raw[keep_k]
            init_q_str = self._emp_panel.init_power_str()
            if init_q_str:
                try:
                    entry["initial_power"] = float(init_q_str)
                except ValueError:
                    entry["initial_power"] = init_q_str
            pts = self._emp_panel.points_copy()
            if preset_name is not None:
                entry["preset"] = preset_name
                base_pts = (presets[preset_name] or {}).get("dT_vs_Q") or []
                if pts != base_pts:
                    entry["dT_vs_Q"] = pts
            elif pts:
                entry["dT_vs_Q"] = pts
        else:
            for keep_k in ("dT_vs_Q", "initial_power"):
                if keep_k in prev_raw:
                    entry[keep_k] = prev_raw[keep_k]
            dims, mats, inc_ax = self._collect_editor_dims_materials()
            if preset_name is not None:
                p_dims = (presets[preset_name] or {}).get("dims")
                if p_dims and pipe_shape(p_dims) != pipe_shape(dims):
                    preset_name = None
                    self._var_pipe_preset.set(self._NO_PRESET_LABEL)
            if preset_name is not None:
                entry["preset"] = preset_name
                base = presets[preset_name]
                base_dims = base.get("dims") or {}
                diff_dims = {k: v for k, v in dims.items() if base_dims.get(k) != v}
                if diff_dims:
                    entry["dims"] = diff_dims
                base_mats = base.get("materials") or {}
                diff_mats = {k: v for k, v in mats.items() if base_mats.get(k) != v}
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

    # ------------------------------------------------------------------
    # Live Physics Preview
    # ------------------------------------------------------------------

    def update_live_preview(self) -> None:
        if not self._selected_pipe:
            self._var_preview_text.set("No pipe selected.")
            return
        if self._active_mode == "empirical":
            self._preview_empirical()
            return
        if self._active_mode == "2d":
            self._preview_2d()
            return
        self._preview_analytical_1d()

    def _preview_empirical(self) -> None:
        pts = self._emp_panel.points_copy()
        if not pts:
            self._var_preview_text.set(
                f"Pipe: {self._selected_pipe}   Mode: empirical (Evap / [Adiab] / Cond)\n"
                "No dT(Q) points configured yet. Add points, click 'Sample Curve', 'Paste (Excel)', or 'Import CSV'."
            )
            return
        try:
            pq_str = self._emp_panel.init_power_str()
            gq_str = self._var_global_init_q.get().strip().replace(",", ".")
            q0_raw = pq_str or gq_str or None
            temp_cfg = {
                "mode": "empirical",
                "initial_power": float(gq_str) if gq_str else None,
                "pipes": {
                    self._selected_pipe: {
                        "enabled": True,
                        "dT_vs_Q": pts,
                        "initial_power": float(q0_raw) if q0_raw else None,
                    }
                },
            }
            active, _ = normalize_pipe_configs(temp_cfg)
            curve = EmpiricalHeatPipeCurve(active[self._selected_pipe])
            q0 = curve.initial_power_w()
            s = curve.summary(q0)
            mono_note = "" if s["strictly_increasing_dt"] else "   [warn: dT not strictly increasing]"
            samples = sorted({s["Q_min"], q0, s["Q_max"]})
            sample_str = "   |   ".join(
                f"Q={q:.1f}W -> dT={curve.delta_t(q):.2f}K, R={fmt_sci(curve.r_total(q))} K/W"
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
                f"R_tot range: {fmt_sci(s['R_min'])} .. {fmt_sci(s['R_max'])} K/W",
                f"Initial Q0 = {s['Q_eval']:.2f} W   ->   dT(Q0) = {s['dT_eval']:.3f} K   |   "
                f"R_tot(Q0) = {fmt_sci(s['R_tot'])} K/W",
                f"Curve check: {sample_str}",
                split_line,
            ]
            self._var_preview_text.set("\n".join(lines))
        except Exception as exc:
            self._var_preview_text.set(f"[Invalid empirical curve] {exc}")

    def _preview_2d(self) -> None:
        try:
            dims, mats, _ = self._collect_editor_dims_materials()
            t_str = self._var_pipe_init_t.get().strip() or self._get_global_init_temp() or "350"
            t_eval = to_kelvin(t_str)
            res_2d = HeatPipe2DResistance({"dims": dims, "materials": mats})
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
            self._var_preview_text.set("\n".join(lines))
        except Exception as exc:
            self._var_preview_text.set(f"[Invalid 2D parameters] {exc}")

    def _preview_analytical_1d(self) -> None:
        try:
            dims, mats, inc_ax = self._collect_editor_dims_materials()
            t_str = self._var_pipe_init_t.get().strip() or self._get_global_init_temp() or "350"
            t_eval = to_kelvin(t_str)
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
            active, _ = normalize_pipe_configs(temp_cfg)
            res = HeatPipeResistance(active[self._selected_pipe])
            s = res.summary(t_eval)
            p_ratio = (s["P_real"] / s["P_cad"]) if s["P_cad"] > 0 else 1.0
            r_adiab_str = f"{fmt_sci(s['R_adiab'])} K/W" if s["R_adiab"] is not None else "— (2-sec)"
            r_wax_str = f"{fmt_sci(s['R_wall_ax'])} K/W" if s["R_wall_ax"] is not None else "off"
            r_kax_str = f"{fmt_sci(s['R_wick_ax'])} K/W" if s["R_wick_ax"] is not None else "off"
            lines = [
                f"Pipe: {self._selected_pipe}   Shape: {s['shape']}   "
                f"L = {s['L_evap'] * 1e3:.1f} / {s['L_adiab'] * 1e3:.1f} / {s['L_cond'] * 1e3:.1f} mm   "
                f"T_eval: {s['T_eval']:.1f} K ({s['T_eval'] - 273.15:.1f} °C)",
                f"k_l = {s['k_liquid']:.4f} W/mK   |   k_eff (Zuo Eq.21) = {s['k_eff']:.4f} W/mK",
                f"R_evap  = {fmt_sci(s['R_evap'])} K/W   |   R_adiab = {r_adiab_str}   |   "
                f"R_cond = {fmt_sci(s['R_cond'])} K/W",
                f"R_wall_ax = {r_wax_str}   |   R_wick_ax = {r_kax_str}   |   Vapor: single node",
                f"P_real / P_cad = {s['P_real'] * 1e3:.2f} / {s['P_cad'] * 1e3:.2f} mm ({p_ratio:.3f})   |   "
                f"A_wall = {s['A_wall'] * 1e6:.2f} mm²   A_wick = {s['A_wick'] * 1e6:.2f} mm²",
            ]
            self._var_preview_text.set("\n".join(lines))
        except Exception as exc:
            self._var_preview_text.set(f"[Invalid parameters] {exc}")

    # ------------------------------------------------------------------
    # Pipe, Preset & Bulk NS Operations
    # ------------------------------------------------------------------

    def _next_pipe_name(self, base: str = "HP") -> str:
        existing = set((self._get_cfg().get("pipes") or {}).keys())
        idx = 1
        while f"{base}{idx}" in existing:
            idx += 1
        return f"{base}{idx}"

    def _default_new_pipe_entry(self) -> dict[str, Any]:
        presets = self._get_cfg().get("presets") or {}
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
        self._get_cfg().setdefault("pipes", {})[name] = self._default_new_pipe_entry()
        self._refresh_pipes_tree(select_name=name)
        self._on_status(f"Added pipe '{name}'.")

    def clone_pipe(self) -> None:
        if not self._selected_pipe:
            return
        self._commit_current_pipe(refresh_tree=True)
        cfg = self._get_cfg()
        src = copy.deepcopy(cfg["pipes"][self._selected_pipe])
        src.pop("named_selections", None)
        name = self._next_pipe_name("HP")
        cfg["pipes"][name] = src
        self._refresh_pipes_tree(select_name=name)
        self._on_status(f"Cloned '{self._selected_pipe}' -> '{name}'.")

    def delete_pipe(self) -> None:
        if not self._selected_pipe:
            return
        target = self._selected_pipe
        pipes = self._get_cfg().get("pipes") or {}
        if target in pipes:
            del pipes[target]
        self._selected_pipe = None
        self._refresh_pipes_tree(select_first=True)
        self._on_status(f"Deleted pipe '{target}'.")

    def rename_pipe(self, new_name: str | None = None) -> None:
        if not self._selected_pipe:
            return
        old_name = self._selected_pipe
        target = (new_name if new_name is not None else self._var_pipe_name.get()).strip()
        if not target or target == old_name:
            return
        cfg = self._get_cfg()
        pipes = cfg.get("pipes") or {}
        if target in pipes:
            if self._show_dialogs:
                messagebox.showerror("Rename Pipe", f"Pipe '{target}' already exists.", parent=self._root)
            self._var_pipe_name.set(old_name)
            return
        self._commit_current_pipe(refresh_tree=False)
        cfg["pipes"] = {target if k == old_name else k: v for k, v in pipes.items()}
        self._selected_pipe = target
        self._refresh_pipes_tree(select_name=target)
        self._on_status(f"Renamed '{old_name}' -> '{target}'.")

    def toggle_pipe_enabled(self) -> None:
        if not self._selected_pipe:
            return
        self._var_pipe_enabled.set(not self._var_pipe_enabled.get())
        self._commit_current_pipe(refresh_tree=True)

    def apply_material_template(self, template_name: str | None = None) -> None:
        key = template_name or self._var_mat_template.get()
        tpl = MATERIAL_TEMPLATES.get(key)
        if not tpl:
            return
        self._loading_pipe = True
        try:
            self._var_wall_k.set(str(tpl["wall_k"]))
            self._var_k_wick_solid.set(str(tpl["k_wick_solid"]))
            self._var_porosity.set(str(tpl["porosity"]))
            self._var_fluid_k_const.set(str(tpl["fluid_k_constant"]))
            self._current_fluid_k_points = copy.deepcopy(tpl["fluid_k_points"])
            self._var_use_kl_curve.set(True)
            self._update_kl_curve_info()
        finally:
            self._loading_pipe = False
        self._commit_current_pipe(refresh_tree=True)
        self.update_live_preview()
        self._on_status(f"Applied material template '{key}'.")

    def save_to_preset(self, preset_name: str | None = None) -> None:
        if not self._selected_pipe:
            return
        target = preset_name or self._var_pipe_preset.get()
        if not target or target == self._NO_PRESET_LABEL:
            self.create_preset_dialog()
            return
        presets = self._get_cfg().setdefault("presets", {})
        if self._active_mode == "empirical":
            existing = copy.deepcopy(presets.get(target) or {})
            pts = self._emp_panel.points_copy()
            existing["dT_vs_Q"] = pts
            presets[target] = existing
            msg = f"Saved dT(Q) curve ({len(pts)} pts) to preset '{target}'."
        else:
            dims, mats, inc_ax = self._collect_editor_dims_materials()
            existing = copy.deepcopy(presets.get(target) or {})
            existing["include_axial_adiabatic"] = inc_ax
            existing["dims"] = copy.deepcopy(dims)
            existing["materials"] = copy.deepcopy(mats)
            presets[target] = existing
            msg = f"Saved geometry & materials to preset '{target}'."
        self._refresh_preset_combo_values()
        self._var_pipe_preset.set(target)
        self._commit_current_pipe(refresh_tree=True)
        self._on_status(msg)

    def create_preset_dialog(self, preset_name: str | None = None) -> None:
        if not self._selected_pipe:
            return
        name = preset_name
        if name is None:
            name = simpledialog.askstring(
                "New Preset", "Enter new preset name (e.g. cu_water_flat_15x4):", parent=self._root
            )
        if not name or not name.strip():
            return
        self.save_to_preset(preset_name=name.strip())

    def autodetect_pipes_from_ns(self) -> int:
        if not self._aedt_ns:
            msg = "No Named Selections loaded from AEDT. Click 'Refresh from AEDT' first."
            self._on_status(msg)
            if self._show_dialogs:
                messagebox.showinfo("Auto-detect from NS", msg, parent=self._root)
            return 0

        self._commit_current_pipe(refresh_tree=False)
        pattern = self._get_ns_pattern()
        discovered = discover_pipes_from_named_selections(self._aedt_ns, ns_pattern=pattern)
        if not discovered:
            msg = f"No complete (evap + cond) pipes matched pattern '{pattern}'."
            self._on_status(msg)
            if self._show_dialogs:
                messagebox.showinfo("Auto-detect from NS", msg, parent=self._root)
            return 0

        pipes = self._get_cfg().setdefault("pipes", {})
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
        self._on_status(f"Auto-detected {len(discovered)} pipe(s): {added} added, {updated} updated.")
        return len(discovered)

    def open_split_bulk_ns_dialog(self) -> None:
        """Open a modal dialog to split bulk Named Selections by owning 3D pipe body."""
        if self._busy:
            return

        is_2d = self._active_mode == "2d"
        dlg = tk.Toplevel(self._root)
        dlg.title("Split Bulk Named Selections by Pipe Body (2D)" if is_2d else "Split Bulk Named Selections by Pipe Body")
        dlg.configure(bg=self._get_theme_bg())
        dlg.transient(self._root)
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
            if not self._aedt_ns:
                hint_text += (
                    "\n(AEDT 2026.1 may not list unsaved Named Selections — type the exact name,\n"
                    "e.g. NS_HP_ALL, or click Refresh from AEDT first.)"
                )
        else:
            hint_text = (
                "Select or type one bulk Named Selection for all evaporator faces and one for all\n"
                "condenser faces. Faces are grouped automatically by their 3D pipe body."
            )
            if not self._aedt_ns:
                hint_text += (
                    "\n(AEDT 2026.1 may not list unsaved Named Selections — type their exact names,\n"
                    "e.g. NS_EVAP_ALL and NS_COND_ALL, or click Refresh from AEDT first.)"
                )

        ttk.Label(frm, text=hint_text, style="PyAEDT.Muted.TLabel", justify="left").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 10)
        )

        presets = sorted((self._get_cfg().get("presets") or {}).keys())
        auto_preset_label = "(Default / Auto)"
        var_preset = tk.StringVar(value=auto_preset_label)
        var_create_ns = tk.BooleanVar(value=True)
        var_replace = tk.BooleanVar(value=False)

        if is_2d:
            var_faces = tk.StringVar(
                value=_guess_bulk_ns(self._aedt_ns, "hp") or _guess_bulk_ns(self._aedt_ns, "face")
            )
            ttk.Label(frm, text="Bulk Active Faces NS:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=4)
            ttk.Combobox(frm, textvariable=var_faces, values=self._aedt_ns, style="PyAEDT.TCombobox", width=34).grid(
                row=1, column=1, sticky="ew", padx=(10, 0), pady=4
            )
            row_preset = 2
        else:
            var_evap = tk.StringVar(value=_guess_bulk_ns(self._aedt_ns, "evap"))
            var_cond = tk.StringVar(value=_guess_bulk_ns(self._aedt_ns, "cond"))
            var_adiab = tk.StringVar(value=_guess_bulk_ns(self._aedt_ns, "adiab"))

            ttk.Label(frm, text="Bulk Evaporator NS:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=4)
            ttk.Combobox(frm, textvariable=var_evap, values=self._aedt_ns, style="PyAEDT.TCombobox", width=34).grid(
                row=1, column=1, sticky="ew", padx=(10, 0), pady=4
            )

            ttk.Label(frm, text="Bulk Condenser NS:", style="PyAEDT.TLabel").grid(row=2, column=0, sticky="w", pady=4)
            ttk.Combobox(frm, textvariable=var_cond, values=self._aedt_ns, style="PyAEDT.TCombobox", width=34).grid(
                row=2, column=1, sticky="ew", padx=(10, 0), pady=4
            )

            ttk.Label(frm, text="Bulk Adiabatic NS (opt.):", style="PyAEDT.TLabel").grid(
                row=3, column=0, sticky="w", pady=4
            )
            ttk.Combobox(
                frm, textvariable=var_adiab, values=[""] + self._aedt_ns, style="PyAEDT.TCombobox", width=34, state="normal"
            ).grid(row=3, column=1, sticky="ew", padx=(10, 0), pady=4)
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
        ttk.Checkbutton(frm, text=create_lbl, variable=var_create_ns, style="PyAEDT.TCheckbutton").grid(
            row=row_preset + 1, column=0, columnspan=2, sticky="w", pady=(8, 2)
        )
        ttk.Checkbutton(
            frm, text="Replace existing pipe list in GUI", variable=var_replace, style="PyAEDT.TCheckbutton"
        ).grid(row=row_preset + 2, column=0, columnspan=2, sticky="w", pady=(2, 10))

        btns = ttk.Frame(frm, style="PyAEDT.TFrame")
        btns.grid(row=row_preset + 3, column=0, columnspan=2, sticky="e")

        def _on_ok() -> None:
            pr = var_preset.get()
            preset_val = None if pr == auto_preset_label else pr
            if is_2d:
                fc = var_faces.get().strip()
                if not fc:
                    if self._show_dialogs:
                        messagebox.showerror(
                            "Split Bulk NS",
                            "Please select or enter the bulk Active Faces Named Selection.",
                            parent=dlg,
                        )
                    return
                dlg.destroy()
                self._on_split_bulk_2d(fc, preset_val, bool(var_create_ns.get()), bool(var_replace.get()))
            else:
                ev = var_evap.get().strip()
                co = var_cond.get().strip()
                ad = var_adiab.get().strip()
                if not ev or not co:
                    if self._show_dialogs:
                        messagebox.showerror(
                            "Split Bulk NS",
                            "Please select both Evaporator and Condenser Named Selections.",
                            parent=dlg,
                        )
                    return
                dlg.destroy()
                self._on_split_bulk_1d(ev, co, ad or None, preset_val, bool(var_create_ns.get()), bool(var_replace.get()))

        ttk.Button(btns, text="Cancel", style="PyAEDT.TButton", command=dlg.destroy).pack(side="left", padx=(0, 6))
        ttk.Button(btns, text="Split & Import", style="PyAEDT.ActionLaunch.TButton", command=_on_ok).pack(side="left")
