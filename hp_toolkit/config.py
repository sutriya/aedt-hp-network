# -*- coding: utf-8 -*-
"""Configuration normalization, Named Selection pattern matching, CSV output, and logging.

Layer 0 module: depends only on ``hp_toolkit.physics`` and the Python standard library.
"""

from __future__ import annotations

import copy
import csv
import datetime
import json
import os
import re
import tempfile
from contextlib import contextmanager
from typing import Callable, Iterator

from hp_toolkit.physics import to_kelvin


DEFAULT_PIPE_MESH_OP_NAME = "_HP_Network_Mesh"


def normalize_mesh_refinement_config(raw: dict | None) -> dict:
    """Validate and normalize optional ``mesh_refinement`` settings for Icepak MLM."""
    cfg = raw if isinstance(raw, dict) else {}
    enabled = bool(cfg.get("enabled", False))
    target = str(cfg.get("target") or "objects").strip().lower()
    if target not in ("objects", "faces"):
        raise ValueError(
            f"mesh_refinement.target must be 'objects' or 'faces', got {target!r}"
        )
    raw_min = cfg.get("min_level", 1)
    raw_max = cfg.get("max_level", 2)
    if isinstance(raw_min, bool) or isinstance(raw_max, bool):
        raise ValueError("mesh_refinement.min_level and max_level must be integers.")
    try:
        min_level = int(float(str(raw_min).strip()))
        max_level = int(float(str(raw_max).strip()))
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"mesh_refinement.min_level and max_level must be integers, got ({raw_min!r}, {raw_max!r})"
        ) from exc
    if min_level < 0 or max_level < 0 or min_level > 5 or max_level > 5:
        raise ValueError(
            f"mesh_refinement levels must be in [0, 5], got min={min_level}, max={max_level}"
        )
    if min_level > max_level:
        raise ValueError(
            f"mesh_refinement.min_level ({min_level}) cannot exceed max_level ({max_level})"
        )
    name = str(cfg.get("name") or DEFAULT_PIPE_MESH_OP_NAME).strip() or DEFAULT_PIPE_MESH_OP_NAME
    return {
        "enabled": enabled,
        "target": target,
        "min_level": min_level,
        "max_level": max_level,
        "name": name,
    }


# ---------------------------------------------------------------------------
# Filesystem paths & scoped runtime logging
# ---------------------------------------------------------------------------


def project_root_dir() -> str:
    """Return the toolkit root directory (parent of ``hp_toolkit/``)."""
    try:
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    except NameError:
        return os.getcwd()


def resolve_write_dir(base_dir: str | None = None) -> str:
    """Return a writable base directory for logs and CSV outputs."""
    probes = [base_dir or project_root_dir(), os.getcwd(), tempfile.gettempdir()]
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


def resolve_out_path(path_str: str, base_dir: str) -> str:
    return path_str if os.path.isabs(path_str) else os.path.join(base_dir, path_str)


class RunLogger:
    """Scoped logger writing to stdout, a log file, and an optional GUI callback."""

    def __init__(self, log_file: str | None = None) -> None:
        self._log_file = log_file or os.path.join(resolve_write_dir(), "hp_network.log")
        self._callback: Callable[[str], None] | None = None

    def log_file_path(self) -> str:
        return self._log_file

    def reset_file(self) -> None:
        try:
            open(self._log_file, "w", encoding="utf-8").close()
        except Exception:
            pass

    def append_raw(self, text: str) -> None:
        try:
            with open(self._log_file, "a", encoding="utf-8") as f:
                f.write(text)
        except Exception:
            pass

    def emit(self, msg: str) -> None:
        print(msg, flush=True)
        try:
            with open(self._log_file, "a", encoding="utf-8") as f:
                f.write(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}\n")
        except Exception as exc:
            print(f"[hp_network] WARNING: could not write log '{self._log_file}': {exc}", flush=True)
        if self._callback is not None:
            try:
                self._callback(msg)
            except Exception:
                pass

    @contextmanager
    def session(
        self,
        log_file: str | None = None,
        callback: Callable[[str], None] | None = None,
    ) -> Iterator[str]:
        prev_file = self._log_file
        prev_cb = self._callback
        if log_file is not None:
            self._log_file = log_file
        self._callback = callback
        try:
            yield self._log_file
        finally:
            self._log_file = prev_file
            self._callback = prev_cb


_DEFAULT_LOGGER = RunLogger()


def log(msg: str) -> None:
    """Emit a message through the active runtime logger."""
    _DEFAULT_LOGGER.emit(msg)


def get_logger() -> RunLogger:
    """Return the process-wide runtime logger instance."""
    return _DEFAULT_LOGGER


def write_csv(path: str, rows: list[dict]) -> None:
    """Write ``rows`` to a UTF-8 CSV file with header derived from row keys."""
    if not rows:
        return
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    log(f"[ok] wrote {path}")


# ---------------------------------------------------------------------------
# Config loading, merging, normalization & NS pattern discovery
# ---------------------------------------------------------------------------


def load_config(path: str) -> dict:
    """Load the JSON configuration file."""
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Config file not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge ``override`` onto a deep copy of ``base``."""
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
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

    Returns ``(active_pipes, disabled_pipes)``.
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
                raise ValueError(
                    f"{hp_name}: unknown preset {preset_name!r} (available: {list(presets)})"
                )
            merged = deep_merge(merged, presets[preset_name])
        merged = deep_merge(merged, raw_pcfg)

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
            has_any_sec = any(
                ns.get(k) not in (None, "", []) for k in ("faces", "evap", "adiab", "cond")
            )
            if not has_any_sec and pattern_2d:
                ns["faces"] = pattern_2d.format(PIPE=hp_name, pipe=hp_name.lower())
        else:
            if mode == "empirical":
                raw_pq = merged.get("initial_power", global_init_q)
                if raw_pq is not None and str(raw_pq).strip() != "":
                    pq_val = float(raw_pq)
                    if pq_val <= 0.0:
                        raise ValueError(f"{hp_name}: initial_power must be positive, got {pq_val}")
                    merged["initial_power"] = pq_val
                else:
                    merged["initial_power"] = None
            for sec in ("evap", "adiab", "cond"):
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


def discover_pipes_from_named_selections(
    ns_names: list[str],
    ns_pattern: str = "NS_{SEC}_{PIPE}",
) -> dict[str, dict[str, str]]:
    """Auto-discover pipes and their section Named Selections matching ``ns_pattern``."""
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

    return {
        pipe: found[pipe]
        for pipe in sorted(found, key=_nat_key)
        if "evap" in found[pipe] and "cond" in found[pipe]
    }
