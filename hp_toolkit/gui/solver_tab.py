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
        self._var_conv_copy_base = tk.BooleanVar(value=True)
        self._var_conv_max_iter = tk.StringVar(value="")
        self._var_conv_flow = tk.StringVar(value="")
        self._var_conv_energy = tk.StringVar(value="")
        self._var_conv_tke = tk.StringVar(value="")
        self._var_conv_tdr = tk.StringVar(value="")
        self._var_conv_sdr = tk.StringVar(value="")
        self._var_conv_do = tk.StringVar(value="")
        self._var_mesh_enabled = tk.BooleanVar(value=False)
        self._var_mesh_target = tk.StringVar(value="objects")
        self._var_mesh_min_level = tk.StringVar(value="1")
        self._var_mesh_max_level = tk.StringVar(value="2")
        self._var_mesh_op_name = tk.StringVar(value="_HP_Network_Mesh")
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

        grp_iter = ttk.LabelFrame(
            self._parent,
            text="Iteration Setup Convergence Criteria",
            style="PyAEDT.TLabelframe",
            padding=10,
        )
        grp_iter.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        grp_iter.grid_columnconfigure(1, weight=1)
        grp_iter.grid_columnconfigure(3, weight=1)

        criteria_specs = self._convergence_criteria_specs()
        split_idx = (len(criteria_specs) + 1) // 2
        for idx, (_short, label, var) in enumerate(criteria_specs):
            col_offset = 0 if idx < split_idx else 2
            row_idx = idx if idx < split_idx else idx - split_idx
            lbl_padx = (0, 0) if col_offset == 0 else (16, 0)
            ttk.Label(grp_iter, text=label, style="PyAEDT.TLabel").grid(
                row=row_idx, column=col_offset, sticky="w", padx=lbl_padx, pady=3
            )
            ttk.Entry(grp_iter, textvariable=var, style="PyAEDT.TEntry").grid(
                row=row_idx, column=col_offset + 1, sticky="ew", padx=(8, 0), pady=3
            )

        ttk.Checkbutton(
            grp_iter,
            text="Copy criteria from base setup (blank = inherited from base)",
            variable=self._var_conv_copy_base,
            style="PyAEDT.TCheckbutton",
        ).grid(row=split_idx, column=0, columnspan=4, sticky="w", pady=(6, 0))

        grp_mesh = ttk.LabelFrame(
            self._parent,
            text="Pipe Mesh Refinement (Icepak MLM, Build Only / Build & Solve)",
            style="PyAEDT.TLabelframe",
            padding=10,
        )
        grp_mesh.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        grp_mesh.grid_columnconfigure(1, weight=1)
        grp_mesh.grid_columnconfigure(3, weight=1)

        ttk.Checkbutton(
            grp_mesh,
            text="Apply MLM mesh refinement to heat pipes on Build (untouched in Solve Only)",
            variable=self._var_mesh_enabled,
            style="PyAEDT.TCheckbutton",
        ).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 6))

        ttk.Label(grp_mesh, text="Target:", style="PyAEDT.TLabel").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Combobox(
            grp_mesh,
            textvariable=self._var_mesh_target,
            values=["objects", "faces"],
            state="readonly",
            style="PyAEDT.TCombobox",
        ).grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=3)

        ttk.Label(grp_mesh, text="Op Name:", style="PyAEDT.TLabel").grid(
            row=1, column=2, sticky="w", padx=(16, 0), pady=3
        )
        ttk.Entry(grp_mesh, textvariable=self._var_mesh_op_name, style="PyAEDT.TEntry").grid(
            row=1, column=3, sticky="ew", padx=(8, 0), pady=3
        )

        ttk.Label(grp_mesh, text="MLM Min Level (0-5):", style="PyAEDT.TLabel").grid(
            row=2, column=0, sticky="w", pady=3
        )
        ttk.Entry(grp_mesh, textvariable=self._var_mesh_min_level, style="PyAEDT.TEntry").grid(
            row=2, column=1, sticky="ew", padx=(8, 0), pady=3
        )

        ttk.Label(grp_mesh, text="MLM Max Level (0-5):", style="PyAEDT.TLabel").grid(
            row=2, column=2, sticky="w", padx=(16, 0), pady=3
        )
        ttk.Entry(grp_mesh, textvariable=self._var_mesh_max_level, style="PyAEDT.TEntry").grid(
            row=2, column=3, sticky="ew", padx=(8, 0), pady=3
        )

        grp_out = ttk.LabelFrame(self._parent, text="CSV Outputs", style="PyAEDT.TLabelframe", padding=10)
        grp_out.grid(row=3, column=0, columnspan=2, sticky="ew")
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

            iter_conv = conv.get("iter_setup_convergence") or {}
            self._var_conv_copy_base.set(bool(iter_conv.get("copy_from_base", True)))
            conv_crit = iter_conv.get("criteria") or {}
            for short, _label, var in self._convergence_criteria_specs():
                val = conv_crit.get(short)
                var.set("" if val is None else str(val))

            out = cfg.get("output") or {}
            self._var_out_log.set(str(out.get("log", "results/iter_log.csv")))
            self._var_out_summary.set(str(out.get("summary", "results/pipes_summary.csv")))
            self._var_save_project.set(bool(cfg.get("save_project", False)))

            mesh_cfg = cfg.get("mesh_refinement") or {}
            self._var_mesh_enabled.set(bool(mesh_cfg.get("enabled", False)))
            target_val = str(mesh_cfg.get("target") or "objects").strip().lower()
            self._var_mesh_target.set(target_val if target_val in ("objects", "faces") else "objects")
            self._var_mesh_min_level.set(str(mesh_cfg.get("min_level", 1)))
            self._var_mesh_max_level.set(str(mesh_cfg.get("max_level", 2)))
            self._var_mesh_op_name.set(str(mesh_cfg.get("name") or "_HP_Network_Mesh"))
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

        iter_conv = conv.setdefault("iter_setup_convergence", {})
        iter_conv["copy_from_base"] = bool(self._var_conv_copy_base.get())
        conv_crit = iter_conv.setdefault("criteria", {})
        for short, _label, var in self._convergence_criteria_specs():
            txt = var.get().strip()
            if not txt:
                conv_crit[short] = None
            elif short == "Max Iterations":
                parsed = int(float(txt))
                if parsed <= 0:
                    raise ValueError("Solver Max Iterations must be a positive integer.")
                conv_crit[short] = parsed
            else:
                conv_crit[short] = txt

        out = cfg.setdefault("output", {})
        out["log"] = self._var_out_log.get().strip() or "results/iter_log.csv"
        out["summary"] = self._var_out_summary.get().strip() or "results/pipes_summary.csv"
        cfg["save_project"] = bool(self._var_save_project.get())

        min_lvl = int(float(self._var_mesh_min_level.get().strip() or 1))
        max_lvl = int(float(self._var_mesh_max_level.get().strip() or 2))
        if min_lvl < 0 or max_lvl < 0 or min_lvl > 5 or max_lvl > 5 or min_lvl > max_lvl:
            raise ValueError(
                f"Pipe Mesh Refinement levels must satisfy 0 <= min_level <= max_level <= 5 "
                f"(got min={min_lvl}, max={max_lvl})."
            )
        target_val = self._var_mesh_target.get().strip().lower() or "objects"
        cfg["mesh_refinement"] = {
            "enabled": bool(self._var_mesh_enabled.get()),
            "target": target_val if target_val in ("objects", "faces") else "objects",
            "min_level": min_lvl,
            "max_level": max_lvl,
            "name": self._var_mesh_op_name.get().strip() or "_HP_Network_Mesh",
        }

    def _convergence_criteria_specs(self) -> list[tuple[str, str, tk.StringVar]]:
        """Short AEDT criterion names paired with GUI labels and Tk entry variables."""
        return [
            ("Max Iterations", "Solver Max Iterations:", self._var_conv_max_iter),
            ("Flow", "Flow:", self._var_conv_flow),
            ("Energy", "Energy:", self._var_conv_energy),
            ("Discrete Ordinates", "Discrete Ordinates:", self._var_conv_do),
            ("Turbulent Kinetic Energy", "Turbulent Kinetic Energy:", self._var_conv_tke),
            ("Turbulent Dissipation Rate", "Turbulent Dissipation Rate:", self._var_conv_tdr),
            ("Specific Dissipation Rate", "Specific Dissipation Rate:", self._var_conv_sdr),
        ]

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
