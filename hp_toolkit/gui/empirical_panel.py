# -*- coding: utf-8 -*-
"""Self-contained Tkinter panel for editing and importing empirical dT(Q) curves.

Layer 3 GUI sub-panel: encapsulates the (Q, dT, dT_evap, R) Treeview, point
inputs, CSV/TXT file import, Excel clipboard paste, and sample curve loading
behind a narrow load/read interface.
"""

from __future__ import annotations

import copy
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from hp_toolkit.gui.theme import SAMPLE_EMPIRICAL_POINTS
from hp_toolkit.physics import parse_dt_vs_q_text


class EmpiricalCurvePanel:
    """Self-contained LabelFrame widget for empirical heat-pipe dT(Q) curves."""

    def __init__(
        self,
        parent: ttk.Frame,
        root: tk.Tk,
        get_initial_dir: Callable[[], str],
        on_points_changed: Callable[[bool], None],
        on_init_power_changed: Callable[[], None],
        on_status: Callable[[str], None],
        show_dialogs: bool = True,
    ) -> None:
        self._root = root
        self._get_initial_dir = get_initial_dir
        self._on_points_changed = on_points_changed
        self._on_init_power_changed = on_init_power_changed
        self._on_status = on_status
        self._show_dialogs = show_dialogs

        self._loading = False
        self._points: list[list[float]] = []

        self._var_pt_q = tk.StringVar(value="")
        self._var_pt_dt = tk.StringVar(value="")
        self._var_pt_dte = tk.StringVar(value="")
        self._var_pipe_init_q = tk.StringVar(value="")
        self._var_pipe_init_q.trace_add("write", lambda *_args: self._notify_init_q_changed())

        self._frame = ttk.LabelFrame(
            parent,
            text="Experimental Characteristic Curve dT(Q)  [Optional Adiabatic Split]",
            style="PyAEDT.TLabelframe",
            padding=8,
        )
        self._build_ui()

    def _notify_init_q_changed(self) -> None:
        if not self._loading:
            self._on_init_power_changed()

    def _build_ui(self) -> None:
        self._frame.grid_columnconfigure(0, weight=1)
        self._frame.grid_columnconfigure(1, weight=1)

        emp_tbl = ttk.Frame(self._frame, style="PyAEDT.TFrame")
        emp_tbl.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        emp_tbl.grid_rowconfigure(0, weight=1)
        emp_tbl.grid_columnconfigure(0, weight=1)

        self._tree_curve = ttk.Treeview(
            emp_tbl, columns=("q", "dt", "dte", "r"), show="headings", selectmode="browse", height=6
        )
        self._tree_curve.heading("q", text="Q (W)")
        self._tree_curve.heading("dt", text="dT (K/°C)")
        self._tree_curve.heading("dte", text="dT_e (opt)")
        self._tree_curve.heading("r", text="R (K/W)")
        self._tree_curve.column("q", width=70, anchor="e")
        self._tree_curve.column("dt", width=78, anchor="e")
        self._tree_curve.column("dte", width=78, anchor="e")
        self._tree_curve.column("r", width=84, anchor="e")

        sb_curve = ttk.Scrollbar(emp_tbl, orient="vertical", command=self._tree_curve.yview)
        self._tree_curve.configure(yscrollcommand=sb_curve.set)
        self._tree_curve.grid(row=0, column=0, sticky="nsew")
        sb_curve.grid(row=0, column=1, sticky="ns")
        self._tree_curve.bind("<<TreeviewSelect>>", self._on_curve_point_selected)

        emp_ctrl = ttk.Frame(self._frame, style="PyAEDT.TFrame")
        emp_ctrl.grid(row=0, column=1, sticky="nsew")
        emp_ctrl.grid_columnconfigure(1, weight=1)
        emp_ctrl.grid_columnconfigure(3, weight=1)
        emp_ctrl.grid_columnconfigure(5, weight=1)

        ttk.Label(emp_ctrl, text="Q (W):", style="PyAEDT.TLabel").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(emp_ctrl, textvariable=self._var_pt_q, style="PyAEDT.TEntry", width=7).grid(
            row=0, column=1, sticky="ew", padx=(4, 6), pady=2
        )
        ttk.Label(emp_ctrl, text="dT (K):", style="PyAEDT.TLabel").grid(row=0, column=2, sticky="w", pady=2)
        ttk.Entry(emp_ctrl, textvariable=self._var_pt_dt, style="PyAEDT.TEntry", width=7).grid(
            row=0, column=3, sticky="ew", padx=(4, 6), pady=2
        )
        ttk.Label(emp_ctrl, text="dT_e (opt):", style="PyAEDT.TLabel").grid(row=0, column=4, sticky="w", pady=2)
        ttk.Entry(emp_ctrl, textvariable=self._var_pt_dte, style="PyAEDT.TEntry", width=7).grid(
            row=0, column=5, sticky="ew", padx=(4, 0), pady=2
        )

        pt_btns = ttk.Frame(emp_ctrl, style="PyAEDT.TFrame")
        pt_btns.grid(row=1, column=0, columnspan=6, sticky="ew", pady=(6, 4))
        ttk.Button(
            pt_btns, text="+ Add / Update", style="PyAEDT.TButton", command=self.add_or_update_point
        ).pack(side="left", expand=True, fill="x", padx=(0, 3))
        ttk.Button(
            pt_btns, text="Delete Point", style="PyAEDT.TButton", command=self.delete_selected_point
        ).pack(side="left", expand=True, fill="x", padx=3)
        ttk.Button(pt_btns, text="Clear", style="PyAEDT.Danger.TButton", command=self.clear_points).pack(
            side="left", padx=(3, 0)
        )

        imp_btns = ttk.Frame(emp_ctrl, style="PyAEDT.TFrame")
        imp_btns.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(2, 6))
        ttk.Button(
            imp_btns, text="Import CSV / TXT...", style="PyAEDT.TButton", command=self.import_curve_dialog
        ).pack(side="left", expand=True, fill="x", padx=(0, 3))
        ttk.Button(
            imp_btns, text="Paste (Excel)", style="PyAEDT.TButton", command=self.paste_curve_from_clipboard
        ).pack(side="left", expand=True, fill="x", padx=3)
        ttk.Button(imp_btns, text="Sample Curve", style="PyAEDT.TButton", command=self.load_sample_curve).pack(
            side="left", padx=(3, 0)
        )

        q0_row = ttk.Frame(emp_ctrl, style="PyAEDT.TFrame")
        q0_row.grid(row=3, column=0, columnspan=6, sticky="ew", pady=(2, 4))
        ttk.Label(q0_row, text="Pipe Initial Q0 (W, blank=auto):", style="PyAEDT.TLabel").pack(side="left")
        ttk.Entry(q0_row, textvariable=self._var_pipe_init_q, style="PyAEDT.TEntry", width=10).pack(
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

    # ------------------------------------------------------------------
    # Narrow public interface
    # ------------------------------------------------------------------

    def show(self) -> None:
        self._frame.grid(row=1, column=0, sticky="ew", pady=(0, 6))

    def hide(self) -> None:
        self._frame.grid_forget()

    def load(self, raw_points: list, initial_power) -> None:
        self._loading = True
        try:
            self._var_pipe_init_q.set("" if initial_power is None else str(initial_power))
            parsed: list[list[float]] = []
            for p in raw_points or []:
                if len(p) >= 3 and p[2] is not None and str(p[2]).strip() != "":
                    parsed.append([float(p[0]), float(p[1]), float(p[2])])
                else:
                    parsed.append([float(p[0]), float(p[1])])
            self._points = sorted(parsed, key=lambda x: x[0])
            self._var_pt_q.set("")
            self._var_pt_dt.set("")
            self._var_pt_dte.set("")
            self._refresh_tree()
        finally:
            self._loading = False

    def points_copy(self) -> list[list[float]]:
        return copy.deepcopy(self._points)

    def init_power_str(self) -> str:
        return self._var_pipe_init_q.get().strip().replace(",", ".")

    # ------------------------------------------------------------------
    # Table & Import Actions
    # ------------------------------------------------------------------

    def _refresh_tree(self) -> None:
        for item in self._tree_curve.get_children():
            self._tree_curve.delete(item)
        for idx, pt in enumerate(self._points):
            q, dt = pt[0], pt[1]
            dte_str = f"{pt[2]:.4g}" if len(pt) >= 3 and pt[2] is not None else "auto"
            r_val = dt / q if q > 0 else 0.0
            self._tree_curve.insert("", "end", iid=str(idx), values=(f"{q:.3g}", f"{dt:.4g}", dte_str, f"{r_val:.4f}"))

    def _on_curve_point_selected(self, _event=None) -> None:
        sel = self._tree_curve.selection()
        if not sel:
            return
        try:
            idx = int(sel[0])
            pt = self._points[idx]
            self._var_pt_q.set(f"{pt[0]:g}")
            self._var_pt_dt.set(f"{pt[1]:g}")
            self._var_pt_dte.set(f"{pt[2]:g}" if len(pt) >= 3 and pt[2] is not None else "")
        except Exception:
            pass

    def set_points(self, points: list[list[float]], commit: bool = True) -> None:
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
        self._points = cleaned
        self._refresh_tree()
        self._on_points_changed(commit)

    def add_or_update_point(
        self,
        q_val: float | None = None,
        dt_val: float | None = None,
        dte_val: float | None = None,
    ) -> bool:
        try:
            q_str = str(q_val) if q_val is not None else self._var_pt_q.get().strip().replace(",", ".")
            dt_str = str(dt_val) if dt_val is not None else self._var_pt_dt.get().strip().replace(",", ".")
            dte_str = str(dte_val) if dte_val is not None else self._var_pt_dte.get().strip().replace(",", ".")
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
            self._on_status(f"Invalid point: {exc}")
            if self._show_dialogs:
                messagebox.showerror("Add / Update Point", str(exc), parent=self._root)
            return False

        new_row = [q, dt, dte] if dte is not None else [q, dt]
        updated = False
        new_pts = []
        for ex in self._points:
            if abs(ex[0] - q) < 1e-9:
                new_pts.append(new_row)
                updated = True
            else:
                new_pts.append(list(ex))
        if not updated:
            new_pts.append(new_row)
        self.set_points(new_pts, commit=True)
        self._var_pt_q.set("")
        self._var_pt_dt.set("")
        self._var_pt_dte.set("")
        dte_note = f", dT_e={dte:g} K" if dte is not None else ""
        self._on_status(f"{'Updated' if updated else 'Added'} point ({q:g} W, {dt:g} K{dte_note}).")
        return True

    def delete_selected_point(self) -> None:
        sel = self._tree_curve.selection()
        if not sel:
            return
        try:
            idx = int(sel[0])
            removed = self._points.pop(idx)
        except Exception:
            return
        self._refresh_tree()
        self._on_points_changed(True)
        self._on_status(f"Deleted point ({removed[0]:g} W, {removed[1]:g} K).")

    def clear_points(self) -> None:
        self._points = []
        self._refresh_tree()
        self._on_points_changed(True)
        self._on_status("Cleared dT(Q) curve points.")

    def load_sample_curve(self) -> None:
        self.set_points(copy.deepcopy(SAMPLE_EMPIRICAL_POINTS), commit=True)
        self._on_status(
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
        pts = parse_dt_vs_q_text(text)
        self.set_points(pts, commit=True)
        self._on_status(f"Imported {len(pts)} dT(Q) point(s) from {os.path.basename(path)}.")
        return len(pts)

    def import_curve_dialog(self) -> None:
        path = filedialog.askopenfilename(
            parent=self._root,
            title="Import dT(Q) Curve (CSV / TXT / TSV)",
            initialdir=self._get_initial_dir(),
            filetypes=[("Table files", "*.csv *.txt *.tsv"), ("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            self.import_curve_file(path)
        except Exception as exc:
            self._on_status(f"Import failed: {exc}")
            if self._show_dialogs:
                messagebox.showerror("Import dT(Q) Curve", f"Failed to import curve:\n{exc}", parent=self._root)

    def paste_curve_text(self, text: str) -> int:
        pts = parse_dt_vs_q_text(text)
        self.set_points(pts, commit=True)
        self._on_status(f"Pasted {len(pts)} dT(Q) point(s).")
        return len(pts)

    def paste_curve_from_clipboard(self) -> int:
        try:
            text = self._root.clipboard_get()
        except Exception as exc:
            msg = f"Clipboard is empty or unreadable: {exc}"
            self._on_status(msg)
            if self._show_dialogs:
                messagebox.showerror("Paste Curve", msg, parent=self._root)
            return 0
        try:
            return self.paste_curve_text(text)
        except Exception as exc:
            self._on_status(f"Paste failed: {exc}")
            if self._show_dialogs:
                messagebox.showerror("Paste Curve", f"Could not parse clipboard data:\n{exc}", parent=self._root)
            return 0
