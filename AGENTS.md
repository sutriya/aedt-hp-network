# Agent Guidelines for HP-Toolkit (`hp-network`)

## Code Structure & Architectural Quality

- Run [`deslop-please`](https://github.com/deterministic-machines/deslop-please) to check for sloppy code structure.
- Errors flagged by `deslop-please` must be fixed from first principles, don't do mechanical moves to hide them.
  - `module-cycle` & `tangle`: what is the intended layer of abstraction? Which module should be at which layer?
  - `field-leak` & `shallow-module`: Why we have these fields/functions at all? What are the patterns of use? Can they be hidden behind a narrow interface? Don't fix each leak one at a time, fix them holistically.
  - `time-in-test`: what is the test waiting for? Wait for that itself, or pass the clock in and let the test set it.
  - Draw a diagram to help user understand the before and proposed after structure.

## Layered Architecture

Dependencies must flow strictly downward through these layers (no cycles, no sibling coupling, no widget/struct field leaks across module boundaries):

0. **Pure Domain & Config (`hp_toolkit/physics.py`, `hp_toolkit/config.py`)**
   - Zero dependency on PyAEDT or Tkinter.
   - `physics.py` owns units, analytical 1D/2D resistance models, empirical $\Delta T(Q)$ curve math, and Kirchhoff nodal solvers.
   - `config.py` owns JSON loading, deep merge, preset normalization, NS pattern discovery, CSV persistence, and scoped logging (`RunLogger`).
1. **Ansys AEDT / Icepak Adapters (`hp_toolkit/aedt_cad.py`, `hp_toolkit/aedt_icepak.py`)**
   - Lazy PyAEDT imports so pure logic remains testable without an AEDT installation.
   - `aedt_cad.py` owns Icepak attachment, Named Selection/FaceList resolution, face area validation, bulk NS splitting, and design inspection.
   - `aedt_icepak.py` owns Network BC construction, design-variable parameterization & in-place updates, Solve-Only probing, continuation/Frozen-Flow setup management, and batched `FieldSummary` temperature reads.
2. **Coupled Iterative Solver & Headless Entrypoint (`hp_network.py`)**
   - Mode strategies (`analytical`, `2d`, `empirical`), iterative orchestration loop `run()`, and AEDT/CLI script entrypoint (`main()`).
3. **Self-Contained GUI Panels (`hp_toolkit/gui/`)**
   - `theme.py`: Ansys light/dark theme engine, material templates, default config, formatting helpers.
   - `empirical_panel.py`, `pipes_tab.py`, `solver_tab.py`, `results_tab.py`: each panel owns its Tkinter widgets and variables privately and exposes only narrow load/commit/update methods. Sibling tabs never import each other or `hp_network_gui.py`.
4. **GUI Application Coordinator (`hp_network_gui.py`)**
   - Root window, top/bottom toolbars, tab wiring via callbacks, JSON I/O, and background AEDT worker threads.

## Verification

Before finishing changes, run:

```bash
deslop-please --lang python
python3 -m unittest discover -s tests -v
```
