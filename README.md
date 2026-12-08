# HP-Toolkit — Icepak heat-pipe resistance networks (PyAEDT)

`hp_network.py` builds **Network** thermal boundary conditions in Ansys Icepak
for heat pipes modelled as a lumped resistance network, following
**Zuo & Faghri (1998)** — *"A network thermodynamic analysis of the heat pipe"*
(see `zuo1998.md`) and **Guo et al. (2022)** — *"An Improved Model of the Heat
Pipe Based on the Network Method"* (see
`An_Improved_Model_of_the_Heat_Pipe_Based_on_the_Ne.md`).

## What it does

For every pipe listed in `hp_config.json` it:

1. Connects to the **active AEDT Icepak window** (`new_desktop=False`,
   `close_on_exit=False`) and releases only the gRPC handle on exit without
   closing projects or AEDT.
2. Reads the prepared **named selections** (one per section) to find and
   validate the evaporator, adiabatic, and condenser faces and convert their
   CAD areas from `model_units^2` to SI `m^2`.
3. Creates one Icepak **Network** BC per pipe (assuming hollow pipe bodies with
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
   - physical resistances live on the **R-links**;
   - if `L_adiab == 0`, falls back cleanly to a 2-section (`Evap` / `Cond`) network.

4. Computes the radial and axial resistances from the real cross-section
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

5. **Iterates**: after each Icepak solve it reads the surface-averaged
   evaporator, adiabatic (if present), and condenser face temperatures via
   Fields Summary (`ipk.post.evaluate_faces_quantity`), solves the exact nodal
   Kirchhoff balance over the active resistor network (`Wall` + `Wick` +
   `Vapor`) to recover `Q_evap`, `Q_adiab`, `Q_cond` (`Q_evap + Q_adiab == Q_cond`),
   and `T_vapor`, re-evaluates temperature-dependent resistances, and re-solves
   until `|dT_vapor| < dT_tol` and `max(|dQ_evap|, |dQ_cond|) < dQ_tol`
   (keeping the converged networks and solution intact on exit).

## Geometry contract (named selections)

Prepare one named selection per heat-pipe section in the CAD model (AEDT
2026.1+ *NamedSelections*, or legacy face *Lists*). Reference them by name in
the config under `pipes.<name>.named_selections`:

| key     | meaning                                                                           |
|---------|-----------------------------------------------------------------------------------|
| `evap`  | faces of the evaporator heat-exchange surface                                     |
| `adiab` | faces of the adiabatic section (optional; heat loss/gain is included if present)  |
| `cond`  | faces of the condenser heat-exchange surface                                      |

Each section may contain multiple faces; per-face R-links are split in
parallel by face area so the total section resistance matches the computed
value.

## Cross-section configuration (`pipes.<name>.dims`)

### Option A: Flattened / rounded-rectangle pipe (drawn as a rectangular box in CFD)

```json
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
}
```

- `r_corner` is optional: omitting it (or setting `null`) defaults to
  `min(width, height) / 2` (full semicircular ends / stadium profile); set
  `0` for a sharp rectangular pipe.
- `cfd_sharp_box` defaults to `true` for `width`/`height` pipes (expected full
  CFD lateral perimeter `2*(width + height)`); set `false` if the CAD model
  already includes the corner fillets.

### Option B: Circular cylinder pipe

```json
"dims": {
  "L_evap": "300mm",
  "L_adiab": "200mm",
  "L_cond": "500mm",
  "r_wall_out": "12.5mm",
  "r_wall_in": "10.5mm",
  "r_vapor": "9.5mm"
}
```

## Running inside AEDT

No extra packages are required beyond PyAEDT (only CPython stdlib `json`,
`csv`, `math`).

Launch `hp_network.py` directly from AEDT's **Automation → Run PyAEDT Script**
(or the AEDT Python window). The script auto-finds `hp_config.json` next to
`hp_network.py` regardless of AEDT's working directory and writes a full trace
to `hp_network.log` next to the script.

To build the networks without solving, set `"build_only": true` in
`hp_config.json`.

## Configuration reference (see `hp_config.json`)

- `project`, `design`, `setup` — optional project/design selection in the
  active AEDT window (`null` uses the currently active ones) and setup name.
- `build_only` — if `true`, builds networks and saves without solving.
- `initial_temperature` (K) — first-guess working-fluid temperature.
- `convergence.n_max_iter / dT_tol / dQ_tol` — iteration control.
- `pipes.<name>.dims` — section lengths and cross-section geometry (see above).
- `pipes.<name>.materials` — `wall_k` (or `wall_k_points`), `k_wick_solid`,
  `porosity`, `fluid_k_constant` (or temperature table `fluid_k_points` as
  `[T_K, k]`).
- `pipes.<name>.include_axial_adiabatic` — switch on/off axial wall and wick
  conduction links (default `true`).

## Outputs

- `hp_network.log` — execution trace, CAD area coverage diagnostics, and any
  errors/tracebacks.
- `results/iter_log.csv` — per iteration: section mean face temperatures
  (`T_evap`, `T_adiab`, `T_cond`), `T_vapor`, `Q_evap`, `Q_adiab`, `Q_cond`,
  `R_evap`, `R_cond`, `k_eff` per pipe.

## Notes

- Units: dimensions and temperatures in the config are parsed from strings
  (`mm`, `cm`, `m`, `K`/`kel`, `cel`); plain numbers are metres / Kelvin.
- The evaporator power is **floating**: no heat source is imposed on the
  network. To benchmark against a fixed load, impose a `Power` on the vapor
  internal node in `build_pipe_network()` instead.
