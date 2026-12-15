#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
hp_network_gui.py
=================
Native Ansys-themed Tkinter/ttk GUI toolkit for ``hp_network.py``.

Layer 4 application coordinator: composes the three self-contained tab panels
(``PipesTab``, ``SolverTab``, ``ResultsTab``) and ``ThemeController`` into the
root window, manages JSON load/save, and dispatches background AEDT worker
threads through a thread-safe queue.

Designed to be launched directly from an active Ansys AEDT Icepak session via:
    Automation -> Run PyAEDT Script  (select ``hp_network_gui.py``)
or pinned via:
    Automation -> Extension Manager -> Custom
"""

from __future__ import annotations

import copy
import json
import os
import queue
import sys
import threading
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, ttk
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

import hp_network as hp_solver  # noqa: E402
from hp_toolkit.aedt_cad import (  # noqa: E402
    inspect_active_design,
    inspect_and_split_bulk_2d_ns,
    inspect_and_split_bulk_ns,
)
from hp_toolkit.config import load_config  # noqa: E402
from hp_toolkit.gui.pipes_tab import PipesTab  # noqa: E402
from hp_toolkit.gui.results_tab import ResultsTab  # noqa: E402
from hp_toolkit.gui.solver_tab import SolverTab  # noqa: E402
from hp_toolkit.gui.theme import ThemeController, default_config  # noqa: E402


class HPNetworkGUI:
    """Top-level Tkinter window coordinating tabs, JSON config I/O, and AEDT workers."""

    def __init__(
        self,
        config_path: str | None = None,
        auto_refresh_aedt: bool = True,
        show_dialogs: bool = True,
    ) -> None:
        self._show_dialogs = show_dialogs
        self._busy = False
        self._msg_queue: queue.Queue[tuple] = queue.Queue()
        self._poll_id: str | None = None

        if config_path is None:
            self._config_path = os.path.join(_SCRIPT_DIR, "hp_config.json")
        else:
            self._config_path = os.path.abspath(config_path)

        if os.path.isfile(self._config_path):
            try:
                self._cfg = load_config(self._config_path)
            except Exception:
                self._cfg = default_config()
        else:
            self._cfg = default_config()

        self._root = tk.Tk()
        self._root.title("HP-Network — Icepak Heat-Pipe Toolkit")
        self._root.geometry("1120x740")
        self._root.minsize(960, 640)
        self._root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._theme = ThemeController(self._root)
        self._var_aedt_status = tk.StringVar(value="AEDT: not queried")
        self._var_config_label = tk.StringVar(value=os.path.basename(self._config_path))
        self._var_status = tk.StringVar(value="Ready.")

        self._build_ui()
        self.apply_theme(self._theme.theme_name())

        self._solver_tab.load_from_config(self._cfg)
        self._pipes_tab.load_from_config(self._cfg, select_first=True)
        self._load_existing_summary_csv()

        self._poll_id = self._root.after(80, self._poll_queue)
        if auto_refresh_aedt:
            self._root.after(150, self.refresh_from_aedt)

    # ------------------------------------------------------------------
    # Window & Tab Assembly
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self._root.grid_rowconfigure(1, weight=1)
        self._root.grid_columnconfigure(0, weight=1)

        top = ttk.Frame(self._root, style="PyAEDT.TFrame", padding=(10, 8, 10, 4))
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)

        ttk.Label(top, text="HP-Network Toolkit", style="PyAEDT.Title.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 12)
        )

        status_wrap = ttk.Frame(top, style="PyAEDT.TFrame")
        status_wrap.grid(row=0, column=1, sticky="w")
        ttk.Label(status_wrap, textvariable=self._var_aedt_status, style="PyAEDT.Muted.TLabel").pack(
            side="left", padx=(0, 12)
        )
        ttk.Label(status_wrap, textvariable=self._var_config_label, style="PyAEDT.Muted.TLabel").pack(side="left")

        btns_top = ttk.Frame(top, style="PyAEDT.TFrame")
        btns_top.grid(row=0, column=2, sticky="e")

        self._btn_refresh = ttk.Button(
            btns_top, text="Refresh from AEDT", style="PyAEDT.TButton", command=self.refresh_from_aedt
        )
        self._btn_refresh.pack(side="left", padx=3)

        self._btn_load = ttk.Button(
            btns_top, text="Load JSON", style="PyAEDT.TButton", command=self.load_json_dialog
        )
        self._btn_load.pack(side="left", padx=3)

        self._btn_save = ttk.Button(
            btns_top, text="Save JSON", style="PyAEDT.TButton", command=self.save_json_dialog
        )
        self._btn_save.pack(side="left", padx=3)

        self._btn_theme = ttk.Button(
            btns_top,
            text=self._theme.toggle_button_label(),
            style="PyAEDT.TButton",
            command=self.toggle_theme,
            width=9,
        )
        self._btn_theme.pack(side="left", padx=(3, 0))

        self._notebook = ttk.Notebook(self._root)
        self._notebook.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)

        tab_pipes_frame = ttk.Frame(self._notebook, style="PyAEDT.TFrame", padding=8)
        tab_solver_frame = ttk.Frame(self._notebook, style="PyAEDT.TFrame", padding=12)
        self._tab_run_frame = ttk.Frame(self._notebook, style="PyAEDT.TFrame", padding=8)

        self._notebook.add(tab_pipes_frame, text="Pipes & Geometry")
        self._notebook.add(tab_solver_frame, text="Solver & Output")
        self._notebook.add(self._tab_run_frame, text="Run & Results")

        self._solver_tab = SolverTab(tab_solver_frame, on_defaults_changed=self._on_solver_defaults_changed)
        self._results_tab = ResultsTab(self._tab_run_frame)
        self._pipes_tab = PipesTab(
            parent=tab_pipes_frame,
            root=self._root,
            get_cfg=lambda: self._cfg,
            get_ns_pattern=self._solver_tab.ns_pattern,
            get_global_init_temp=self._solver_tab.global_init_temp_str,
            get_config_dir=lambda: os.path.dirname(self._config_path) or _SCRIPT_DIR,
            get_theme_bg=lambda: self._theme.current_palette()["widget_bg"],
            on_status=self._set_status,
            on_split_bulk_1d=self.split_bulk_ns_async,
            on_split_bulk_2d=self.split_bulk_2d_ns_async,
            show_dialogs=self._show_dialogs,
        )

        bottom = ttk.Frame(self._root, style="PyAEDT.TFrame", padding=(10, 6, 10, 10))
        bottom.grid(row=2, column=0, sticky="ew")
        bottom.grid_columnconfigure(0, weight=1)

        ttk.Label(bottom, textvariable=self._var_status, style="PyAEDT.Muted.TLabel").grid(row=0, column=0, sticky="w")

        self._progress = ttk.Progressbar(
            bottom, mode="indeterminate", length=150, style="PyAEDT.Horizontal.TProgressbar"
        )
        self._progress.grid(row=0, column=1, padx=10)

        self._btn_build_only = ttk.Button(
            bottom,
            text="Build Only",
            style="PyAEDT.TButton",
            command=lambda: self.start_run(build_only=True, solve_only=False),
        )
        self._btn_build_only.grid(row=0, column=2, padx=(0, 6))

        self._btn_solve_only = ttk.Button(
            bottom,
            text="Solve Only",
            style="PyAEDT.TButton",
            command=lambda: self.start_run(build_only=False, solve_only=True),
        )
        self._btn_solve_only.grid(row=0, column=3, padx=(0, 6))

        self._btn_solve = ttk.Button(
            bottom,
            text="Build & Solve (Iterate)",
            style="PyAEDT.ActionLaunch.TButton",
            command=lambda: self.start_run(build_only=False, solve_only=False),
        )
        self._btn_solve.grid(row=0, column=4)

    def _on_solver_defaults_changed(self) -> None:
        if hasattr(self, "_pipes_tab"):
            self._pipes_tab.refresh_live_preview()

    def _set_status(self, text: str) -> None:
        self._var_status.set(text)

    def apply_theme(self, theme_name: str) -> None:
        colors = self._theme.apply(theme_name)
        self._btn_theme.configure(text=self._theme.toggle_button_label())
        self._results_tab.apply_theme(colors)

    def toggle_theme(self) -> None:
        colors = self._theme.toggle()
        self._btn_theme.configure(text=self._theme.toggle_button_label())
        self._results_tab.apply_theme(colors)

    # ------------------------------------------------------------------
    # JSON Config I/O
    # ------------------------------------------------------------------

    def sync_all_to_cfg(self) -> dict[str, Any]:
        """Commit active pipe editor and solver settings into the in-memory config dict."""
        self._pipes_tab.commit_to_config(self._cfg)
        self._solver_tab.commit_to_config(self._cfg)
        return self._cfg

    def load_json(self, path: str) -> None:
        self._cfg = load_config(path)
        self._config_path = os.path.abspath(path)
        self._var_config_label.set(os.path.basename(self._config_path))
        self._solver_tab.load_from_config(self._cfg)
        self._pipes_tab.load_from_config(self._cfg, select_first=True)
        self._load_existing_summary_csv()
        self._set_status(f"Loaded config: {self._config_path}")

    def load_json_dialog(self) -> None:
        path = filedialog.askopenfilename(
            parent=self._root,
            title="Load hp_config.json",
            initialdir=os.path.dirname(self._config_path) or _SCRIPT_DIR,
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            self.load_json(path)
        except Exception as exc:
            if self._show_dialogs:
                messagebox.showerror("Load JSON", f"Failed to load config:\n{exc}", parent=self._root)

    def save_json(self, path: str | None = None) -> str:
        self.sync_all_to_cfg()
        target = os.path.abspath(path or self._config_path)
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            json.dump(self._cfg, f, indent=2)
            f.write("\n")
        self._config_path = target
        self._var_config_label.set(os.path.basename(self._config_path))
        self._set_status(f"Saved config: {self._config_path}")
        return target

    def save_json_dialog(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self._root,
            title="Save hp_config.json",
            initialdir=os.path.dirname(self._config_path) or _SCRIPT_DIR,
            initialfile=os.path.basename(self._config_path) or "hp_config.json",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            self.save_json(path)
        except Exception as exc:
            if self._show_dialogs:
                messagebox.showerror("Save JSON", f"Failed to save config:\n{exc}", parent=self._root)

    def _load_existing_summary_csv(self) -> None:
        base_dir = os.path.dirname(self._config_path) or _SCRIPT_DIR
        csv_path = self._solver_tab.summary_csv_path(self._cfg, base_dir)
        self._results_tab.load_summary_csv(csv_path)

    # ------------------------------------------------------------------
    # Thread-Safe AEDT Background Workers
    # ------------------------------------------------------------------

    def _set_busy(self, busy: bool, status_text: str = "") -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        for btn in (
            self._btn_refresh,
            self._btn_build_only,
            self._btn_solve_only,
            self._btn_solve,
            self._btn_load,
            self._btn_save,
        ):
            btn.configure(state=state)
        self._pipes_tab.set_busy(busy)
        if busy:
            self._progress.start(12)
        else:
            self._progress.stop()
        if status_text:
            self._set_status(status_text)

    def refresh_from_aedt(self) -> None:
        if self._busy:
            return
        proj, des = self._solver_tab.target_design()
        self._set_busy(True, "Querying active AEDT Icepak design...")

        def _worker() -> None:
            try:
                info = inspect_active_design(project=proj, design=des)
                self._msg_queue.put(("refresh_done", True, info))
            except Exception as exc:
                self._msg_queue.put(("refresh_done", False, str(exc)))

        threading.Thread(target=_worker, daemon=True).start()

    def split_bulk_2d_ns_async(
        self,
        faces_ns: str,
        preset_name: str | None = None,
        create_ns_in_aedt: bool = True,
        replace_existing: bool = False,
    ) -> None:
        if self._busy:
            return
        self._pipes_tab.commit_to_config(self._cfg)
        proj, des = self._solver_tab.target_design()
        pattern_2d = str(self._cfg.get("ns_2d_pattern") or "NS_{PIPE}")
        self._set_busy(True, f"Splitting 2D bulk NS ({faces_ns}) by 3D pipe body...")

        def _worker() -> None:
            try:
                res = inspect_and_split_bulk_2d_ns(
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
        if self._busy:
            return
        self._pipes_tab.commit_to_config(self._cfg)
        proj, des = self._solver_tab.target_design()
        pattern = self._solver_tab.ns_pattern()
        self._set_busy(True, f"Splitting bulk NS ({evap_ns}, {cond_ns}) by 3D pipe body...")

        def _worker() -> None:
            try:
                res = inspect_and_split_bulk_ns(
                    evap_ns=evap_ns,
                    cond_ns=cond_ns,
                    adiab_ns=adiab_ns or None,
                    ns_pattern=pattern,
                    create_ns_in_aedt=create_ns_in_aedt,
                    project=proj,
                    design=des,
                )
                self._msg_queue.put(("bulk_split_done", True, res, (preset_name, replace_existing)))
            except Exception as exc:
                self._msg_queue.put(("bulk_split_done", False, str(exc), None))

        threading.Thread(target=_worker, daemon=True).start()

    def start_run(self, build_only: bool = False, solve_only: bool = False) -> None:
        if self._busy or (build_only and solve_only):
            return
        try:
            self.sync_all_to_cfg()
            cfg_snapshot = copy.deepcopy(self._cfg)
            _, active_pipes, _ = hp_solver.validate_config(cfg_snapshot)
        except Exception as exc:
            self._set_status(f"Configuration error: {exc}")
            if self._show_dialogs:
                messagebox.showerror("Configuration Error", str(exc), parent=self._root)
            return

        self._notebook.select(self._tab_run_frame)
        if build_only:
            mode_str = "Build Only"
        elif solve_only:
            mode_str = "Solve Only (Existing Networks)"
        else:
            mode_str = "Build & Solve (Iterate)"
        self._results_tab.append_log(f"=== Starting {mode_str} ({len(active_pipes)} active pipe(s)) ===")
        self._set_busy(True, f"Running {mode_str}...")

        def _log_cb(msg: str) -> None:
            self._msg_queue.put(("log", msg))

        def _worker() -> None:
            try:
                rows = hp_solver.run(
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
                    self._results_tab.append_log(item[1])
                elif kind == "refresh_done":
                    self._handle_refresh_done(item[1], item[2])
                elif kind == "bulk_split_done":
                    self._handle_bulk_split_done(item[1], item[2], item[3])
                elif kind == "run_done":
                    self._handle_run_done(item[1], item[2], item[3])
        except queue.Empty:
            pass
        self._poll_id = self._root.after(80, self._poll_queue)

    def _handle_refresh_done(self, ok: bool, payload: Any) -> None:
        self._set_busy(False)
        if not ok:
            self._var_aedt_status.set("AEDT: offline / not attached")
            self._set_status(f"AEDT refresh failed: {payload}")
            return

        proj = payload.get("project", "")
        des = payload.get("design", "")
        setups = list(payload.get("setups") or [])
        ns_list = list(payload.get("named_selections") or [])

        self._solver_tab.set_aedt_setups(setups)
        self._pipes_tab.set_aedt_named_selections(ns_list)
        self._var_aedt_status.set(f"AEDT: {proj} / {des} ({len(setups)} setup, {len(ns_list)} NS)")
        self._set_status(
            f"Connected to {proj}/{des}: {len(setups)} setup(s), {len(ns_list)} Named Selection(s)."
        )

    def _handle_bulk_split_done(self, ok: bool, payload: Any, meta: Any) -> None:
        self._set_busy(False)
        if not ok:
            self._set_status(f"Split Bulk NS failed: {payload}")
            if self._show_dialogs:
                messagebox.showerror("Split Bulk NS", str(payload), parent=self._root)
            return

        preset_name, replace_existing = meta if isinstance(meta, tuple) else (None, False)
        summary = self._pipes_tab.apply_bulk_split_result(payload, preset_name, replace_existing)
        self._set_status(summary)
        self._results_tab.append_log(f"[bulk-ns] {summary}")

    def _handle_run_done(self, ok: bool, payload: Any, extra: Any) -> None:
        self._set_busy(False)
        if ok:
            rows = payload or []
            build_only, solve_only = (
                (bool(extra[0]), bool(extra[1]))
                if isinstance(extra, tuple) and len(extra) == 2
                else (bool(extra), False)
            )
            if not build_only:
                self._results_tab.populate_results(rows)
            else:
                self._results_tab.set_summary_message("Build Only completed — networks created in Icepak.")
            if build_only:
                self._set_status("Build Only completed.")
            elif solve_only:
                self._set_status("Solve Only completed.")
            else:
                self._set_status("Build & Solve completed.")
        else:
            self._results_tab.append_log(f"[ERROR] {payload}")
            if extra:
                self._results_tab.append_log(str(extra))
            self._set_status(f"Run failed: {payload}")
            if self._show_dialogs:
                messagebox.showerror("HP-Network Error", str(payload), parent=self._root)

    def _on_close(self) -> None:
        if self._poll_id is not None:
            try:
                self._root.after_cancel(self._poll_id)
            except Exception:
                pass
            self._poll_id = None
        self._root.destroy()

    def close(self) -> None:
        self._on_close()

    def run_mainloop(self) -> None:
        self._root.mainloop()


def launch_gui(config_path: str | None = None, auto_refresh_aedt: bool = True) -> None:
    app = HPNetworkGUI(config_path=config_path, auto_refresh_aedt=auto_refresh_aedt)
    app.run_mainloop()


if __name__ in ("__main__", "<run_path>", "<string>"):
    launch_gui()
