# How Ariadne Works

This document explains, in depth, how Ariadne works: where its data comes
from, how the network and demand are constructed, how disruptions cascade,
how reroutes are chosen and verified, how costs are computed, and how the
optimiser, the machine-learning surrogate, the evaluation study, and the
dashboard fit together. It is the technical companion to
[README.md](README.md); the original design decisions are recorded in
[docs/SPEC.md](docs/SPEC.md).

**Reading guide.** Sections 2–3 give the mental model. Sections 4–10 walk
through the pipeline in execution order. Sections 11–13 cover the Phase 4
study, the Phase 6 stretch components, and the dashboard. Sections 14–17
cover reproducibility, limitations, future work, and troubleshooting.

---

## Table of Contents

- [1. Purpose, conventions, and provenance](#1-purpose-conventions-and-provenance)
- [2. System at a glance](#2-system-at-a-glance)
- [3. Phase 0: data discovery and locked decisions](#3-phase-0-data-discovery-and-locked-decisions)
- [4. Phase 1a: building the multimodal hub graph](#4-phase-1a-building-the-multimodal-hub-graph)
- [5. Study-region selection](#5-study-region-selection)
- [6. Phase 1b: synthetic shipments and capacity calibration](#6-phase-1b-synthetic-shipments-and-capacity-calibration)
- [7. Phase 2a: the disruption injector and ML-1](#7-phase-2a-the-disruption-injector-and-ml-1)
- [8. Phase 2b: the cascade engine](#8-phase-2b-the-cascade-engine)
- [9. Phase 3: rerouting policies and verification](#9-phase-3-rerouting-policies-and-verification)
- [10. Phase 3: the cost engine and sensitivity analysis](#10-phase-3-the-cost-engine-and-sensitivity-analysis)
- [11. Phase 4: the scenario study and bottleneck ranking](#11-phase-4-the-scenario-study-and-bottleneck-ranking)
- [12. Phase 6a: policy P3, the OR-Tools MILP optimiser](#12-phase-6a-policy-p3-the-or-tools-milp-optimiser)
- [13. Phase 6b: ML-2, the cascade surrogate](#13-phase-6b-ml-2-the-cascade-surrogate)
- [14. Phase 5: the dashboard and REST API](#14-phase-5-the-dashboard-and-rest-api)
- [15. Output artifacts: what every generated file means](#15-output-artifacts-what-every-generated-file-means)
- [16. Remaining future work](#16-remaining-future-work)
- [17. Reproducibility, performance, and troubleshooting](#17-reproducibility-performance-and-troubleshooting)
- [Appendix A. Module reference](#appendix-a-module-reference)
- [Appendix B. Glossary](#appendix-b-glossary)

---

## 1. Purpose, conventions, and provenance

Ariadne answers one question repeatedly and reproducibly:

> *If this hub closes, or this corridor loses capacity, for this long — which
> shipments are hurt, how far does the damage spread, what should be rerouted
> where, and what does each choice cost compared with doing nothing?*

Three conventions run through the whole project:

- **Provenance tags.** Every parameter in `config/parameters.yaml` is tagged
  `dataset` (taken from AfTS-Db v3), `cited` (taken from a published benchmark
  range), or `assumed` (a declared modeling choice). Numbers marked *assumed*
  are scenario inputs, not measured facts, and the reports say so wherever
  they appear.
- **Frozen before tuning.** The parameter file was frozen on 2026-12-04,
  before results were examined. Uncertain parameters are explored through
  low/base/high sensitivity sweeps, never by retuning the base case.
- **Determinism.** All randomness flows from a single seeded generator
  (seed `20261201`, `numpy.random.default_rng`). Identical inputs always
  produce identical outputs; test T5 enforces this.

Units are metric throughout: kilometres, km/h, hours, tonnes, and US dollars.
Time is measured in hours from simulation start (`t = 0`); the horizon is
21 days (504 hours) at a 1-hour step.

---

## 2. System at a glance

Ariadne is a unidirectional pipeline with one feedback loop (rerouted load
re-enters the cascade simulation) and one offline learner (ML-2 is trained on
simulator outputs but never feeds back into them).

```mermaid
flowchart TD
    A[AfTS-Db v3 raw layers<br/>read-only] --> B[Phase 1a Network Builder]
    B --> C[Continental hub graph<br/>371 hubs, 4,106 corridors]
    C --> D[Region selection<br/>Natural Earth adjacency]
    D --> E[Study region<br/>111 hubs, 1,217 corridors]
    E --> F[Phase 1b Shipment Generator<br/>gravity model, calibrated capacities]
    F --> G[Twin state<br/>1,000 shipments with planned routes]
    G --> H[Phase 2a Disruption Injector<br/>ML-1 severity sampling]
    G --> I[Phase 2b Cascade Engine<br/>BPR congestion, hub queues]
    H --> I
    I --> J[Phase 3 Reroute and Verify<br/>P0, P1, P2 + checks V1–V6]
    J --> I
    J --> K[Phase 3 Cost Engine<br/>low / base / high]
    K --> L[Phase 4 Evaluation<br/>34 scenarios, bottlenecks, sensitivity]
    I -. training data .-> M[Phase 6b ML-2 surrogate]
    J -. candidate paths .-> N[Phase 6a P3 MILP optimiser]
    L --> O[Phase 5 FastAPI dashboard]
    N --> L
    M --> L
```

| Stage | Module | Input | Output |
| --- | --- | --- | --- |
| Network build | `network_builder.py` | AfTS-Db v3 layers | `hubs.csv`, `corridors.csv`, graph validation summary |
| Region selection | `regions.py` | Natural Earth polygons | Ranked contiguous country groups; locked region in config |
| Demand generation | `shipment_generator.py` | Study-region graph | `shipments.csv` with planned routes; calibrated capacities |
| Disruption injection | `disruption.py` | Scenario definition / ML-1 | `Disruption` objects with active windows |
| Cascade simulation | `cascade.py` | Twin state + disruptions + optional route overrides | Per-shipment outcomes, peak utilizations, cascade metrics |
| Rerouting | `rerouter.py` | Affected shipments, candidate paths | Route overrides or infeasible flags, per policy |
| Verification | `verifier.py` | Every proposed route and cost breakdown | V1–V6 pass/fail per shipment |
| Costing | `cost_engine.py` | Actual routes and delays | Itemized costs by tier; net saving versus P0 |
| Optimisation (P3) | `optimizer_p3.py` | All affected shipments jointly | Globally optimal feasible assignment (or proven bound) |
| Surrogate (ML-2) | `surrogate_ml2.py` | 120 simulated disruptions | Trained regressor + held-out metrics (offline only) |
| Evaluation | `evaluation.py`, `sensitivity.py` | Frozen scenario library | Study tables, bottleneck ranking, figures |
| Dashboard | `app/server.py` | Processed artifacts | Interactive map and on-demand P0/P1/P2 simulation |

---

## 3. Phase 0: data discovery and locked decisions

Phase 0 (with refinements 0b and 0c) audited the primary dataset before any
simulation code depended on it. The full audit artifacts live under
`REPORTS/Artifacts/AfTS-Db_v3_Phase0{b,c}/`.

What the audit established:

- AfTS-Db v3 (Zenodo DOI 10.5281/zenodo.17861120, CC BY 4.0) is a packaged,
  already-integrated multimodal dataset — the only openly licensed option
  found that did not require assembling separate road/rail/air/maritime
  sources. All 10 files are present and their MD5 checksums match.
- The multimodal file contains **edges only** (8,658 transfer-link edges);
  there is no nodes layer.
- **Edge capacities are absent**, and the two cost CSVs hold capital and
  O&M investment tables — not freight tariffs. Speeds are sparse in the
  source (road maxspeed populated for only 8.6% of sampled edges; rail speed
  for 2.2%), so speeds come from cited defaults (Section 4).
- Maritime nodes use EPSG:3395 while edges use EPSG:4326; the builder
  reprojects maritime nodes to EPSG:4326 in memory. Raw data is read-only.
- Port capacity/turnaround fields are about 69% populated (medians:
  container 40 h, general cargo 48 h, tanker 38 h, dry bulk 94 h, ro-ro 26 h);
  vessel counts are 100% populated. Airport seat counts exist. Airline
  routes are stored in both directions (97.7% reciprocal).
- Restricting roads to secondary-and-above would strand 97 airport hubs, so
  **all road classes are kept**, with class-based speeds. Freight-usable
  transfer links (1,842) touch 467 of 470 candidate hubs; passenger-only
  links (6,816 of 8,658) are excluded from the base network.
- Rail gauge breaks occur at only 2 shared nodes, so gauge modelling is
  dropped. Single-source Dijkstra on the full road graph takes ~0.34 s,
  which made the contraction approach in Section 4 comfortably feasible.

Decisions locked on 2026-12-04 (in `config/parameters.yaml`,
`network_rules`): open rail only (`status == 'open'`); all road classes;
freight and freight/passenger transfers; hubs = seaports + inland-waterway
ports + airports with at least one route; region chosen *after* building the
graph, using Natural Earth boundaries; seaport `time_*_h` fields used as
sea-to-land transfer times with a documented fill rule.

---

## 4. Phase 1a: building the multimodal hub graph

**Module:** `ariadne/network_builder.py` · **Script:** `scripts/build_network.py`
· **Output:** `data/processed/network/` (`hubs.csv`, `corridors.csv`,
`region_candidates.csv`, `network_summary.json`)

The raw road network has ~2.1M nodes and ~2.2M edges — unusable for
shipment-level simulation. Ariadne therefore abstracts it to a **hub graph**:

1. **Hub selection.** All seaports and inland-waterway (IWW) ports, plus
   airports with at least one airline route. Each hub carries its type,
   country (ISO3), coordinates, a demand weight (airport seats, port vessel
   counts/capacities), and — for seaports — a sea-to-land transfer time.
2. **Per-mode contraction.** For each mode separately (road, rail, maritime,
   IWW, air), the detailed network is contracted between hub pairs:
   shortest paths on the detailed graph become **corridor edges** with
   `length_km`, `speed_kmh`, `free_flow_time_h = length / speed`, and
   low/base/high `cost_rate_*` (USD per tonne-km). Air edges use great-circle
   distance at 780 km/h; maritime at 28 km/h (~15 knots); IWW at 18 km/h.
   Road speeds come from the class table in config (motorway 80 km/h down to
   track 20 km/h); rail prefers the dataset's `speed_freight`, clamped to
   10–120 km/h with a 40 km/h default.
3. **Transfer links.** At multi-modal hubs, mode-change edges carry a time
   and a fee per tonne. Sea-to-land times prefer the port's
   `time_container_h` field, fall back through the other turnaround fields,
   and finally use the observed container median (40.5 h). Other mode pairs
   use assumed terminal handling times (air–land 8 h, rail–road 12 h,
   IWW–land 18 h, rail–IWW 16 h).
4. **Sparse contraction.** Full mode graphs are contracted with
   `scipy.sparse.csgraph.dijkstra`. NetworkX is used only on the abstracted
   graph (≤470 hubs). A dominated-shortcut pruning step removes corridor
   edges that are never useful (strictly dominated by an alternative).
5. **Validation.** The builder asserts the hub graph is connected, has no
   orphan hubs, and passes unit sanity checks. Road circuity (network
   distance ÷ great-circle distance) has a median of 1.4556 across the
   continental graph — i.e., real road paths are ~46% longer than crow-flies
   distance, which is exactly why lengths come from the network, not geometry.

Result: **371 hubs, 4,106 corridors, 100% connected**, all five modes active.
Measured build time on the development machine: ~302 s for the one-time
full-continent contraction; downstream phases load the CSVs in well under a
second and never re-read the 1.6 GB road file.

**Output schemas.** `hubs.csv`: `hub_id, name, iso3, hub_type, lon, lat,
weight, sea_transfer_time_h`. `corridors.csv`: `from_hub, to_hub, mode,
length_km, speed_kmh, free_flow_time_h, cost_rate_low, cost_rate_base,
cost_rate_high`. A corridor is a directed edge; the key used everywhere in
code is the tuple `(from_hub, to_hub, mode)`, serialized as
`"from_hub|to_hub|mode"`.

---

## 5. Study-region selection

**Module:** `ariadne/regions.py`

Running continental-scale studies would be slow and would mostly exercise
sparse subnetworks, so the experiments use one locked region, selected by a
principled, reproducible rule rather than by hand:

1. Load Natural Earth Admin-0 polygons (using `ADM0_A3`/`ISO_A3_EH`, mapping
   Somaliland's `SOL` to `SOM`) and derive **land-border adjacency** between
   countries. (An earlier edge-derived adjacency table produced 317 country
   pairs — far too many for land borders — and was rejected.)
2. Enumerate all **contiguous** country groups of 4–7 countries containing at
   least one seaport, one IWW port, one airport, and 500 km of open rail.
3. Rank groups by hub/corridor density in the built graph.

The winner, frozen in config, is the **North–West Africa Multimodal
Corridor**: `DZA, EGY, LBY, MAR, NER, NGA, TUN` — 111/111 hubs in a single
connected component, all 5 modes active, 16,016 km of open rail, and 1,217
internal corridors. That density of alternatives is what makes rerouting
experiments informative.

---

## 6. Phase 1b: synthetic shipments and capacity calibration

**Module:** `ariadne/shipment_generator.py` · **Script:**
`scripts/generate_shipments.py` · **Output:** `data/processed/study_region/`

No observed freight demand is public for this network, so demand is
**synthetic and declared as such**. The generator is deterministic given the
seed; change the seed and you get a different, equally valid demand realization.

### 6.1 Gravity-model origin–destination sampling

Each hub gets a normalized weight: `log1p(raw weight)` normalized within its
own hub type (so airports' ~10⁶ seats do not swamp ports' ~10² vessel
counts), scaled by role (seaport 1.4, airport 1.0, IWW port 0.7). The score
for an ordered pair `(i, j)` is:

```
score(i→j) = (wᵢ · wⱼ) / max(dᵢⱼ, 25 km)^γ        with γ = 1.0
```

Pairs are sampled with `rng.choice(..., p = score / Σ score)` in batches,
skipping pairs with no feasible route (at most 10× oversampling attempts).

### 6.2 Planned routes on a mode-expanded graph

Routes are planned on a **mode-expanded graph** whose states are
`(hub, mode)` pairs plus `(hub, START)` / `(hub, END)` connectors. Corridor
edges keep the arrival mode; transfer edges connect `(hub, m₁) → (hub, m₂)`
for `m₁ ≠ m₂` with weight `w_time · t_transfer + w_cost · fee`, and corridor
edges weigh `w_time · t + w_cost · (length · rate)` with `w_time = 1.50`
USD/h/tonne and `w_cost = 1.00`. Dijkstra on this graph yields the
minimum-generalized-cost multimodal route. Because transfers are explicit
edges carrying time and fee, a route may only change mode where the hub
genuinely supports both modes — the same constraint the verifier later
checks as V3.

### 6.3 Shipment attributes

- **Ready time:** uniform in `[0, 0.6 × horizon]` (0–302.4 h), snapped to the
  1-hour grid.
- **Volume:** log-normal around the frozen median 25 t (σ = 0.65), clipped to
  [5, 150] t. **Value per tonne:** log-normal around 2,500 USD/t (σ = 0.70),
  clipped to [500, 15,000] USD/t. Shipment value = volume × value/tonne.
- **Deadline:** `ready + planned_transit × (1 + 0.25)` — a 25% slack over the
  planned transit time (slack is swept 0.20/0.25/0.35 in sensitivity runs).
- **Planned cost:** linehaul + transfer handling at base rates.

Final demand: **1,000 shipments**, 17.9% multimodal, 31.4% cross-border;
1,642 maritime, 1,127 road, 92 rail, 49 air, and 9 IWW legs; total planned
base cost $4,588,444.93. Stored as JSON strings in `planned_path_hubs` /
`planned_path_modes` so every downstream stage reads the same route.

### 6.4 Capacity calibration

AfTS-Db has no capacities, so capacities are *derived* from the demand
itself. The generator replays every planned route onto a per-step load ledger
(corridor tonnes per hour-step; hub transfer tonnes per hour-step), then sets
each capacity to:

```
capacity = max(min_capacity,  p95(active-step load) / 0.65)
```

with floors of 200 t/step (corridors) and 150 t/step (hub transfers). The
95th percentile (not the maximum) keeps a handful of peak hours from
dictating the whole network; dividing by the 0.65 target puts baseline
utilization at 65% — busy enough for congestion to matter, slack enough for
reroutes to exist. Corridors and hubs with no baseline flow get the floor
capacity. The multipliers 0.7×/1.0×/1.3× around this calibration are exactly
the `cap_low / base / cap_high` sensitivity axis (Section 10).

`study_region/hubs.csv` gains `transfer_capacity_tonnes_per_step`;
`study_region/corridors.csv` gains `capacity_tonnes_per_step`.

---

## 7. Phase 2a: the disruption injector and ML-1

**Module:** `ariadne/disruption.py`

A `Disruption` is a small immutable record: target type (`node` or `edge`),
target id (hub id, or `"from|to|mode"`), start hour, duration, and
`capacity_multiplier ∈ [0, 1]` (0 = full closure; values in between scale
effective capacity during the active window `[start, start+duration)`). Edge
disruptions are bidirectional by default. The dashboard and the study both
construct these objects directly; nothing else needs to know how a scenario
was produced.

Two scenario sources exist:

- **Scripted scenarios** (`build_scripted_scenarios`): reproducible,
  high-impact closures derived from the busiest planned-traffic elements
  (busiest seaport 48 h closure, maritime corridor 72 h closure, etc.).
- **Seeded random scenarios** (`sample_random_disruptions`): 30 disruptions
  sampled from the ML-1 severity model (below), seeded for reproducibility.

### ML-1: delay-severity model

ML-1's job is narrow: when a scenario needs a *realistic* duration and
severity instead of a round number, sample them from distributions fitted to
real delay records (US DOT BTS Airline On-Time data).

- `DelaySeverityModel.fit_from_bts_csv` fits **log-normal and Weibull**
  candidates by maximum likelihood on positive delay hours and selects by
  Kolmogorov–Smirnov statistic; `validate_held_out` reports pinball loss on a
  held-out split.
- If no BTS CSV is present locally, the model falls back to a **frozen
  parametric log-normal** (median ≈ 6 h air-disruption duration, right tail).
  The twin works either way; only the realism of sampled durations changes.
- BTS data is airline-only, so non-air durations are scaled by declared
  multipliers (road 1.5×, rail 2.0×, IWW 2.5×, maritime 3.0×). This
  limitation is stated wherever ML-1 results are reported.
- A LightGBM quantile model conditioned on cause/time features was considered
  and deliberately not implemented; see Section 16.

ML-1 is a calibration component, not the core: deleting it changes scenario
durations, not the twin's mechanics.

---

## 8. Phase 2b: the cascade engine

**Module:** `ariadne/cascade.py` · **Entry point:** `run_cascade_simulation`

The cascade engine is a plain, deterministic, time-stepped loop — no
event-driven machinery. Each shipment is a state machine:

```
not_ready → in_transit ⇄ transferring → delivered
                    ↘ held (still en route at horizon)   ·   infeasible (if flagged)
```

At every 1-hour step (504 steps), the engine:

1. **Activates** shipments whose ready time has arrived.
2. **Aggregates load:** sums tonnes on each active corridor and each active
   hub transfer, applying disruption multipliers to obtain *effective*
   capacity (`capacity × multiplier × global capacity scale`).
3. **Advances progress** by `step / effective_travel_time`, where corridor
   time follows the **BPR function**:

   ```
   t(flow) = t₀ · (1 + α · (flow / effective_capacity)^β),   α = 0.15, β = 4 (base)
   ```

   with `t₀` the free-flow time. Transfers advance against the hub's
   per-step service capacity the same way, so an oversubscribed hub simply
   stretches transfer times (queueing delay) instead of teleporting freight.
   A shipment whose current leg depends on a fully closed element
   (`multiplier = 0`) does not advance; its waiting time accumulates as
   blocked hours.
4. **Records peak utilization** per corridor and hub (against nominal,
   undisrupted capacity — this is how secondary overloads are detected).

Route overrides and infeasible flags are inputs, not decisions: the engine
runs whatever route each shipment is given. That separation is what lets
P0–P3 be compared on *identical* simulation machinery.

**Outcomes and metrics.** Every shipment ends `delivered`, `held`, or
`infeasible` (conservation, test T3 — nothing is created or lost). Per
shipment: arrival, delay versus the undisrupted baseline, lateness versus
deadline, blocked hours, queue-wait hours, and an `is_late` flag (infeasible
and held shipments count as late, with NaN delay/lateness rather than a
fabricated number). Aggregate metrics: delivered/held/infeasible counts,
ETA-changed count, late count, total delay-hours and lateness-hours,
**overloaded secondary edges** (peak utilization > 1 on edges that are not
themselves disrupted — the herding detector), and cascade depth in hops
(shortest path from the disruption to the farthest delayed hub) and hours.

---

## 9. Phase 3: rerouting policies and verification

**Modules:** `ariadne/rerouter.py`, `ariadne/verifier.py` ·
**Entry points:** `run_policy`, `compare_policies_on_scenario`

### 9.1 Which shipments are affected?

`identify_affected_shipments` flags every shipment whose planned route
touches a disrupted node, or a disrupted directed edge (either direction for
bidirectional disruptions), during the disruption's active window. Only
affected shipments are rerouted; unaffected shipments stay on their planned
routes and form the fixed background load that any new route must share
capacity with.

### 9.2 The four policies

Candidate routes come from the mode-expanded graph with disrupted elements
filtered out, enumerated with Yen-style k-shortest-paths (`k = 5` in config).

| Policy | Behavior | What it demonstrates |
| --- | --- | --- |
| **P0** — Do nothing | Shipments keep planned routes and wait out the disruption | Baseline; the yardstick for delay and cost |
| **P1** — Greedy | Each affected shipment independently takes its first structurally valid (V1–V3) candidate; no shared capacity accounting | The herding effect: everyone piles onto the same alternative |
| **P2** — Capacity-aware | Affected shipments are committed **sequentially, most urgent first** (ascending deadline slack, shipment id as tie-break) against a time-indexed capacity ledger preloaded with all unaffected traffic. A candidate is accepted only if every corridor and hub step it uses stays within effective capacity | The main proposed policy: fast, feasible, zero capacity violations |
| **P3** — MILP optimiser | All affected shipments are assigned simultaneously by an OR-Tools mixed-integer program (Section 12) | The quality ceiling: how close sequential P2 gets to global optimality |

The **capacity ledger** is the key mechanism in P2 (and P3): two dictionaries,
`edge_step_load[(from,to,mode)][step]` and `hub_step_load[hub][step]`,
accumulating tonnes per hour-step. Unaffected shipments are committed first;
each accepted reroute adds its footprint; the verifier's V4 check then runs
against the ledger state *including* previously accepted reroutes. A shipment
for which no candidate passes is added to `infeasible_ids` — flagged, costed
with horizon penalties, and never silently dropped (test T3 still holds).

### 9.3 Verification: checks V1–V6

Every proposed (and, in the dashboard, every displayed) route is checked by
`verify_route`:

| Check | Question answered |
| --- | --- |
| V1 | Does the route avoid every disrupted element for the whole of its active window? |
| V2 | Is the route connected end-to-end over existing corridors, origin → destination? |
| V3 | Does every mode change happen at a hub that supports both modes? |
| V4 | Does any corridor or hub exceed effective capacity at the steps the shipment actually uses it? |
| V5 | Does the shipment arrive by its deadline? If not, the exact shortfall in hours is reported (a late-but-feasible route is flagged, not hidden) |
| V6 | Do the itemized cost components sum to the reported total (within 2% rounding tolerance)? |

`structurally_valid` = V1∧V2∧V3 (a legal detour); `capacity_valid` adds V4
(the standard P2/P3 require). Test T7 (mutation testing) feeds deliberately
broken routes — disconnected, capacity-violating, illegally transferring —
and asserts the verifier catches each one.

---

## 10. Phase 3: the cost engine and sensitivity analysis

**Modules:** `ariadne/cost_engine.py`, `ariadne/sensitivity.py`

### 10.1 Itemized costs

Per shipment, at each tier (low/base/high):

```
total = linehaul + transfer_handling + delay_holding + expedite_premium + sla_penalty
linehaul          = Σ_edges  length_km · rate[mode, tier] · volume
transfer_handling = Σ_xfers  fee[hub, mode_pair, tier] · volume
delay_holding     = delay_days · holding_rate[tier] · shipment_value      (0.10%/day base)
expedite_premium  = premium[mode_upgrade, tier] · volume                 (only on mode upgrade to a faster mode)
sla_penalty       = max(0, lateness_days) · penalty_rate[tier] · value   (1.0%/late day base)
```

Infeasible shipments accrue holding/SLA penalties to the horizon instead of
linehaul — which is precisely why P2, which flags slightly more shipments
infeasible under saturation than P1, can cost marginally more while delaying
less. Results are always reported as **net saving versus P0 on identical
inputs**, per tier. A single point estimate would imply precision the inputs
do not have.

### 10.2 Sensitivity sweep

`run_sensitivity_sweep` replays one scenario on a five-point grid —
`cap_low` (0.7×), `base`, `cap_high` (1.3×), `bpr_mild` (α=0.10, β=3), and
`bpr_steep` (α=0.25, β=5) — for P0/P1/P2, recording delay, overloads,
infeasible counts, and per-tier costs and savings at each point. The grid is
deliberately small and legible: it answers "do the rankings survive plausible
parameter error?" (in the headline scenarios: yes — P1 and P2 coincide at
`cap_high`, and P2's advantage appears exactly where capacity binds, at
`cap_low`). A SALib variance-decomposition analysis is listed as future work
(Section 16).

---

## 11. Phase 4: the scenario study and bottleneck ranking

**Module:** `ariadne/evaluation.py` · **Script:** `scripts/run_phase4_study.py`
· **Output:** `data/processed/phase4/`

"Backtest" in Ariadne means something specific and is always stated as such:
replaying a **frozen library of 34 scenarios** (4 scripted + 30 seeded-random
ML-1 scenarios) across P0–P2 on identical inputs. It is not a claim to
reproduce any historical event — no such ground truth exists in the data.

- `run_backtest_suite` executes every scenario × policy combination and
  exports `backtest_scenarios.csv` (one row per scenario × policy);
  `summarize_backtest_results` aggregates means, infeasible counts, and
  savings, and records that P2 produced **zero capacity violations across
  all 34 scenarios** (test T4 at study scale).
- `rank_network_bottlenecks` probes the 12 busiest hubs and 12 busiest
  corridors (by planned-traffic hits) with a standardized **48-hour full
  closure** at hour 48, under both P0 and P2, and ranks by P0 delay and
  percentage reduction. Output: `bottleneck_ranking.csv`. The top of the
  ranking is dominated by seaports (Sfax, Tangier-Mediterranean, Oran — see
  README headline results).
- `generate_study_figures` writes four PNGs to `phase4/figures/`:
  delay-versus-cost Pareto by policy, bottleneck ranking bars, sensitivity
  sweep lines, and net-savings ranges (low/base/high whiskers).
- `export_phase4_study` writes `phase4_study_report.md` and
  `study_summary.json` (the machine-readable aggregate the dashboard serves).

**Terminology used in Phase 4 outputs.** *Secondary overload* = a
non-disrupted corridor whose peak utilization exceeds 1.0 during the cascade.
*Herding* = P1 increasing secondary overloads relative to P0. *Infeasible* =
no verified route exists within the horizon under that policy.

---

## 12. Phase 6a: policy P3, the OR-Tools MILP optimiser

**Module:** `ariadne/optimizer_p3.py` · **Entry point:**
`run_policy_p3_ortools`

P3 answers: *what is the best achievable joint rerouting, if all affected
shipments are assigned simultaneously?* It is a candidate-path MILP:

- **Candidate pool.** For each affected shipment, the top-`k` (k=5)
  structurally valid (V1–V3) disruption-avoiding paths from the same
  mode-expanded graph P1/P2 use. Unaffected shipments are committed to the
  capacity ledger first, exactly as in P2, so their load is a fixed constant.
- **Variables.** One binary `x[s, p]` per (shipment, candidate path), plus
  one binary `y[s]` marking shipment `s` infeasible (unassigned).
- **Constraints.** Each shipment selects exactly one path or is marked
  infeasible (`Σ_p x[s,p] + y[s] = 1`). For every corridor and every
  hour-step, committed load + Σ (selected paths using that corridor at that
  step × volume) ≤ effective capacity; likewise for hub transfer steps.
  These are the time-indexed capacity constraints that make the assignment
  feasible *in the cascade engine's own terms*, not just on paper.
- **Objective.** Minimize total base-tier cost: linehaul + transfer +
  expedite premium for selected paths, plus holding/SLA-style penalties for
  infeasible shipments (so the optimiser trades off reroute cost against
  abandonment exactly as the cost engine prices it).
- **Solver.** OR-Tools `pywraplp` (CBC, falling back to SCIP), 15-second
  limit by default. Solver status, variable/constraint counts, and solve
  time are returned in `solver_meta`. In the cascade-lab experiment: 72
  variables, 1,981 constraints, `OPTIMAL` in 0.25 s.

Every MILP assignment is then passed through the same cascade simulation and
verifier as P2, and P3 is verified to produce **zero capacity violations**
(test T4 for P3). Its scientific role is calibration: on the headline
scenarios P2's delay/cost sits within ~0–0.5% of the P3 optimum, which is the
evidence that the fast sequential policy is near-optimal where it matters.

---

## 13. Phase 6b: ML-2, the cascade surrogate

**Module:** `ariadne/surrogate_ml2.py` · **Entry point:**
`train_and_evaluate_surrogate`

ML-2 predicts **total cascade delay-hours** from disruption features alone,
so interactive what-if questions get an answer in microseconds instead of a
full simulation. It is trained and evaluated against the simulator itself —
it predicts the simulator, not reality, and is reported that way.

- **Training data.** 120 disruptions (scripted + seeded-random) run through
  the real cascade engine under P0; target = `log1p(total_delay_hours)`
  (the delay distribution is heavily zero-inflated: most scenarios delay
  nothing, a few delay a great deal). Split 90 train / 30 held-out test.
- **Features (14, leakage-free).** Extracted strictly from the disruption
  record and the *baseline planned* schedule — never from post-disruption
  outcomes: `is_node`, `start_time_h`, `duration_h`, `capacity_multiplier`,
  `severity_cut`, one-hot mode (5), `baseline_shipments_touching`,
  `baseline_shipments_in_window`, `baseline_tonnes_in_window`, and
  `target_degree` (hub degree, or the minimum endpoint degree for an edge).
- **Model.** scikit-learn `GradientBoostingRegressor` on the log target,
  predictions exponentiated back to hours.
- **Verified held-out performance.** MAE 1.10 h, RMSE 3.67 h, Spearman rank
  correlation 0.61, R² 0.15 — modest regression scores that are nonetheless
  useful because the *ranking* of disruptions is preserved (Spearman), which
  is what triage needs. Mean prediction time 0.0116 ms versus 140.5 ms for
  the simulator: a **12,155× speedup**. Most important features: duration
  (0.43), baseline tonnes in window (0.29), baseline shipments in window
  (0.12). Outputs: `ml2_held_out_predictions.csv`, metrics in
  `phase6_summary.json`.

ML-2 is an offline analysis artifact. The dashboard does not call it;
interactive simulation always runs the real engine.

### Phase 6c: the Multi-OD Cascade Lab

**Module:** `ariadne/cascade_lab.py` · **Entry point:**
`run_multi_od_cascade_lab`

The lab isolates *pure spillover* in a controlled experiment on the real
study region: 24 primary shipments from 20 distinct origins to 17 distinct
destinations converge through one maritime choke corridor
(`port_115|port_733|maritime`); 40 background shipments never touch the choke
point but share its bypass corridors. Closing the choke point then separates
**primary impact** (shipments directly disrupted) from **secondary cascade**
(background shipments delayed only because displaced traffic congests their
corridors). P0–P3 are benchmarked on both populations; outputs are
`cascade_lab_comparison.csv` and `cascade_lab_shipments.csv`. This is the
cleanest evidence in the project for the herding mechanism, because the
background shipments cannot be affected by anything except congestion
spillover.

---

## 14. Phase 5: the dashboard and REST API

**Files:** `app/server.py`, `app/static/index.html` ·
**Launch:** `uvicorn app.server:app --port 8000`

The dashboard is built under two constraints: it must run **fully
offline** (no tiles, fonts, or APIs fetched at runtime), and it must only
ever show numbers the engine actually produced. Country polygons are bundled
Natural Earth shapes rendered server-side into proportional SVG paths; the
frontend is a single static HTML file served by FastAPI.

`TwinStore` loads once (lazily, on first request): study-region hubs,
corridors, shipments; the undirected country border paths for the map; and
the Phase 4 tables. It also precomputes the undisrupted baseline cascade, so
every simulation is a delta against an identical baseline.

| Endpoint | Returns |
| --- | --- |
| `GET /` | Dashboard single-page application |
| `GET /api/network` | Hubs, corridors, and country border paths for the map |
| `GET /api/shipments` | Default shipment set for the track view |
| `GET /api/shipment/{id}/track?time_h=…` | One shipment's planned path and progress fraction at time `t` (linear interpolation along planned transit) |
| `POST /api/simulate` | Full P0/P1/P2 comparison for one disruption (below) |
| `GET /api/phase4/backtest` | Phase 4 per-scenario × per-policy table |
| `GET /api/phase4/bottlenecks` | Bottleneck ranking table |
| `GET /api/phase4/sensitivity` | Sensitivity sweep table |
| `GET /api/config` | The frozen configuration actually in use |

`POST /api/simulate` accepts `{targetType: hub|corridor, targetId,
startTimeH (0–504), durationH (1–240), capacityRemainingPct (0–100),
policy: P0|P1|P2}`. It builds one `Disruption`, runs
`compare_policies_on_scenario` on the cached baseline, and returns: KPI rows
for all three policies, the itemized low/base/high cost table and net saving
for the selected policy, plan-versus-actual comparison bars, and up to 80
shipment rows — rerouted-with-detour shipments first, so the map immediately
shows original versus new routes — each with planned path, actual path, mode
chains, delay, cost, status, and its V1–V6 verification dict. Invalid target
ids fall back to the first hub/corridor rather than erroring, so the UI can
never wedge on stale selections.

---

## 15. Output artifacts: what every generated file means

| Path | Produced by | Contents |
| --- | --- | --- |
| `data/processed/network/hubs.csv` | Phase 1a | 371 continental hubs (schema in Section 4) |
| `data/processed/network/corridors.csv` | Phase 1a | 4,106 corridors with free-flow times and tiered cost rates |
| `data/processed/network/region_candidates.csv` | Phase 1a/5 | Ranked contiguous country groups considered for the study region |
| `data/processed/network/network_summary.json` | Phase 1a | Validation results, region summary, seaport fill value |
| `data/processed/study_region/hubs.csv` | Phase 1b | 111 study-region hubs + calibrated `transfer_capacity_tonnes_per_step` |
| `data/processed/study_region/corridors.csv` | Phase 1b | 1,217 corridors + calibrated `capacity_tonnes_per_step` |
| `data/processed/study_region/shipments.csv` | Phase 1b | 1,000 shipments with planned routes, times, deadlines, planned costs |
| `data/processed/study_region/study_region_summary.json` | Phase 1b | Demand statistics and calibration summary |
| `data/processed/phase3/` | Phase 3 evaluation | Policy/cost/sensitivity evaluation tables for the study region |
| `data/processed/phase4/backtest_scenarios.csv` | Phase 4 | One row per scenario × policy: delay, late, overloads, infeasible, costs, savings |
| `data/processed/phase4/bottleneck_ranking.csv` | Phase 4 | Closure-impact ranking for top hubs/corridors (P0 vs. P2) |
| `data/processed/phase4/sensitivity_sweep.csv` | Phase 3/4 | Five-point capacity/BPR grid × policy outcomes |
| `data/processed/phase4/figures/*.png` | Phase 4 | Pareto plot, bottleneck bars, sensitivity lines, savings ranges |
| `data/processed/phase4/phase4_study_report.md` | Phase 4 | Human-readable study report |
| `data/processed/phase4/study_summary.json` | Phase 4 | Machine-readable aggregates and comparisons |
| `data/processed/phase6/p3_benchmark_comparison.csv` | Phase 6a | P0–P3 comparison incl. solver status and optimality gap |
| `data/processed/phase6/ml2_held_out_predictions.csv` | Phase 6b | Per-disruption true vs. predicted delay on the held-out split |
| `data/processed/phase6/cascade_lab_*.csv` | Phase 6c | Primary vs. background shipment outcomes per policy |
| `data/processed/phase6/phase6_summary.json` | Phase 6 | Solver metadata, ML-2 metrics, feature importances, lab anatomy |

`data/raw/` is read-only input. Files under `data/processed/` are generated;
regenerate them with the scripts rather than editing them by hand.

---

## 16. Remaining future work

Phases 0–6 are complete, including everything originally classed as stretch
or optional work (P3 optimiser, ML-2 surrogate, cascade lab, dashboard,
sensitivity sweep). What genuinely remains, in priority order:

1. **Real-data calibration.** Replace synthetic gravity-model shipments and
   assumed/calibrated capacities and freight rates with observed demand and
   tariff data if a suitable openly licensed source becomes available; re-run
   the sensitivity sweep afterwards. (AfTS-Db contains no shipment demand,
   edge capacities, or freight tariffs — confirmed in Phase 0.)
2. **Live synchronisation.** Connect live feeds (port/airline operations, AIS
   vessel tracking) to move from a simulation-based prototype to a true live
   digital twin. This was explicitly out of scope for the current project.
3. **Historical validation.** Validate cascade predictions against documented
   real disruptions with known outcomes; no such ground truth exists in the
   current data, so validation is by behavior tests (T1–T7), baselines, and
   sensitivity only.
4. **Full ML-1 calibration.** Fit ML-1 on the full multi-year BTS record and
   add non-air delay data for road/rail/maritime modes; a LightGBM quantile
   model conditioned on cause and time features is a possible extension. The
   current implementation uses a SciPy log-normal/Weibull fit with a frozen
   parametric fallback.
5. **External context APIs (optional).** Open-Meteo weather lookups for
   scenario narratives and Nominatim place-name search. The dashboard
   currently runs fully offline and needs no API key.
6. **Broader coverage.** Extend the study beyond the locked 7-country
   North–West Africa region to the full 371-hub continental network that
   Phase 1a already built; run the passenger-transfer-links variant as a
   sensitivity case.
7. **Method refinements (optional).** SALib global sensitivity analysis
   (variance decomposition) in place of the current capacity/BPR grid sweep,
   and an event-driven cascade engine if finer timesteps than 1 h are ever
   needed.

---

## 17. Reproducibility, performance, and troubleshooting

**Reproducibility checklist.** To reproduce a published number you need
exactly four things: the same commit, the same `config/parameters.yaml`
(frozen 2026-12-04), the same seed (`20261201` in `meta.seed`), and the same
processed artifacts (or a rebuild from the same raw files). Determinism is
guaranteed structurally — one seeded `numpy` generator, no wall-clock or
dictionary-order dependence in any reported metric — and enforced by test T5.

**Performance expectations** (development machine, 16 cores / 15 GiB RAM):
dashboard and tests run in seconds; the Phase 4 study (34 scenarios × 3
policies, plus 24 bottleneck probes) takes ~45 s; the one-time continental
network contraction takes ~5 minutes and needs more RAM headroom for the
2.25M-edge road graph — `requirements-gpu-cu12.txt` exists for machines where
that step is run with GPU/high-memory assistance, but it is optional and
never required downstream. The P3 MILP has a 15-second solver limit per call
and reports `OPTIMAL` well inside it at study scale.

**Common issues.**

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Dashboard starts but shows no map data | Processed artifacts missing or moved | Run `scripts/build_network.py` then `scripts/generate_shipments.py`, or restore `data/processed/` from the repository |
| `pytest` module not found | Wrong environment | Use the documented environment: `conda run -n ard pytest -v tests/` after installing `requirements.txt` |
| A rerun gives different delays | Seed or config changed | Check `meta.seed` and the frozen config hash; results are only comparable under identical seed + config |
| P3 raises "solver unavailable" | OR-Tools not installed | Install from `requirements.txt` (≥ 9.11); CBC is bundled, SCIP is the fallback |
| Network rebuild is slow / out of memory | Full-road contraction is the one heavy step | Run on the high-memory machine, or skip the rebuild — downstream phases only need the CSVs in `data/processed/` |
| ML-1 uses fallback durations | No BTS CSV found locally | Expected and supported: the frozen parametric fallback engages automatically; place a BTS on-time CSV under `data/raw/` and refit to calibrate |

---

## Appendix A. Module reference

| Module | Responsibility | Key entry points |
| --- | --- | --- |
| `ariadne/config.py` | Locate project root; load and validate the frozen YAML config | `load_config`, `find_project_root` |
| `ariadne/network_builder.py` | Hub selection, per-mode Dijkstra contraction, transfer times, graph validation, artifact I/O | `build_multimodal_network`, `validate_hub_graph`, `load_network_artifacts` |
| `ariadne/regions.py` | Natural Earth adjacency, contiguous-group enumeration, region ranking | `build_country_adjacency`, `rank_study_regions` |
| `ariadne/shipment_generator.py` | Gravity demand, mode-expanded routing, capacity calibration, region extraction | `generate_synthetic_shipments`, `build_study_region_dataset`, `calibrate_capacities` |
| `ariadne/disruption.py` | Disruption record, scripted/random scenario builders, ML-1 severity model | `Disruption`, `DelaySeverityModel`, `build_scripted_scenarios`, `sample_random_disruptions` |
| `ariadne/cascade.py` | Time-stepped BPR cascade simulation and metrics | `run_cascade_simulation` |
| `ariadne/rerouter.py` | Affected-shipment detection, policies P0–P2, capacity ledger | `run_policy`, `compare_policies_on_scenario` |
| `ariadne/verifier.py` | Independent V1–V6 route and cost verification | `verify_route`, `verify_cost_breakdown` |
| `ariadne/cost_engine.py` | Itemized low/base/high costing, net saving versus P0 | `compute_policy_costs`, `evaluate_cost_range` |
| `ariadne/sensitivity.py` | Five-point capacity/BPR sweep | `run_sensitivity_sweep` |
| `ariadne/evaluation.py` | Scenario suite, bottleneck ranking, figures, study export | `run_backtest_suite`, `rank_network_bottlenecks`, `export_phase4_study` |
| `ariadne/optimizer_p3.py` | Global MILP rerouting (P3) | `run_policy_p3_ortools` |
| `ariadne/surrogate_ml2.py` | Leakage-free features, gradient-boosted surrogate training/evaluation | `extract_disruption_features`, `train_and_evaluate_surrogate` |
| `ariadne/cascade_lab.py` | Controlled multi-OD primary-vs-spillover experiment | `run_multi_od_cascade_lab` |
| `app/server.py` | FastAPI dashboard backend and REST API | `app` (ASGI), `TwinStore` |

---

## Appendix B. Glossary

- **Corridor** — a directed hub-to-hub edge for one mode, obtained by
  contracting the detailed network. Key: `(from_hub, to_hub, mode)`.
- **Hub** — a seaport, inland-waterway port, or qualifying airport where
  freight can originate, terminate, or change mode.
- **Twin state** — the complete mutable snapshot the simulation reasons
  over: hub graph, corridor capacities, and all shipments with planned
  routes, ready times, and deadlines.
- **Affected shipment** — a shipment whose planned route intersects a
  disruption during its active window.
- **Herding** — independent greedy rerouting concentrating displaced volume
  onto the same alternative corridors and thereby creating new overloads.
- **Secondary overload** — a corridor that is not itself disrupted but whose
  peak utilization exceeds 1.0 during the cascade.
- **Footprint / ledger** — the per-hour-step tonnes a route (or set of
  routes) places on each corridor and hub; the shared capacity accounting
  used by P2 and P3.
- **Generalized cost** — `w_time · time + w_cost · money`, the single
  objective used for planned and candidate routes.
- **Tier** — low/base/high instances of every uncertain cost parameter;
  results are always reported across all three.
- **Backtest-style evaluation** — replaying frozen scripted and seeded-random
  scenarios across policies on identical inputs. Not a claim about matching
  historical events.
