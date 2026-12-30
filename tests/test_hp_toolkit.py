# -*- coding: utf-8 -*-
"""Unit and integration tests for HP-Toolkit (physics, config, coupled solver, and GUI).

All tests are deterministic and never sleep (clock/sleep dependencies are injected).
"""

from __future__ import annotations

import copy
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from typing import Any

import hp_network as hp_solver
from hp_toolkit.aedt_cad import split_bulk_2d_named_selections, split_bulk_named_selections
from hp_toolkit.aedt_icepak import (
    boundary_exists,
    build_empirical_network,
    prepare_continuation_setup,
    read_section_temps,
)
from hp_toolkit.config import (
    discover_pipes_from_named_selections,
    get_calc_mode,
    load_config,
    normalize_pipe_configs,
)
from hp_toolkit.physics import (
    EmpiricalHeatPipeCurve,
    HeatPipe2DResistance,
    HeatPipeResistance,
    compute_2d_pipe_state,
    compute_empirical_pipe_state,
    compute_pipe_state,
    cylindrical_resistance,
    k_eff_porous,
    parse_dt_vs_q_text,
    to_kelvin,
    to_meter,
)


class _MockNetworkObj:
    """Minimal PyAEDT NetworkObject stand-in for deterministic solver tests."""

    def __init__(self, ipk: _MockIcepak, name: str) -> None:
        self._ipk = ipk
        self.name = name
        self.props: dict = {"Nodes": {}, "Links": {}}
        self.face_nodes: dict = {}
        self.nodes: dict = {}
        self.links: dict = {}

    def add_face_node(self, fid: int, name: str, thermal_resistance: str = "NoResistance") -> None:
        self.face_nodes[name] = {"FaceID": fid, "ThermalResistance": thermal_resistance}

    def add_internal_node(self, name: str, power: str = "0W") -> None:
        self.nodes[name] = {"Power": power}

    def add_link(self, n1: str, n2: str, r_str: str, name: str) -> None:
        self.links[name] = (n1, n2, r_str)

    def create(self) -> bool:
        self._ipk.register_boundary(self.name, self)
        return True


class _MockFieldSummary:
    def __init__(self, ipk: _MockIcepak) -> None:
        self._ipk = ipk
        self._geoms: list[str] = []

    def add_calculation(self, _ent: str, _geom: str, geom_name: str, _qty: str) -> None:
        self._geoms.append(geom_name)

    def get_field_summary_data(self, setup: str, variation: dict | None = None) -> dict:
        self._ipk.field_summary_calls.append((setup, copy.deepcopy(variation)))
        temps_c = [self._ipk.surface_temp_c(g) for g in self._geoms]
        return {
            "Mean": temps_c,
            "Unit": ["cel"] * len(temps_c),
            "Quantity": ["Temperature [cel]"] * len(temps_c),
        }


class _MockPost:
    def __init__(self, ipk: _MockIcepak) -> None:
        self._ipk = ipk

    def create_field_summary(self) -> _MockFieldSummary:
        return _MockFieldSummary(self._ipk)


class _MockModeler:
    def __init__(self, ns_faces: dict[str, list[int]], face_areas_mm2: dict[int, float], face_bodies: dict[int, str]) -> None:
        self.model_units = "mm"
        self._ns_faces = {k: list(v) for k, v in ns_faces.items()}
        self._face_areas = dict(face_areas_mm2)
        self._face_bodies = dict(face_bodies)

    def get_named_selections(self) -> list[str]:
        return sorted(self._ns_faces.keys())

    def get_named_selection_objects(self, name: str) -> list[int]:
        if name not in self._ns_faces:
            raise ValueError(name)
        return list(self._ns_faces[name])

    def create_named_selection(self, name: str, assignment: list[int]) -> bool:
        self._ns_faces[name] = list(assignment)
        return True

    def get_face_area(self, fid: int) -> float:
        return self._face_areas[fid]

    def get_object_from_face(self, fid: int) -> str:
        return self._face_bodies[fid]


class _MockBoundaryModule:
    def __init__(self, boundaries: dict[str, _MockNetworkObj]) -> None:
        self._boundaries = boundaries

    def GetBoundaries(self) -> list[str]:
        out: list[str] = []
        for name in self._boundaries:
            out.extend([name, "Network"])
        return out

    def DeleteBoundaries(self, names: list[str]) -> None:
        for name in names:
            self._boundaries.pop(name, None)


class _MockMeshModule:
    """Minimal Icepak ``MeshRegion`` module stub recording Assign/Edit/Delete mesh ops."""

    def __init__(self, fail_min_max: bool = False) -> None:
        self.fail_min_max = fail_min_max
        self.ops: dict[str, list] = {}
        self.assign_calls: list[list] = []
        self.edit_calls: list[tuple[str, list]] = []
        self.delete_calls: list[list[str]] = []

    def GetMeshOperationNames(self) -> list[str]:
        return list(self.ops.keys())

    def AssignMeshOperation(self, arg: list) -> None:
        if self.fail_min_max and "MaxLevel:=" in arg:
            raise RuntimeError("legacy AEDT rejects MaxLevel")
        name = str(arg[0]).removeprefix("NAME:")
        self.ops[name] = list(arg)
        self.assign_calls.append(list(arg))

    def EditMeshOperation(self, name: str, arg: list) -> None:
        if self.fail_min_max and "MaxLevel:=" in arg:
            raise RuntimeError("legacy AEDT rejects MaxLevel")
        self.ops[name] = list(arg)
        self.edit_calls.append((name, list(arg)))

    def DeleteOp(self, names: list[str]) -> None:
        self.delete_calls.append(list(names))
        for nm in names:
            self.ops.pop(nm, None)


class _MockAnalysisModule:
    """Minimal ``oanalysis`` stub: Copy/Paste/Rename/Edit of setups backed by ``ipk.setup_names``."""

    def __init__(self, ipk: "_MockIcepak") -> None:
        self._ipk = ipk
        self._copied: str | None = None
        self.edited_setup: str | None = None
        self.last_edit_args: list | None = None

    def CopySetup(self, name: str) -> None:
        self._copied = name

    def PasteSetup(self) -> str:
        pasted = f"{self._copied}_Copy"
        self._ipk.setup_names.append(pasted)
        return pasted

    def RenameSetup(self, old: str, new: str) -> None:
        if old in self._ipk.setup_names:
            self._ipk.setup_names[self._ipk.setup_names.index(old)] = new

    def EditSetup(self, name: str, args: list) -> None:
        self.edited_setup = name
        self.last_edit_args = args

    def DeleteSetups(self, names: list[str]) -> None:
        for name in list(names):
            if name in self._ipk.setup_names:
                self._ipk.setup_names.remove(name)


class _MockIcepak:
    """Deterministic in-memory Icepak stub supporting 1D, 2D, and empirical coupled runs."""

    def __init__(
        self,
        ns_faces: dict[str, list[int]],
        face_areas_mm2: dict[int, float],
        face_bodies: dict[int, str],
        temp_c_by_ns: dict[str, float],
    ) -> None:
        self.project_name = "TestProj"
        self.design_name = "TestDesign"
        self.solution_type = "SteadyState"
        self.setup_names = ["Setup1"]
        self.existing_analysis_sweeps = ["Setup1 : SteadyState"]
        self.modeler = _MockModeler(ns_faces, face_areas_mm2, face_bodies)
        self.post = _MockPost(self)
        self._design_vars: dict[str, str] = {}
        self._boundaries: dict[str, _MockNetworkObj] = {}
        self.oboundary = _MockBoundaryModule(self._boundaries)
        self.oanalysis = _MockAnalysisModule(self)
        self.odesign = object()
        self._oo_analysis = object()
        self._oo_props: dict[str, dict[str, Any]] = {}
        self._setup_props: dict[str, dict[str, Any]] = {}
        self.field_summary_calls: list[tuple[str, dict | None]] = []
        self.analyzed_setups: list[str] = []
        self._temp_c_by_ns = dict(temp_c_by_ns)
        self._solve_count = 0

    def set_oo_props(self, setup: str, props: dict[str, Any]) -> None:
        self._oo_props[setup] = dict(props)

    def set_setup_props(self, setup: str, props: dict[str, Any]) -> None:
        self._setup_props[setup] = dict(props)

    def get_setup(self, setup: str):
        if setup not in self._setup_props:
            return None
        return type("_MockSetup", (), {"props": dict(self._setup_props[setup])})()

    def get_oo_name(self, obj: object) -> list[str]:
        if obj is self.odesign:
            return ["Analysis"]
        return []

    def get_oo_object(self, obj: object, name: str) -> object:
        if obj is self.odesign and name == "Analysis":
            return self._oo_analysis
        raise RuntimeError(f"{name} is not a child name of test.")

    def get_oo_properties(self, aedt_object: object, object_name: str) -> list[str]:
        if aedt_object is self._oo_analysis and object_name in self._oo_props:
            return list(self._oo_props[object_name].keys())
        return []

    def get_oo_property_value(self, aedt_object: object, object_name: str, prop_name: str):
        if aedt_object is self._oo_analysis and object_name in self._oo_props:
            return self._oo_props[object_name].get(prop_name)
        return None

    def register_boundary(self, name: str, obj: _MockNetworkObj) -> None:
        self._boundaries[name] = obj

    def create_network_object(self, name: str, props: dict | None = None) -> _MockNetworkObj:
        return _MockNetworkObj(self, name)

    def analyze_setup(self, setup_name: str) -> bool:
        self._solve_count += 1
        self.analyzed_setups.append(setup_name)
        return True

    def surface_temp_c(self, geom_name: str) -> float:
        if geom_name in self._temp_c_by_ns:
            return self._temp_c_by_ns[geom_name]
        fids = self.modeler.get_named_selection_objects(geom_name)
        vals = [self._temp_c_by_ns[f"f{fid}"] for fid in fids]
        return sum(vals) / len(vals)

    def solve_count(self) -> int:
        return self._solve_count


class TestPhysics(unittest.TestCase):
    def test_unit_conversions(self) -> None:
        self.assertAlmostEqual(to_meter("12.5mm"), 0.0125)
        self.assertAlmostEqual(to_meter("2cm"), 0.02)
        self.assertAlmostEqual(to_kelvin("25cel"), 298.15)
        self.assertAlmostEqual(to_kelvin(350.0), 350.0)

    def test_circular_matches_exact_cylinder_formula(self) -> None:
        cfg = {
            "dims": {
                "L_evap": "100mm",
                "L_adiab": "150mm",
                "L_cond": "100mm",
                "r_wall_out": "6mm",
                "r_wall_in": "5.5mm",
                "r_vapor": "5.0mm",
            },
            "materials": {
                "wall_k": 385.0,
                "k_wick_solid": 385.0,
                "porosity": 0.6,
                "fluid_k_constant": 0.65,
            },
        }
        res = HeatPipeResistance(cfg)
        r_wall_expected = cylindrical_resistance(0.006, 0.0055, 0.1, 385.0)
        k_eff = k_eff_porous(0.65, 385.0, 0.6)
        r_wick_expected = cylindrical_resistance(0.0055, 0.005, 0.1, k_eff)
        self.assertAlmostEqual(res.r_wall_section("evap", 340.0), r_wall_expected, places=10)
        self.assertAlmostEqual(res.r_wick_section("evap", 340.0), r_wick_expected, places=10)

    def test_1d_kirchhoff_energy_balance(self) -> None:
        cfg = {
            "include_axial_adiabatic": True,
            "dims": {
                "L_evap": "100mm",
                "L_adiab": "150mm",
                "L_cond": "100mm",
                "width": "12mm",
                "height": "4mm",
                "r_corner": "2mm",
                "t_wall": "0.5mm",
                "t_wick": "0.5mm",
            },
            "materials": {"wall_k": 385.0, "k_wick_solid": 385.0, "porosity": 0.6, "fluid_k_constant": 0.65},
        }
        res = HeatPipeResistance(cfg)
        sec_areas = {"Evap": {1: 0.0032}, "Adiab": {2: 0.0048}, "Cond": {3: 0.0032}}
        st = compute_pipe_state({"T_evap": 345.0, "T_adiab": 336.0, "T_cond": 330.0}, sec_areas, res, 340.0)
        self.assertTrue(st["measured"])
        self.assertAlmostEqual(st["Q_evap"] + st["Q_adiab"], st["Q_cond"], places=9)
        self.assertGreater(st["Q_evap"], 0.0)

    def test_2d_kirchhoff_conservation_and_classification(self) -> None:
        res_2d = HeatPipe2DResistance(
            {
                "dims": {"t_wall": "0.5mm", "t_wick": "0.5mm"},
                "materials": {"wall_k": 385.0, "k_wick_solid": 385.0, "porosity": 0.6, "fluid_k_constant": 0.65},
            }
        )
        areas = {10: 0.001, 20: 0.001, 30: 0.002}
        temps = {10: 350.0, 20: 345.0, 30: 330.0}
        st = compute_2d_pipe_state(temps, areas, res_2d, 340.0)
        self.assertTrue(st["measured"])
        self.assertAlmostEqual(st["Q_evap"], st["Q_cond"], places=9)
        self.assertEqual(st["face_states"][10]["role"], "evap")
        self.assertEqual(st["face_states"][30]["role"], "cond")

    def test_empirical_parse_and_3col_balance(self) -> None:
        raw = "Q;dT;dT_e\n13,7; 3,05; 0,82\n27,4; 5,23; 1,51\n41,1; 27,37; 17,49\n"
        pts = parse_dt_vs_q_text(raw)
        self.assertEqual(len(pts), 3)
        curve = EmpiricalHeatPipeCurve({"dT_vs_Q": pts, "initial_power": 25.0})
        self.assertTrue(curve.has_evap_split_curve())
        self.assertAlmostEqual(curve.delta_t(13.7), 3.05, places=6)
        self.assertAlmostEqual(curve.delta_t_evap(27.4), 1.51, places=6)

        sec_areas = {"Evap": {1: 0.001}, "Adiab": {2: 0.001}, "Cond": {3: 0.001}}
        st = compute_empirical_pipe_state(
            {"T_evap": 340.0, "T_adiab": 337.0, "T_cond": 330.0},
            sec_areas,
            r_built=curve.r_total(25.0),
            evap_frac=curve.evap_fraction(25.0),
        )
        self.assertAlmostEqual(st["Q_evap"] + st["Q_adiab"], st["Q_cond"], places=9)


class TestConfigAndBulkSplit(unittest.TestCase):
    def test_repo_config_validates(self) -> None:
        repo_cfg = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hp_config.json")
        cfg = load_config(repo_cfg)
        mode, active, _ = hp_solver.validate_config(cfg)
        self.assertIn(mode, ("analytical", "2d", "empirical"))
        self.assertGreaterEqual(len(active), 1)

    def test_discover_and_normalize(self) -> None:
        found = discover_pipes_from_named_selections(
            ["NS_EVAP_HP10", "NS_COND_HP10", "NS_EVAP_HP2", "NS_COND_HP2", "NS_ADIAB_HP2", "NS_EVAP_ALL"]
        )
        self.assertEqual(list(found.keys()), ["HP2", "HP10"])
        self.assertIn("adiab", found["HP2"])

        cfg = {
            "mode": "analytical",
            "presets": {"p1": {"dims": {"L_evap": "100mm", "L_cond": "100mm", "width": "12mm", "height": "4mm", "t_wall": "0.5mm", "t_wick": "0.5mm"}, "materials": {"wall_k": 385}}},
            "pipes": {"HP1": {"preset": "p1"}, "HP2": {"preset": "p1", "enabled": False}},
        }
        active, disabled = normalize_pipe_configs(cfg)
        self.assertEqual(list(active.keys()), ["HP1"])
        self.assertEqual(disabled, ["HP2"])
        self.assertEqual(get_calc_mode(cfg), "analytical")

    def test_bulk_ns_split_1d_and_2d(self) -> None:
        ipk = _MockIcepak(
            ns_faces={"NS_EVAP_ALL": [1, 3], "NS_COND_ALL": [2, 4], "NS_HP_ALL": [1, 2, 3, 4]},
            face_areas_mm2={1: 500.0, 2: 500.0, 3: 500.0, 4: 500.0},
            face_bodies={1: "HP1", 2: "HP1", 3: "HP2", 4: "HP2"},
            temp_c_by_ns={},
        )
        res_1d = split_bulk_named_selections(ipk, "NS_EVAP_ALL", "NS_COND_ALL")
        self.assertEqual(list(res_1d["pipes"].keys()), ["HP1", "HP2"])
        res_2d = split_bulk_2d_named_selections(ipk, "NS_HP_ALL")
        self.assertEqual(list(res_2d["pipes"].keys()), ["HP1", "HP2"])

    def test_boundary_exists_does_not_probe_missing_oo_folders(self) -> None:
        probed: list[str] = []

        class _StrictIcepak:
            odesign = object()
            _thermal = object()

            def get_oo_name(self, obj):
                if obj is self.odesign:
                    return ["3DModeler", "Thermal", "Analysis"]
                if obj is self._thermal:
                    return ["HP_EXISTING"]
                return []

            def get_oo_object(self, obj, name):
                probed.append(name)
                if obj is self.odesign and name == "Thermal":
                    return self._thermal
                raise RuntimeError(f"{name} is not a child name of test.")

        strict_ipk = _StrictIcepak()
        self.assertFalse(boundary_exists(strict_ipk, "HP_NEW"))
        self.assertTrue(boundary_exists(strict_ipk, "HP_EXISTING"))
        self.assertNotIn("Boundaries", probed)


class TestCoupledRunner(unittest.TestCase):
    def _base_1d_cfg(self) -> dict:
        return {
            "mode": "analytical",
            "setup": "Setup1",
            "initial_temperature": 330.0,
            "convergence": {"n_max_iter": 6, "dT_tol": 0.5, "dQ_tol": 0.5, "relaxation": 1.0, "rebuild_dT_min": 0.05},
            "presets": {
                "flat": {
                    "include_axial_adiabatic": True,
                    "dims": {
                        "L_evap": "100mm",
                        "L_adiab": "150mm",
                        "L_cond": "100mm",
                        "width": "12mm",
                        "height": "4mm",
                        "r_corner": "2mm",
                        "t_wall": "0.5mm",
                        "t_wick": "0.5mm",
                    },
                    "materials": {
                        "wall_k": 385.0,
                        "k_wick_solid": 385.0,
                        "porosity": 0.6,
                        "fluid_k_points": [[273, 0.56], [373, 0.68]],
                    },
                }
            },
            "pipes": {"HP1": {"preset": "flat", "enabled": True}},
        }

    def test_1d_build_solve_and_solve_only(self) -> None:
        ipk = _MockIcepak(
            ns_faces={"NS_EVAP_HP1": [1], "NS_ADIAB_HP1": [2], "NS_COND_HP1": [3]},
            face_areas_mm2={1: 3200.0, 2: 4800.0, 3: 3200.0},
            face_bodies={1: "HP1", 2: "HP1", 3: "HP1"},
            temp_c_by_ns={"NS_EVAP_HP1": 75.0, "NS_ADIAB_HP1": 65.0, "NS_COND_HP1": 55.0},
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            rows = hp_solver.run(self._base_1d_cfg(), ipk=ipk, write_dir=tmpdir, sleep_fn=lambda _: None)
            self.assertEqual(len(rows), 1)
            self.assertTrue(rows[0]["converged"])
            self.assertGreater(rows[0]["Q_evap_W"], 0.0)
            self.assertTrue(os.path.isfile(os.path.join(tmpdir, "results", "pipes_summary.csv")))

            rows_so = hp_solver.run(
                self._base_1d_cfg(), solve_only=True, ipk=ipk, write_dir=tmpdir, sleep_fn=lambda _: None
            )
            self.assertEqual(len(rows_so), 1)
            self.assertTrue(rows_so[0]["converged"])

    def test_2d_and_empirical_runs(self) -> None:
        cfg_2d = copy.deepcopy(self._base_1d_cfg())
        cfg_2d["mode"] = "2d"
        ipk_2d = _MockIcepak(
            ns_faces={"NS_HP1": [10, 11]},
            face_areas_mm2={10: 1000.0, 11: 1000.0},
            face_bodies={10: "HP1", 11: "HP1"},
            temp_c_by_ns={"f10": 80.0, "f11": 50.0},
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            rows_2d = hp_solver.run(cfg_2d, ipk=ipk_2d, write_dir=tmpdir, sleep_fn=lambda _: None)
            self.assertEqual(len(rows_2d), 1)
            self.assertTrue(rows_2d[0]["converged"])
            self.assertAlmostEqual(rows_2d[0]["Q_evap_W"], rows_2d[0]["Q_cond_W"], places=6)

        cfg_emp = {
            "mode": "empirical",
            "setup": "Setup1",
            "initial_power": 25.0,
            "convergence": {"n_max_iter": 8, "dT_tol": 0.5, "dQ_tol": 0.5, "relaxation": 0.8},
            "pipes": {
                "HP1": {
                    "enabled": True,
                    "dT_vs_Q": [[13.7, 3.05, 0.82], [27.4, 5.23, 1.51], [41.1, 27.37, 17.49]],
                }
            },
        }
        ipk_emp = _MockIcepak(
            ns_faces={"NS_EVAP_HP1": [1], "NS_ADIAB_HP1": [2], "NS_COND_HP1": [3]},
            face_areas_mm2={1: 1500.0, 2: 500.0, 3: 1000.0},
            face_bodies={1: "HP1", 2: "HP1", 3: "HP1"},
            temp_c_by_ns={"NS_EVAP_HP1": 65.0, "NS_ADIAB_HP1": 63.0, "NS_COND_HP1": 60.0},
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            rows_emp = hp_solver.run(cfg_emp, ipk=ipk_emp, write_dir=tmpdir, sleep_fn=lambda _: None)
            self.assertEqual(len(rows_emp), 1)
            self.assertEqual(rows_emp[0]["shape"], "empirical")
            self.assertAlmostEqual(
                rows_emp[0]["Q_evap_W"] + rows_emp[0]["Q_adiab_W"], rows_emp[0]["Q_cond_W"], places=6
            )


class TestContinuationSetup(unittest.TestCase):
    def _mk_ipk(self) -> _MockIcepak:
        return _MockIcepak(
            ns_faces={"NS_EVAP_HP1": [1], "NS_ADIAB_HP1": [2], "NS_COND_HP1": [3]},
            face_areas_mm2={1: 3200.0, 2: 4800.0, 3: 3200.0},
            face_bodies={1: "HP1", 2: "HP1", 3: "HP1"},
            temp_c_by_ns={},
        )

    @staticmethod
    def _args_to_dict(raw: list) -> dict[str, Any]:
        parsed: dict[str, Any] = {}
        idx = 1
        while idx < len(raw):
            item = raw[idx]
            if isinstance(item, str) and item.endswith(":=") and (idx + 1) < len(raw):
                parsed[item[:-2]] = raw[idx + 1]
                idx += 2
            else:
                idx += 1
        return parsed

    def _edit_args_dict(self, ipk: _MockIcepak) -> dict[str, Any]:
        raw = ipk.oanalysis.last_edit_args
        self.assertIsNotNone(raw)
        return self._args_to_dict(raw)

    def test_criteria_from_config_without_base_copy(self) -> None:
        ipk = self._mk_ipk()
        ipk.set_oo_props(
            "Setup1",
            {
                "Convergence Criteria - Flow": "0.0005",
                "Convergence Criteria - Turbulent Kinetic Energy": "0.002",
            },
        )
        ok, frozen = prepare_continuation_setup(
            ipk,
            "Setup1",
            "Setup1_HP_Iter",
            {},
            frozen_flow=True,
            setup_convergence={
                "copy_from_base": False,
                "criteria": {"Flow": "1e-05", "Energy": "1e-09", "Max Iterations": "400"},
            },
        )
        self.assertTrue(ok)
        self.assertTrue(frozen)
        args = self._edit_args_dict(ipk)
        self.assertEqual(args["Convergence Criteria - Flow"], "1e-05")
        self.assertEqual(args["Convergence Criteria - Energy"], "1e-09")
        self.assertEqual(args["Convergence Criteria - Max Iterations"], 400)
        self.assertIs(type(args["Convergence Criteria - Max Iterations"]), int)
        self.assertNotIn("Convergence Criteria - Turbulent Kinetic Energy", args)

    def test_non_convergence_oo_props_preserved_when_copy_from_base_false(self) -> None:
        ipk = self._mk_ipk()
        ipk.set_oo_props(
            "Setup1",
            {
                "Include Flow": False,
                "Convergence Criteria - Energy": "1e-08",
            },
        )
        ok, frozen = prepare_continuation_setup(
            ipk,
            "Setup1",
            "Setup1_HP_Iter",
            {},
            frozen_flow=True,
            setup_convergence={
                "copy_from_base": False,
                "criteria": {"Energy": "1e-10"},
            },
        )
        self.assertTrue(ok)
        self.assertFalse(frozen)
        args = self._edit_args_dict(ipk)
        self.assertIs(args["Include Flow"], False)
        self.assertNotIn("Frozen Flow Simulation", args)
        self.assertEqual(args["Convergence Criteria - Energy"], "1e-10")

    def test_criteria_copied_from_base_when_unconfigured(self) -> None:
        ipk = self._mk_ipk()
        ipk.set_oo_props(
            "Setup1",
            {
                "Convergence Criteria - Flow": "0.0005",
                "Convergence Criteria - Energy": "1e-08",
                "Convergence Criteria - Turbulent Kinetic Energy": "0.001",
                "Convergence Criteria - Max Iterations": "350",
            },
        )
        ok, frozen = prepare_continuation_setup(ipk, "Setup1", "Setup1_HP_Iter", {}, frozen_flow=True)
        self.assertTrue(ok)
        self.assertTrue(frozen)
        args = self._edit_args_dict(ipk)
        self.assertEqual(args["Convergence Criteria - Flow"], "0.0005")
        self.assertEqual(args["Convergence Criteria - Energy"], "1e-08")
        self.assertEqual(args["Convergence Criteria - Turbulent Kinetic Energy"], "0.001")
        self.assertEqual(args["Convergence Criteria - Max Iterations"], 350)
        self.assertIs(type(args["Convergence Criteria - Max Iterations"]), int)

    def test_base_setup_props_fallback_when_oo_empty(self) -> None:
        ipk = self._mk_ipk()
        ipk.set_setup_props(
            "Setup1",
            {
                "Flow Regime": "Turbulent",
                "Convergence Criteria - Energy": "1e-09",
                "Convergence Criteria - Max Iterations": "250",
            },
        )
        ok, frozen = prepare_continuation_setup(ipk, "Setup1", "Setup1_HP_Iter", {}, frozen_flow=True)
        self.assertTrue(ok)
        self.assertTrue(frozen)
        args = self._edit_args_dict(ipk)
        self.assertEqual(args["Flow Regime"], "Turbulent")
        self.assertEqual(args["Convergence Criteria - Energy"], "1e-09")
        self.assertEqual(args["Convergence Criteria - Max Iterations"], 250)
        self.assertIs(type(args["Convergence Criteria - Max Iterations"]), int)

    def test_config_overrides_base_copy(self) -> None:
        ipk = self._mk_ipk()
        ipk.set_oo_props(
            "Setup1",
            {
                "Convergence Criteria - Flow": "0.0005",
                "Convergence Criteria - Energy": "1e-08",
            },
        )
        ok, frozen = prepare_continuation_setup(
            ipk,
            "Setup1",
            "Setup1_HP_Iter",
            {},
            frozen_flow=True,
            setup_convergence={"copy_from_base": True, "criteria": {"Energy": "2e-09"}},
        )
        self.assertTrue(ok)
        self.assertTrue(frozen)
        args = self._edit_args_dict(ipk)
        self.assertEqual(args["Convergence Criteria - Flow"], "0.0005")
        self.assertEqual(args["Convergence Criteria - Energy"], "2e-09")

    def test_empty_or_blank_config_falls_back_to_base_copy(self) -> None:
        ipk = self._mk_ipk()
        ipk.set_oo_props("Setup1", {"Convergence Criteria - Flow": "0.0005"})
        ok, _ = prepare_continuation_setup(
            ipk,
            "Setup1",
            "Setup1_HP_Iter",
            {},
            frozen_flow=False,
            setup_convergence={"copy_from_base": False, "criteria": {"Flow": "  ", "Energy": ""}},
        )
        self.assertTrue(ok)
        args = self._edit_args_dict(ipk)
        self.assertEqual(args["Convergence Criteria - Flow"], "0.0005")

    def test_invalid_max_iterations_skipped_gracefully(self) -> None:
        ipk = self._mk_ipk()
        ipk.set_oo_props("Setup1", {"Convergence Criteria - Max Iterations": 200})
        ok, _ = prepare_continuation_setup(
            ipk,
            "Setup1",
            "Setup1_HP_Iter",
            {},
            frozen_flow=False,
            setup_convergence={
                "copy_from_base": True,
                "criteria": {"Max Iterations": "not_an_int", "Energy": "1e-09"},
            },
        )
        self.assertTrue(ok)
        args = self._edit_args_dict(ipk)
        self.assertEqual(args["Convergence Criteria - Max Iterations"], 200)
        self.assertEqual(args["Convergence Criteria - Energy"], "1e-09")

    def test_field_summary_passes_current_nominal_variation_and_handles_sweep_error(self) -> None:
        class _NominalDesign:
            def __init__(self) -> None:
                self.vars = {"_hp_HP1_R_Face1_CoreEvap": "2.0e-01cel_per_w"}
                self.get_val_calls = 0

            def GetVariables(self) -> list[str]:
                return list(self.vars.keys())

            def GetVariableValue(self, name: str) -> str:
                self.get_val_calls += 1
                return self.vars[name]

            def SetVariableValue(self, name: str, val: str) -> None:
                self.vars[name] = val

            def GetNominalVariation(self) -> str:
                return " ".join(f"{k}='{v}'" for k, v in self.vars.items())

        ipk = _MockIcepak(
            ns_faces={"NS_EVAP_HP1": [1], "NS_COND_HP1": [3]},
            face_areas_mm2={1: 3200.0, 3: 3200.0},
            face_bodies={1: "HP1", 3: "HP1"},
            temp_c_by_ns={"NS_EVAP_HP1": 75.0, "NS_COND_HP1": 55.0},
        )
        odesign = _NominalDesign()
        ipk.odesign = odesign
        pipe_faces = {"HP1": {"Evap": {1: 0.0032}, "Adiab": {}, "Cond": {3: 0.0032}}}
        clean_ns = {"HP1": {"Evap": "NS_EVAP_HP1", "Cond": "NS_COND_HP1"}}

        # 1. Updating a parameterized network must use GetVariables() only (0 GetVariableValue calls)
        net = build_empirical_network(ipk, "HP1", pipe_faces["HP1"], r_tot=0.25)
        now_param, bnd_edited = net.update(ipk, meta_kind="resistance", meta_val=0.25, is_parameterized=True)
        self.assertTrue(now_param)
        self.assertFalse(bnd_edited)
        self.assertEqual(odesign.get_val_calls, 0)

        # 2. FieldSummary must receive the updated nominal variation directly
        temps = read_section_temps(ipk, pipe_faces, "Setup1_HP_Iter", clean_ns_map=clean_ns)
        self.assertAlmostEqual(temps["HP1"]["T_evap"], 348.15, places=6)
        self.assertAlmostEqual(temps["HP1"]["T_cond"], 328.15, places=6)
        self.assertEqual(len(ipk.field_summary_calls), 1)
        sweep_used, var_used = ipk.field_summary_calls[0]
        self.assertEqual(sweep_used, "Setup1_HP_Iter : SteadyState")
        self.assertIsInstance(var_used, dict)
        self.assertIn("_hp_HP1_R_Face1_CoreEvap", var_used)
        self.assertEqual(var_used["_hp_HP1_R_Face1_CoreEvap"], odesign.vars["_hp_HP1_R_Face1_CoreEvap"])

    def test_cli_subprocess_writes_structured_error_result_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_cfg_path = os.path.join(tmpdir, "bad_cfg.json")
            res_json_path = os.path.join(tmpdir, "res.json")
            with open(bad_cfg_path, "w", encoding="utf-8") as f:
                json.dump({"mode": "invalid_mode", "pipes": {}}, f)

            script = os.path.abspath(hp_solver.__file__)
            proc = subprocess.run(
                [
                    sys.executable,
                    "-u",
                    script,
                    "--config",
                    bad_cfg_path,
                    "--write-dir",
                    tmpdir,
                    "--result-json",
                    res_json_path,
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(os.path.isfile(res_json_path))
            with open(res_json_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            self.assertFalse(payload["ok"])
            self.assertIn("Unknown mode", payload["error"])
            self.assertIn("Traceback", payload["traceback"])

    def test_solve_only_restart_reuses_solved_base_without_remeshing_setup1(self) -> None:
        ipk = _MockIcepak(
            ns_faces={"NS_EVAP_HP1": [1], "NS_ADIAB_HP1": [2], "NS_COND_HP1": [3]},
            face_areas_mm2={1: 3200.0, 2: 4800.0, 3: 3200.0},
            face_bodies={1: "HP1", 2: "HP1", 3: "HP1"},
            temp_c_by_ns={"NS_EVAP_HP1": 65.0, "NS_ADIAB_HP1": 63.0, "NS_COND_HP1": 60.0},
        )
        cfg = {
            "mode": "empirical",
            "setup": "Setup1",
            "initial_power": 25.0,
            "convergence": {"n_max_iter": 4, "dT_tol": 0.5, "dQ_tol": 1.0, "rebuild_dT_min": 0.05},
            "pipes": {
                "HP1": {
                    "dT_vs_Q": [[13.7, 3.05, 0.82], [27.4, 5.23, 1.51], [41.1, 27.37, 17.49]],
                    "named_selections": {"evap": "NS_EVAP_HP1", "adiab": "NS_ADIAB_HP1", "cond": "NS_COND_HP1"},
                }
            },
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            hp_solver.run(cfg, build_only=True, ipk=ipk, write_dir=tmpdir, sleep_fn=lambda _: None)

        v1_str = " ".join(f"{k}='{v}'" for k, v in ipk._design_vars.items())

        class _MockSolution:
            def GetAvailableVariations(self, sweep: str) -> list[str]:
                return [v1_str] if sweep == "Setup1 : SteadyState" else []

        ipk.osolution = _MockSolution()

        # Case A: current variation already matches Setup1's solved V1 -> skips analyze_setup("Setup1")
        ipk.analyzed_setups.clear()
        with tempfile.TemporaryDirectory() as tmpdir:
            hp_solver.run(cfg, solve_only=True, iterations=1, ipk=ipk, write_dir=tmpdir, sleep_fn=lambda _: None)
        self.assertEqual(ipk.analyzed_setups, [])

        # Case B: variables mutated to V2 -> skips Setup1 completely and restarts directly via Setup1_HP_Iter
        for k in list(ipk._design_vars):
            ipk._design_vars[k] = "2.500000e-01cel_per_w"
        ipk.analyzed_setups.clear()
        with tempfile.TemporaryDirectory() as tmpdir:
            hp_solver.run(cfg, solve_only=True, iterations=1, ipk=ipk, write_dir=tmpdir, sleep_fn=lambda _: None)
        self.assertEqual(ipk.analyzed_setups, ["Setup1_HP_Iter"])
        self.assertNotIn("Setup1", ipk.analyzed_setups)
        args = self._edit_args_dict(ipk)
        self.assertTrue(args["Frozen Flow Simulation"])

    def test_ensure_named_selection_skips_delete_when_faces_unchanged(self) -> None:
        from hp_toolkit.aedt_cad import _ensure_named_selection

        class _TrackingEditor:
            def __init__(self) -> None:
                self.deleted: list = []

            def Delete(self, arg: list) -> None:
                self.deleted.append(arg)

        ipk = _MockIcepak(
            ns_faces={"NS_EVAP_HP1": [1, 2]},
            face_areas_mm2={1: 1000.0, 2: 1000.0},
            face_bodies={1: "HP1", 2: "HP1"},
            temp_c_by_ns={},
        )
        ipk.oeditor = _TrackingEditor()
        _ensure_named_selection(ipk, "NS_EVAP_HP1", [2, 1], existing_ns={"NS_EVAP_HP1"})
        self.assertEqual(ipk.oeditor.deleted, [])

    def test_auto_adiab_skips_missing_ns_without_probing_oeditor(self) -> None:
        probed: list[str] = []

        class _StrictEditor:
            def GetEntityIDsContainedByNamedSelection(self, name: str):
                probed.append(name)
                raise RuntimeError(f"Named selection '{name}' not found")

        ipk = _MockIcepak(
            ns_faces={"NS_EVAP_HP1": [1], "NS_COND_HP1": [3]},
            face_areas_mm2={1: 3200.0, 3: 3200.0},
            face_bodies={1: "pipes_HP1", 3: "pipes_HP1"},
            temp_c_by_ns={"NS_EVAP_HP1": 65.0, "NS_COND_HP1": 60.0},
        )
        ipk.oeditor = _StrictEditor()
        cfg = {
            "mode": "empirical",
            "setup": "Setup1",
            "initial_power": 25.0,
            "ns_pattern": "NS_{SEC}_{PIPE}",
            "pipes": {
                "HP1": {
                    "dT_vs_Q": [[13.7, 3.05, 0.82], [27.4, 5.23, 1.51], [41.1, 27.37, 17.49]],
                }
            },
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            hp_solver.run(cfg, build_only=True, ipk=ipk, write_dir=tmpdir, sleep_fn=lambda _: None)
        self.assertEqual(probed, [])

    def test_mesh_refinement_build_update_faces_fallback_and_solve_only_untouched(self) -> None:
        from hp_toolkit.aedt_icepak import apply_pipe_mesh_refinement, warn_if_pipes_solve_inside

        ipk = _MockIcepak(
            ns_faces={"NS_EVAP_HP1": [10], "NS_COND_HP1": [30]},
            face_areas_mm2={10: 3200.0, 30: 3200.0},
            face_bodies={10: "pipes_HP1", 30: "pipes_HP1"},
            temp_c_by_ns={"NS_EVAP_HP1": 65.0, "NS_COND_HP1": 60.0},
        )
        ipk.omeshmodule = _MockMeshModule()
        cfg = {
            "mode": "empirical",
            "setup": "Setup1",
            "initial_power": 25.0,
            "mesh_refinement": {
                "enabled": True,
                "target": "objects",
                "min_level": 1,
                "max_level": 3,
                "name": "_HP_Network_Mesh",
            },
            "pipes": {
                "HP1": {
                    "dT_vs_Q": [[13.7, 3.05, 0.82], [27.4, 5.23, 1.51], [41.1, 27.37, 17.49]],
                    "named_selections": {"evap": "NS_EVAP_HP1", "cond": "NS_COND_HP1"},
                }
            },
        }
        # 1) Build Only creates managed MLM Mesh Operation on owning 3D pipe objects
        with tempfile.TemporaryDirectory() as tmpdir:
            hp_solver.run(cfg, build_only=True, ipk=ipk, write_dir=tmpdir, sleep_fn=lambda _: None)
        self.assertEqual(len(ipk.omeshmodule.assign_calls), 1)
        args_d = self._args_to_dict(ipk.omeshmodule.ops["_HP_Network_Mesh"])
        self.assertEqual(args_d["Objects"], ["pipes_HP1"])
        self.assertEqual(args_d["MinLevel"], "1")
        self.assertEqual(args_d["MaxLevel"], "3")
        self.assertFalse(args_d["Local Mesh Parameters Enabled"])

        # 2) Re-building edits existing operation in place (with target='faces')
        cfg["mesh_refinement"]["target"] = "faces"
        cfg["mesh_refinement"]["min_level"] = 2
        with tempfile.TemporaryDirectory() as tmpdir:
            hp_solver.run(cfg, build_only=True, ipk=ipk, write_dir=tmpdir, sleep_fn=lambda _: None)
        self.assertEqual(len(ipk.omeshmodule.edit_calls), 1)
        args_f = self._args_to_dict(ipk.omeshmodule.ops["_HP_Network_Mesh"])
        self.assertEqual(args_f["Faces"], [10, 30])
        self.assertEqual(args_f["MinLevel"], "2")

        # 3) Solve Only NEVER touches mesh operations (preserves mesh)
        n_assign = len(ipk.omeshmodule.assign_calls)
        n_edit = len(ipk.omeshmodule.edit_calls)
        n_del = len(ipk.omeshmodule.delete_calls)
        with tempfile.TemporaryDirectory() as tmpdir:
            hp_solver.run(cfg, solve_only=True, iterations=1, ipk=ipk, write_dir=tmpdir, sleep_fn=lambda _: None)
        self.assertEqual(len(ipk.omeshmodule.assign_calls), n_assign)
        self.assertEqual(len(ipk.omeshmodule.edit_calls), n_edit)
        self.assertEqual(len(ipk.omeshmodule.delete_calls), n_del)

        # 4) Disabling mesh_refinement on Build cleans up the managed operation
        cfg["mesh_refinement"]["enabled"] = False
        with tempfile.TemporaryDirectory() as tmpdir:
            hp_solver.run(cfg, build_only=True, ipk=ipk, write_dir=tmpdir, sleep_fn=lambda _: None)
        self.assertEqual(ipk.omeshmodule.delete_calls, [["_HP_Network_Mesh"]])
        self.assertNotIn("_HP_Network_Mesh", ipk.omeshmodule.ops)

        # 5) Legacy fallback to Level when MinLevel/MaxLevel is rejected
        ipk.omeshmodule = _MockMeshModule(fail_min_max=True)
        ok = apply_pipe_mesh_refinement(
            ipk,
            {"enabled": True, "target": "objects", "min_level": 1, "max_level": 2},
            pipe_objects=["pipes_HP1"],
            face_ids=[10, 30],
        )
        self.assertTrue(ok)
        args_fb = self._args_to_dict(ipk.omeshmodule.ops["_HP_Network_Mesh"])
        self.assertEqual(args_fb["Level"], "2")
        self.assertEqual(args_fb["Objects"], ["pipes_HP1"])

        # 6) Solve Inside warning flags solid pipe bodies and stays quiet for hollow ones
        class _SolidObj:
            solve_inside = True

        class _HollowObj:
            solve_inside = False

        ipk.modeler = {"pipes_HP1": _SolidObj(), "pipes_HP2": _HollowObj()}
        self.assertEqual(warn_if_pipes_solve_inside(ipk, ["pipes_HP1", "pipes_HP2"]), ["pipes_HP1"])

    def test_mesh_refinement_config_validation(self) -> None:
        base_cfg = {
            "mode": "empirical",
            "pipes": {
                "HP1": {"dT_vs_Q": [[10.0, 2.0], [20.0, 4.0]]},
            },
        }
        bad_target = dict(base_cfg, mesh_refinement={"enabled": True, "target": "edges"})
        with self.assertRaises(ValueError):
            hp_solver.validate_config(bad_target)

        bad_order = dict(base_cfg, mesh_refinement={"enabled": True, "min_level": 3, "max_level": 2})
        with self.assertRaises(ValueError):
            hp_solver.validate_config(bad_order)

        bad_range = dict(base_cfg, mesh_refinement={"enabled": True, "min_level": 0, "max_level": 6})
        with self.assertRaises(ValueError):
            hp_solver.validate_config(bad_range)

        good_cfg = dict(base_cfg, mesh_refinement={"enabled": True, "target": "objects", "min_level": 1, "max_level": 3})
        mode, active, _ = hp_solver.validate_config(good_cfg)
        self.assertEqual(mode, "empirical")
        self.assertIn("HP1", active)


class TestGUISmoke(unittest.TestCase):
    def test_gui_lifecycle_save_reload_and_theme(self) -> None:
        import hp_network_gui

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "test_cfg.json")
            try:
                app = hp_network_gui.HPNetworkGUI(
                    config_path=cfg_path,
                    auto_refresh_aedt=False,
                    show_dialogs=False,
                )
            except Exception as exc:
                self.skipTest(f"Tk display unavailable: {exc}")
            try:
                app.toggle_theme()
                app.toggle_theme()
                saved = app.save_json(cfg_path)
                self.assertTrue(os.path.isfile(saved))
                app.load_json(saved)
                synced = app.sync_all_to_cfg()
                self.assertIn("pipes", synced)
            finally:
                app.close()


if __name__ == "__main__":
    unittest.main()
