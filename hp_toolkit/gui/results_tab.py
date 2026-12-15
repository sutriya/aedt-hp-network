# -*- coding: utf-8 -*-
"""Tab 3 ('Run & Results') self-contained Tkinter panel.

Layer 3 GUI panel: owns the ensemble summary banner, per-pipe results table,
live execution log console, and CSV summary loader behind a narrow interface.
"""

from __future__ import annotations

import csv
import os
import tkinter as tk
from tkinter import ttk
from typing import Any

from hp_toolkit.gui.theme import fmt_num, fmt_sci


class ResultsTab:
    """Self-contained Tkinter view for ensemble summary, pipe results, and execution logs."""

    def __init__(self, parent: ttk.Frame) -> None:
        self._parent = parent
        self._var_ensemble_summary = tk.StringVar(
            value="No solve results yet. Click 'Build Only', 'Solve Only', or 'Build & Solve (Iterate)'."
        )
        self._build_ui()

    def _build_ui(self) -> None:
        self._parent.grid_rowconfigure(1, weight=1)
        self._parent.grid_rowconfigure(2, weight=1)
        self._parent.grid_columnconfigure(0, weight=1)

        banner = ttk.Frame(self._parent, style="PyAEDT.TFrame", padding=(4, 2, 4, 6))
        banner.grid(row=0, column=0, sticky="ew")
        ttk.Label(banner, textvariable=self._var_ensemble_summary, style="PyAEDT.TLabel").pack(side="left")

        grp_res = ttk.LabelFrame(self._parent, text="Per-Pipe Summary", style="PyAEDT.TLabelframe", padding=6)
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
        self._tree_results = ttk.Treeview(grp_res, columns=res_cols, show="headings", height=8)
        for col, (title, width) in headings.items():
            self._tree_results.heading(col, text=title)
            self._tree_results.column(col, width=width, anchor="center" if col != "pipe" else "w")
        self._tree_results.tag_configure("reverse", foreground="#CF222E")
        self._tree_results.tag_configure("dryout", foreground="#D97706")

        sb_res = ttk.Scrollbar(grp_res, orient="vertical", command=self._tree_results.yview)
        self._tree_results.configure(yscrollcommand=sb_res.set)
        self._tree_results.grid(row=0, column=0, sticky="nsew")
        sb_res.grid(row=0, column=1, sticky="ns")

        grp_log = ttk.LabelFrame(self._parent, text="Live Execution Log", style="PyAEDT.TLabelframe", padding=6)
        grp_log.grid(row=2, column=0, sticky="nsew")
        grp_log.grid_rowconfigure(0, weight=1)
        grp_log.grid_columnconfigure(0, weight=1)

        self._txt_log = tk.Text(
            grp_log,
            height=12,
            wrap="word",
            font=("Consolas", 9),
            relief="flat",
            borderwidth=0,
            state="disabled",
        )
        sb_log = ttk.Scrollbar(grp_log, orient="vertical", command=self._txt_log.yview)
        self._txt_log.configure(yscrollcommand=sb_log.set)
        self._txt_log.grid(row=0, column=0, sticky="nsew")
        sb_log.grid(row=0, column=1, sticky="ns")

        log_bar = ttk.Frame(grp_log, style="PyAEDT.TFrame")
        log_bar.grid(row=1, column=0, columnspan=2, sticky="e", pady=(4, 0))
        ttk.Button(log_bar, text="Clear Log", style="PyAEDT.TButton", command=self.clear_log).pack(side="right")

    def apply_theme(self, colors: dict[str, str]) -> None:
        self._txt_log.configure(
            bg=colors["pane_bg"],
            fg=colors["text"],
            insertbackground=colors["text"],
            selectbackground=colors["button_active_bg"],
            selectforeground=colors["text"],
        )

    def append_log(self, msg: str) -> None:
        self._txt_log.configure(state="normal")
        self._txt_log.insert("end", msg + "\n")
        self._txt_log.see("end")
        self._txt_log.configure(state="disabled")

    def clear_log(self) -> None:
        self._txt_log.configure(state="normal")
        self._txt_log.delete("1.0", "end")
        self._txt_log.configure(state="disabled")

    def set_summary_message(self, text: str) -> None:
        self._var_ensemble_summary.set(text)

    def populate_results(self, rows: list[dict[str, Any]]) -> None:
        for item in self._tree_results.get_children():
            self._tree_results.delete(item)

        if not rows:
            self._var_ensemble_summary.set("Run finished (no solved pipe rows — e.g. Build Only).")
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
            self._tree_results.insert(
                "",
                "end",
                values=(
                    r.get("pipe", ""),
                    r.get("shape", ""),
                    "✓" if conv else "✗",
                    fmt_num(r.get("T_evap_C"), 2),
                    fmt_num(r.get("T_adiab_C"), 2),
                    fmt_num(r.get("T_cond_C"), 2),
                    fmt_num(r.get("T_vapor_C"), 2),
                    fmt_num(r.get("Q_evap_W"), 2),
                    fmt_num(r.get("Q_adiab_W"), 2),
                    fmt_num(r.get("Q_cond_W"), 2),
                    fmt_sci(r.get("R_eff_KW")),
                    fmt_num(r.get("k_eff"), 3),
                ),
                tags=tags,
            )

        rev_note = f"  |  ⚠ Reverse flow: {n_rev}" if n_rev else ""
        dry_note = f"  |  ⚠ Q > Q_max (dryout): {n_dryout}" if n_dryout else ""
        self._var_ensemble_summary.set(
            f"Active pipes: {len(rows)}   |   Converged: {n_conv}/{len(rows)}   |   "
            f"ΣQ_evap = {tot_qe:.2f} W, ΣQ_adiab = {tot_qa:+.2f} W, ΣQ_cond = {tot_qc:.2f} W{rev_note}{dry_note}"
        )

    def load_summary_csv(self, csv_path: str) -> None:
        if not os.path.isfile(csv_path):
            return
        try:
            with open(csv_path, "r", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            if rows:
                self.populate_results(rows)
        except Exception:
            pass
