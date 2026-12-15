# -*- coding: utf-8 -*-
"""Tab 2 ('Solver & Output') self-contained Tkinter panel.

Layer 3 GUI panel: encapsulates all solver setup, convergence, continuation,
and CSV output widgets & Tk variables behind a narrow load/commit interface.
"""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable


class SolverTab:
    """Self-contained Tkinter view for Icepak target, convergence, and CSV settings."""

    def __init__(
        self,
        parent: ttk.Frame,
        on_defaults_changed: Callable[[], None] | None = None,
    ) -> None:
        self._parent = parent
        self._on_defaults_changed = on_defaults_changed
        self._loading = False

        self._var_setup = tk.StringVar(value="Setup1")
        self._var_project = tk.StringVar(value="")
        self._var_design = tk.StringVar(value="")
        self._var_global_init_t = tk.StringVar(value="350")
        self._var_ns_pattern = tk.StringVar(value="NS_{SEC}_{PIPE}")
        self._var_n_max_iter = tk.StringVar(value="15")
        self._var_dT_tol = tk.StringVar(value="0.5")
        self._var_dQ_tol = tk.StringVar(value="1.0")
        self._var_relaxation = tk.StringVar(value="1.0")
        self._var_rebuild_dT_min = tk.StringVar(value="0.05")
        self._var_continue_prev = tk.BooleanVar(value=True)
        self._var_frozen_flow = tk.BooleanVar(value=True)
        self._var_out_log = tk.StringVar(value="results/iter_log.csv")
        self._var_out_summary = tk.StringVar(value="results/pipes_summary.csv")
        self._var_save_project = tk.BooleanVar(value=False)

        self._var_global_init_t.trace_add("write", lambda *_args: self._notify_defaults_changed())
        self._var_ns_pattern.trace_add("write", lambda *_args: self._notify_defaults_changed())

        self._build_ui()

    def _notify_defaults_changed(self) -> None:
        if not self._loading and self._on_defaults_changed is not None:
            self._on_defaults_changed()

    def _on_continue_prev_toggled(self) -> None:
        if not self._var_continue_prev.get() and self._var_frozen_flow.get():
            self._var_frozen_flow.set(False)

    def _on_frozen_flow_toggled(self) -> None:
        if self._var_frozen_flow.get() and not self._var_continue_prev.get():
            self._var_continue_prev.set(True)

    def _build_ui(self) -> None:
        self._parent.grid_columnconfigure(0, weight=1)
        self._parent.grid_columnconfigure(1, weight=1)

        grp_aedt = ttk.LabelFrame(
            self._parent, text="AEDT Target & Naming", style="PyAEDT.TLabelframe", padding=10
        )
        grp_aedt.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 10))
        grp_aedt.grid_columnconfigure(1, weight=1)

        ttk.Label(grp_aedt, text="Icepak Setup:", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w", pady=4)
        self._cb_setup = ttk.Combobox(grp_aedt, textvariable=self._var_setup, style="PyAEDT.TCombobox")
        self._cb_setup.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=4)

        ttk.Label(grp_aedt, text="Project (blank = active):", style="PyAEDT.TLabel").grid(
            row=1, column=0, sticky="w", pady=4
        )
        ttk.Entry(grp_aedt, textvariable=self._var_project, style="PyAEDT.TEntry").grid(
            row=1, column=1, sticky="ew", padx=(8, 0), pady=4
        )

        ttk.Label(grp_aedt, text="Design (blank = active):", style="PyAEDT.TLabel").grid(
            row=2, column=0, sticky="w", pady=4
        )
        ttk.Entry(grp_aedt, textvariable=self._var_design, style="PyAEDT.TEntry").grid(
            row=2, column=1, sticky="ew", padx=(8, 0), pady=4
        )

        ttk.Label(grp_aedt, text="Global Initial Temp (K):", style="PyAEDT.TLabel").grid(
            row=3, column=0, sticky="w", pady=4
        )
        ttk.Entry(grp_aedt, textvariable=self._var_global_init_t, style="PyAEDT.TEntry").grid(
            row=3, column=1, sticky="ew", padx=(8, 0), pady=4
        )

        ttk.Label(grp_aedt, text="NS Pattern:", style="PyAEDT.TLabel").grid(row=4, column=0, sticky="w", pady=4)
        ttk.Entry(grp_aedt, textvariable=self._var_ns_pattern, style="PyAEDT.TEntry").grid(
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
            variable=self._var_save_project,
            style="PyAEDT.TCheckbutton",
        ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(8, 0))

        grp_conv = ttk.LabelFrame(
            self._parent, text="Coupled Iteration & Convergence", style="PyAEDT.TLabelframe", padding=10
        )
        grp_conv.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=(0, 10))
        grp_conv.grid_columnconfigure(1, weight=1)

        conv_fields = [
            ("Max Iterations:", self._var_n_max_iter),
            ("dT Tolerance (K):", self._var_dT_tol),
            ("dQ Tolerance (W):", self._var_dQ_tol),
            ("Relaxation (0 < alpha <= 1):", self._var_relaxation),
            ("Min Rebuild dT (K):", self._var_rebuild_dT_min),
        ]
        for idx, (label, var) in enumerate(conv_fields):
            ttk.Label(grp_conv, text=label, style="PyAEDT.TLabel").grid(row=idx, column=0, sticky="w", pady=4)
            ttk.Entry(grp_conv, textvariable=var, style="PyAEDT.TEntry").grid(
                row=idx, column=1, sticky="ew", padx=(8, 0), pady=4
            )

        ttk.Checkbutton(
            grp_conv,
            text="Preserve mesh & continue from previous solution",
            variable=self._var_continue_prev,
            style="PyAEDT.TCheckbutton",
            command=self._on_continue_prev_toggled,
        ).grid(row=len(conv_fields), column=0, columnspan=2, sticky="w", pady=(8, 2))

        ttk.Checkbutton(
            grp_conv,
            text="Frozen flow after iteration 1 (energy only on iter ≥ 2)",
            variable=self._var_frozen_flow,
            style="PyAEDT.TCheckbutton",
            command=self._on_frozen_flow_toggled,
        ).grid(row=len(conv_fields) + 1, column=0, columnspan=2, sticky="w", pady=(2, 0))

        grp_out = ttk.LabelFrame(self._parent, text="CSV Outputs", style="PyAEDT.TLabelframe", padding=10)
        grp_out.grid(row=1, column=0, columnspan=2, sticky="ew")
        grp_out.grid_columnconfigure(1, weight=1)

        ttk.Label(grp_out, text="Iteration Log CSV:", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(grp_out, textvariable=self._var_out_log, style="PyAEDT.TEntry").grid(
            row=0, column=1, sticky="ew", padx=(8, 0), pady=4
        )

        ttk.Label(grp_out, text="Pipes Summary CSV:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(grp_out, textvariable=self._var_out_summary, style="PyAEDT.TEntry").grid(
            row=1, column=1, sticky="ew", padx=(8, 0), pady=4
        )

    def load_from_config(self, cfg: dict[str, Any]) -> None:
        self._loading = True
        try:
            self._var_setup.set(str(cfg.get("setup") or "Setup1"))
            self._var_project.set(str(cfg.get("project") or ""))
            self._var_design.set(str(cfg.get("design") or ""))
            self._var_global_init_t.set(str(cfg.get("initial_temperature", 350.0)))
            self._var_ns_pattern.set(str(cfg.get("ns_pattern", "NS_{SEC}_{PIPE}")))

            conv = cfg.get("convergence") or {}
            self._var_n_max_iter.set(str(conv.get("n_max_iter", 15)))
            self._var_dT_tol.set(str(conv.get("dT_tol", 0.5)))
            self._var_dQ_tol.set(str(conv.get("dQ_tol", 1.0)))
            self._var_relaxation.set(str(conv.get("relaxation", 1.0)))
            self._var_rebuild_dT_min.set(str(conv.get("rebuild_dT_min", 0.05)))
            frozen = bool(conv.get("frozen_flow", cfg.get("frozen_flow", True)))
            cont = bool(conv.get("continue_from_previous", cfg.get("continue_from_previous", True))) or frozen
            self._var_continue_prev.set(cont)
            self._var_frozen_flow.set(frozen)

            out = cfg.get("output") or {}
            self._var_out_log.set(str(out.get("log", "results/iter_log.csv")))
            self._var_out_summary.set(str(out.get("summary", "results/pipes_summary.csv")))
            self._var_save_project.set(bool(cfg.get("save_project", False)))
        finally:
            self._loading = False

    def commit_to_config(self, cfg: dict[str, Any]) -> None:
        proj = self._var_project.get().strip()
        des = self._var_design.get().strip()
        cfg["project"] = proj if proj else None
        cfg["design"] = des if des else None
        cfg["setup"] = self._var_setup.get().strip() or "Setup1"
        cfg["ns_pattern"] = self._var_ns_pattern.get().strip() or "NS_{SEC}_{PIPE}"
        try:
            cfg["initial_temperature"] = float(self._var_global_init_t.get().strip())
        except ValueError:
            cfg["initial_temperature"] = self._var_global_init_t.get().strip() or 350.0

        conv = cfg.setdefault("convergence", {})
        conv["n_max_iter"] = int(float(self._var_n_max_iter.get().strip() or 15))
        conv["dT_tol"] = float(self._var_dT_tol.get().strip() or 0.5)
        conv["dQ_tol"] = float(self._var_dQ_tol.get().strip() or 1.0)
        conv["relaxation"] = float(self._var_relaxation.get().strip() or 1.0)
        conv["rebuild_dT_min"] = float(self._var_rebuild_dT_min.get().strip() or 0.05)
        frozen = bool(self._var_frozen_flow.get())
        cont = bool(self._var_continue_prev.get()) or frozen
        conv["continue_from_previous"] = cont
        conv["frozen_flow"] = frozen

        out = cfg.setdefault("output", {})
        out["log"] = self._var_out_log.get().strip() or "results/iter_log.csv"
        out["summary"] = self._var_out_summary.get().strip() or "results/pipes_summary.csv"
        cfg["save_project"] = bool(self._var_save_project.get())

    def set_aedt_setups(self, setups: list[str]) -> None:
        self._cb_setup["values"] = setups
        if setups and self._var_setup.get() not in setups:
            self._var_setup.set(setups[0])

    def target_design(self) -> tuple[str | None, str | None]:
        proj = self._var_project.get().strip() or None
        des = self._var_design.get().strip() or None
        return proj, des

    def ns_pattern(self) -> str:
        return self._var_ns_pattern.get().strip() or "NS_{SEC}_{PIPE}"

    def global_init_temp_str(self) -> str:
        return self._var_global_init_t.get().strip()

    def summary_csv_path(self, cfg: dict[str, Any], base_dir: str) -> str:
        out_cfg = cfg.get("output") or {}
        rel = out_cfg.get("summary", "results/pipes_summary.csv")
        return rel if os.path.isabs(rel) else os.path.join(base_dir, rel)
