# HP-Toolkit — Icepak heat-pipe resistance networks (PyAEDT)

`hp_network.py` builds **Network** thermal boundary conditions in Ansys Icepak
for single or multiple heat pipes modelled as lumped resistance networks,
following **Zuo & Faghri (1998)** — *"A network thermodynamic analysis of the
heat pipe"* (see `zuo1998.md`) and **Guo et al. (2022)** — *"An Improved Model
of the Heat Pipe Based on the Network Method"* (see
`An_Improved_Model_of_the_Heat_Pipe_Based_on_the_Ne.md`).

## What it does

For every enabled pipe listed in `hp_config.json` it:

1. Connects to the **active AEDT Icepak window** (`new_desktop=False`,
   `close_on_exit=False`) and releases only the gRPC handle on exit without
   closing projects or AEDT.
2. Expands `defaults`, `presets`, per-pipe overrides, and `ns_pattern`
   (e.g. `NS_{SEC}_{PIPE}` → `NS_EVAP_HP1`, `NS_ADIAB_HP1`, `NS_COND_HP1`).
   Disabled pipes (`"enabled": false`) have any existing Network BC removed from
   the design so they do not interfere with the CFD solve.
3. Validates all CAD faces across **every** active pipe (converting areas from
   `model_units^2` to SI `m^2`) and rejects duplicate face assignments both
   within a pipe (`evap` vs `cond`) and across different pipes (`HP1` vs `HP2`).
4. Creates one Icepak **Network** BC per pipe (assuming hollow pipe bodies with
   `solve_inside = False`) with a **3-section, 3-layer** topology
   (`Evap` / `Adiab` / `Cond`, `Wall` / `Wick` / `Vapor`):

        section faces --R_wall/2 (area-split)--> Wall<sec>
                      --(R_wall/2 + R_wick/2)--> Wick<sec>
                      --R_wick/2---------------> Vapor<sec>
        axial (wall):  WallEvap  <-R_wall_ax-> WallAdiab  <-R_wall_ax-> WallCond
        axial (wick):  WickEvap  <-R_wick_ax-> WickAdiab  <-R_wick_ax-> WickCond
        axial (vapor): VaporEvap <--1e-6-----> VaporAdiab <--1e-6-----> VaporCond

   - every node is connected (an Icepak requirement — no dangling nodes);
   - evaporator, adiabatic, and condenser faces are **floating** — heat enters
     and leaves through the CFD mesh at the faces;
   - deterministic link names (`<HP>_R_Face<id>_Wall<sec>`, `<HP>_R_Wall_Wick_<sec>`, etc.)
     and explicit `props={"Nodes": {}, "Links": {}}` prevent PyAEDT from loading
     stale links from previously saved `.aedt` files;
   - if `L_adiab == 0`, falls back cleanly to a 2-section (`Evap` / `Cond`) network.

5. Computes the radial and axial resistances from the real cross-section
   geometry (either **rounded rectangle / flattened pipe** or **circular
   cylinder**):
   - **Rounded rectangle** (`width` $W$, `height` $H$, outer corner fillet
     `r_corner` $r_c$, `t_wall`, `t_wick`):
     - exact wall/wick cross-sectional areas from inward-offset contours for
       axial conduction `R_wall_ax = L/(k_wall*A_wall)` and
       `R_wick_ax = L/(k_eff*A_wick)`;
     - radial layer conductance combining flat walls $S_{\text{flat}} = 2(W-2r_c) + 2(H-2r_c)$
       in parallel with the four rounded quarter-cylinder corners
       $G = k L \left(S_{\text{flat}}/\Delta\xi + 2\pi/\ln(r_1/r_2)\right)$
       (with logarithmic-mean perimeter fallback if corners pinch sharp);
     - maps sharp rectangular box faces in CFD ($P_{\text{CAD}} = 2(W+H)$) onto
       the real rounded-pipe resistances ($P_{\text{real}} = 2(W+H) - (8-2\pi)r_c$),
       and applies circumferential wall-fin spreading when only part of the
       section perimeter is included in a Named Selection.
   - **Circular cylinder** (`r_wall_out`, `r_wall_in`, `r_vapor`):
     handled as the exact special case $W = H = 2 r_{\text{wall,out}}, r_c = r_{\text{wall,out}}$.
   - Porous wick conductivity (Zuo & Faghri Eq. 21, screen wick):

         k_eff = k_l * ((k_l + k_s) - (1-phi)*(k_l - k_s))
                     / ((k_l + k_s) + (1-phi)*(k_l - k_s))

6. **Iterates over the coupled multi-pipe ensemble**:
   - After each Icepak solve, reads surface-averaged temperatures for **all**
     sections of **all** active pipes in a **single batched `FieldSummary`**
     call (directly referencing clean Named Selections with zero temporary
     modeler edits, falling back to `evaluate_faces_quantity` if needed).
   - Solves the exact nodal Kirchhoff balance per pipe at its live `built_temps`
     to recover `Q_evap`, `Q_adiab`, `Q_cond` (`Q_evap + Q_adiab == Q_cond`),
     and `T_vapor`.
   - Applies optional under-relaxation (`convergence.relaxation`) and
     **selective update** (`convergence.rebuild_dT_min`), updating only the
     pipes whose operating state actually changed.
   - **Solver acceleration** (`continue_from_previous` & `frozen_flow`):
     - Every created R-link is parameterized with a local design variable
       (`_hp_<link>`) so iterations `2..N` update resistances in-place via
       `SetVariableValue` without deleting/editing boundaries, preserving the
       mesh and Iteration 1's solved baseline solution.
     - Iteration 1 solves the user's base setup (full `Flow + Temperature`).
       Iterations `2..N` run on an automatically cloned helper setup
       `<Setup>_HP_Iter` linked via `RestartSoln` to Iteration 1's solved
       baseline (`ForceSourceToSolve=False`, `PreservePartnerSoln=True`),
       enabling **Frozen Flow Simulation** (energy equation only) when
       `frozen_flow` is enabled and the base setup includes flow.
     - **Solve Only** mode (`solve_only: true` or the GUI **Solve Only** button)
       skips initial network creation when active pipe boundaries already exist
       in Icepak, recovers parameterized resistance/temperature metadata, and
       starts solving directly.
   - Stops cleanly once all active pipes satisfy `|dT_vapor| < dT_tol` and
     `max(|dQ_evap|, |dQ_cond|) < dQ_tol` (keeping the converged networks and
     solution intact), flags any reverse heat flow (`Q_evap < 0`), and writes
     both the iteration history and ensemble summary CSVs.

## Geometry contract (named selections)

Prepare one named selection per heat-pipe section in the CAD model (AEDT
2026.1+ *NamedSelections*, or legacy face *Lists*). Either let `ns_pattern`
resolve them automatically (`NS_{SEC}_{PIPE}` → `NS_EVAP_HP1`, `NS_ADIAB_HP1`,
`NS_COND_HP1`) or override explicitly under `pipes.<name>.named_selections`:

| key     | meaning                                                                           |
|---------|-----------------------------------------------------------------------------------|
| `evap`  | faces of the evaporator heat-exchange surface                                     |
| `adiab` | faces of the adiabatic section (optional; auto-pattern skipped if absent in CAD)  |
| `cond`  | faces of the condenser heat-exchange surface                                      |

Each section may contain multiple faces; per-face R-links are split in
parallel by face area so the total section resistance matches the computed
value. No two pipes may share the same CAD face ID.

### Bulk Named Selections for Pipe Arrays (2–3 selections for all pipes)

When modelling an array of heat pipes where each pipe is a separate 3D body,
you do **not** need to create separate Named Selections for every pipe. Create
just **2 bulk Named Selections** (or 3 if adiabatic faces are needed):
- e.g. `NS_EVAP_ALL` — all evaporator faces of all heat pipes;
- e.g. `NS_COND_ALL` — all condenser faces of all heat pipes;
- *(optional)* `NS_ADIAB_ALL` — all adiabatic faces of all heat pipes.

Then either:
- Click **Split Bulk NS (Evap / Cond)...** in the GUI (Tab 1) to automatically
  group faces by owning 3D body (`oEditor.GetObjectNameByFaceID`), optionally
  create clean per-pipe Named Selections (`NS_{SEC}_{PIPE}`) in AEDT for
  zero-overhead batch `FieldSummary`, and import all pipes with a chosen preset;
- Or define `"bulk_named_selections"` in `hp_config.json` for headless runs:

```json
"bulk_named_selections": {
  "evap": "NS_EVAP_ALL",
  "cond": "NS_COND_ALL",
  "adiab": null,
  "preset": "cu_water_flat_12x4",
  "create_ns_in_aedt": true
}
```

## Multi-pipe & cross-section configuration (`hp_config.json`)

Shared pipe templates live under `presets` (and/or `defaults`). Each entry in
`pipes` references `"preset"` and overrides only what differs:

```json
"ns_pattern": "NS_{SEC}_{PIPE}",
"presets": {
  "cu_water_flat_12x4": {
    "include_axial_adiabatic": true,
    "dims": {
      "L_evap": "100mm",
      "L_adiab": "150mm",
      "L_cond": "100mm",
      "width": "12mm",
      "height": "4mm",
      "r_corner": "2mm",
      "t_wall": "0.5mm",
      "t_wick": "0.5mm",
      "cfd_sharp_box": true
    },
    "materials": {
      "wall_k": 385.0,
      "k_wick_solid": 385.0,
      "porosity": 0.6,
      "fluid_k_points": [[273, 0.561], [293, 0.598], [313, 0.628], [333, 0.651], [353, 0.670], [373, 0.681]]
    }
  }
},
"pipes": {
  "HP1": { "preset": "cu_water_flat_12x4" },
  "HP2": { "preset": "cu_water_flat_12x4", "dims": { "L_adiab": "200mm" } },
  "HP3": { "preset": "cu_water_flat_12x4", "enabled": false }
}
```

- `r_corner` is optional: omitting it (or setting `null`) defaults to
  `min(width, height) / 2` (full semicircular ends / stadium profile); set
  `0` for a sharp rectangular pipe.
- `cfd_sharp_box` defaults to `true` for `width`/`height` pipes (expected full
  CFD lateral perimeter `2*(width + height)`); set `false` if the CAD model
  already includes the corner fillets.
- Circular pipes continue to work identically via `r_wall_out`, `r_wall_in`,
  `r_vapor`.

## Empirical `dT(Q)` Curve Mode (`"mode": "empirical"`)

When experimental surface temperature-drop measurements
$\Delta T_{\text{surf}}(Q) = \bar{T}_{\text{evap}} - \bar{T}_{\text{cond}}$
are available for the real heat pipes, set `"mode": "empirical"` globally (one
mode applies to all pipes in the run). All analytical geometry/material
calculations and the adiabatic section are disabled so resistances are never
double-counted:

- **2-section star topology (`Evap ↔ Core ↔ Cond`)**: only `Evap` and `Cond`
  Named Selections are resolved (`Adiab` is disabled and `Q_adiab = 0`). The
  total empirical resistance $R_{\text{tot}}(Q) = \Delta T_{\text{exp}}(Q)/Q$ is
  split inversely by CAD section areas ($R_{\text{evap}} + R_{\text{cond}} = R_{\text{tot}}$)
  and parallel-weighted across faces.
- **Origin anchoring & dryout protection**: the curve is anchored at $(0, 0)$
  so $R(Q \le Q_1) = \Delta T_1 / Q_1$ stays finite as $Q \to 0$. Above
  $Q_{\max}$, $\Delta T(Q)$ extrapolates with a non-decreasing dryout slope and
  flags `over_qmax = True` (`⚠ Q > Q_max (dryout)`) in the log, CSV, and GUI.
- **Stabilized iteration**: each iteration updates $R_{\text{tot}}$ using the
  geometric mean of power-based $R(|Q|)$ and $\Delta T$-based
  $|\Delta T|/Q_{\text{exp}}(|\Delta T|)$ lookups (plus optional `relaxation`)
  to prevent limit-cycle oscillations on steep dryout knees.
- **Table & import formats**: define `"dT_vs_Q": [[Q_W, dT_K], ...]` in JSON
  presets/pipes, edit points directly in the GUI, or use **Import CSV / TXT**
  and **Paste (Excel)** (supports `,`, `;`, tab delimiters and comma decimals
  from Russian-locale Excel).

```json
"mode": "empirical",
"initial_power": 25.0,
"presets": {
  "exp_sample_50w": {
    "dT_vs_Q": [[5.0, 0.75], [15.0, 2.10], [30.0, 4.20], [45.0, 6.80], [55.0, 16.50]]
  }
},
"pipes": {
  "HP1": { "preset": "exp_sample_50w", "enabled": true }
}
```

## GUI Toolkit (`hp_network_gui.py`)

`hp_network_gui.py` provides a native Ansys-themed desktop interface built with
Python's standard `tkinter`/`ttk` and PyAEDT's `ExtensionTheme` (light/dark
toggle, no extra pip packages required).

### Launching inside AEDT

- **One-click run**: in the active Icepak window, open **Automation → Run PyAEDT Script**
  and select `hp_network_gui.py`.
- **Pin to toolbar**: open **Automation → Extension Manager → Custom**, point it
  to `hp_network_gui.py` to launch it directly from the AEDT ribbon.

### Interface overview

- **Top bar**: shows the active AEDT project/design, **Refresh from AEDT**
  (loads setups and Named Selections without freezing the UI), **Load JSON** /
  **Save JSON** (`hp_config.json`), and a Light/Dark theme switcher.
- **Tab 1 — Pipes & Geometry**:
  - Choose the global **Calculation Mode** (`Analytical (Geometry & Materials)`
    or `Empirical Curve dT(Q) [Adiabatic OFF]`) once for all pipes in the run.
  - Manage multiple pipes (`+ Add`, `Clone`, `Delete`, `Enable / Disable`),
    click **Auto-detect NS** to discover pipes from per-pipe Named Selections,
    or click **Split Bulk NS (Evap / Cond)...** to split 2–3 array-wide Named
    Selections automatically by each face's owning 3D pipe body.
  - In **Analytical** mode: switch between **Rounded Rect (CFD Box)** and
    **Circular** cross-sections, assign/edit reusable **Presets**, apply
    built-in working-fluid material templates (Copper+Water, Aluminum+Ammonia,
    SS316+Sodium), and pick Named Selections from dropdowns populated by AEDT.
  - In **Empirical** mode: build or edit `(Q [W], dT [K/°C])` curves directly in
    the table, **Import CSV / TXT**, or **Paste (Excel)** straight from the
    clipboard, and save curves to reusable presets.
  - **Live Physics Preview** recalculates resistances (or empirical curve
    `R_tot(Q)` range and `Q0` operating point) live as you edit.
- **Tab 2 — Solver & Output**: select the Icepak setup, optional project/design,
  global initial temperature, `ns_pattern`, coupled convergence controls
  (`n_max_iter`, `dT_tol`, `dQ_tol`, `relaxation`, `rebuild_dT_min`),
  solver acceleration checkboxes (**Preserve mesh & continue from previous
  solution**, **Frozen flow after iteration 1**), and CSV output paths.
- **Tab 3 — Run & Results**: displays the ensemble `ΣQ` summary, per-pipe
  results table (highlighting any reverse-flow or dryout pipes), and live
  scrolling execution log streamed from a background thread via **Build Only**,
  **Solve Only** (runs on existing Icepak networks without rebuilding before
  iteration 1), or **Build & Solve (Iterate)**.

## Running headless / script-only inside AEDT

No extra packages are required beyond PyAEDT (only CPython stdlib `json`,
`csv`, `math`, `copy`).

Launch `hp_network.py` directly from AEDT's **Automation → Run PyAEDT Script**
(or the AEDT Python window). The script auto-finds `hp_config.json` next to
`hp_network.py` regardless of AEDT's working directory and writes a full trace
to `hp_network.log` next to the script.

To build the networks without solving, set `"build_only": true` in
`hp_config.json`.

## Configuration reference (see `hp_config.json`)

- `mode` — global calculation mode for all pipes: `"analytical"` (default) or
  `"empirical"`.
- `project`, `design`, `setup` — optional project/design selection in the
  active AEDT window (`null` uses the currently active ones) and setup name.
- `build_only` — if `true`, builds networks without solving.
- `solve_only` — if `true`, skips initial network creation (verifying that all
  active pipe Network BCs already exist in Icepak) and launches the iterative
  solver directly.
- `save_project` — if `true`, calls `ipk.save_project()` once at the end of a run
  (default `false` to avoid AEDT `.asol_priv.semaphore` lock contention during
  interactive sessions).
- `initial_temperature` (K) — global first-guess working-fluid temperature
  (analytical mode; can also be overridden per pipe).
- `initial_power` (W) — optional global initial power guess $Q_0$ for iteration 1
  in empirical mode (`null` defaults to midrange `0.5 * (Q_min + Q_max)`).
- `ns_pattern` — naming pattern for auto-resolving Named Selections
  (default `"NS_{SEC}_{PIPE}"`; supports `{PIPE}`, `{pipe}`, `{SEC}`, `{sec}`).
- `convergence`:
  - `n_max_iter`, `dT_tol`, `dQ_tol` — ensemble iteration stopping criteria.
  - `relaxation` — under-relaxation factor in `(0, 1]` (default `1.0`).
  - `rebuild_dT_min` — minimum `|ΔT_eval|` (K) to update a pipe's resistances
    between iterations (default `0.05`).
  - `continue_from_previous` — if `true` (default), reuses the mesh and
    continues iterations `2..N` from Iteration 1's solved setup via
    `RestartSoln` on `<Setup>_HP_Iter`.
  - `frozen_flow` — if `true` (default), enables `Frozen Flow Simulation`
    (solves energy equation only) on iterations `2..N` whenever the base setup
    includes fluid flow.
- `presets` / `defaults` — reusable templates merged into each pipe under `pipes`.
- `pipes.<name>.enabled` — if `false`, skips the pipe and removes any existing
  Network BC with that name from the Icepak design.

## Outputs

- `hp_network.log` — execution trace, CAD area coverage diagnostics, ensemble
  `ΣQ` summary, reverse-flow warnings, and tracebacks.
- `results/iter_log.csv` — tidy long-format iteration log (one row per
  `(iter, pipe)`): `measured`, `converged`, `T_evap_K`, `T_adiab_K`,
  `T_cond_K`, `T_vapor_K`, `T_vapor_C`, `Q_evap_W`, `Q_adiab_W`, `Q_cond_W`,
  `R_evap_KW`, `R_cond_KW`, `k_eff`, `dT_K`, `dQ_W`.
- `results/pipes_summary.csv` — final per-pipe summary: `shape` (or
  `"empirical"`), `measured`, `converged`, `reverse_flow`, `over_qmax`,
  temperatures in °C/K, `Q_evap_W`, `Q_adiab_W`, `Q_cond_W`, effective thermal
  resistance `R_eff_KW`, component resistances, `k_eff`, and `Q_max_W`.
