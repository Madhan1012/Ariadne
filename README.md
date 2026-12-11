# Ariadne

![Python](https://img.shields.io/badge/Python-3.12-blue)
![Tests](https://img.shields.io/badge/tests-23%20passing-brightgreen)
![Status](https://img.shields.io/badge/status-Phases%200%E2%80%936%20complete-brightgreen)
![Runtime](https://img.shields.io/badge/runtime-fully%20offline-lightgrey)
![Data](https://img.shields.io/badge/data-AfTS--Db%20v3%2C%20CC%20BY%204.0-orange)

**Ariadne is a reactive, simulation-based digital twin prototype for multimodal
freight transport disruption.** When a port closes, a corridor is cut, or a hub
loses capacity, Ariadne simulates how the disruption cascades through shared
capacity to other shipments, reroutes the affected freight under several
policies, verifies every alternative route automatically, and prices the
consequences — all on an openly licensed African transport network, deterministically,
on a single CPU, with no live data feed and no paid API.

> **Pipeline:** disruption reported → cascade simulation → rerouting →
> route verification → itemized cost breakdown

For the full technical treatment — every algorithm, equation, parameter, and
file format — see **[WORKING.md](WORKING.md)**.

---

## Table of Contents

- [Overview](#overview)
- [Key features](#key-features)
- [Headline results](#headline-results)
- [Quick start](#quick-start)
  - [Prerequisites](#prerequisites)
  - [1. Install](#1-install)
  - [2. Verify your installation](#2-verify-your-installation)
  - [3. Launch the dashboard](#3-launch-the-dashboard)
  - [4. Rebuild the datasets (optional)](#4-rebuild-the-datasets-optional)
- [Usage](#usage)
  - [Interactive dashboard](#interactive-dashboard)
  - [Python API](#python-api)
  - [Command-line pipeline](#command-line-pipeline)
- [How Ariadne works](#how-ariadne-works)
- [Project structure](#project-structure)
- [Configuration](#configuration)
- [Datasets and licenses](#datasets-and-licenses)
- [Evaluation and testing](#evaluation-and-testing)
- [Scope and limitations](#scope-and-limitations)
- [Roadmap](#roadmap)
- [Development](#development)
- [Documentation map](#documentation-map)
- [Attribution](#attribution)
- [License](#license)

---

## Overview

Multimodal freight networks fail in cascades. A closed seaport does not only
delay the shipments planned through it — the traffic displaced onto alternative
corridors congests them in turn, transfers queue at hubs, and deadlines slip
far from the original disruption. Ariadne makes that process measurable.

Given a disruption — a node outage, a corridor closure, or a partial capacity
cut, with a start time, duration, and severity — Ariadne:

1. **Simulates the cascade.** A time-stepped engine applies the Bureau of
   Public Roads (BPR) congestion function to every corridor and models hub
   transfer queues, so spillover delay emerges from shared capacity rather
   than being assumed.
2. **Reroutes affected shipments** under four policies, from "do nothing" to
   a global mixed-integer optimiser, and exposes the *herding* failure mode in
   which independent greedy rerouting makes congestion worse.
3. **Verifies every proposed route** against six automatic checks (disruption
   avoidance, connectivity, legal mode transfers, capacity, deadlines, cost
   arithmetic). Shipments with no valid alternative are flagged, never
   silently dropped.
4. **Prices the outcome** with an itemized cost engine reported as a
   low/base/high range, never a single point estimate.

### What Ariadne is — and is not

| Ariadne is | Ariadne is not |
| --- | --- |
| A simulation-based digital twin **prototype** with perturbable state and decision support | A live-synchronized digital twin (there is no live feed) |
| A reactive decision-support tool: the disruption is *given*, then consequences are simulated | A forecasting or delay-prediction model |
| A **relative** policy-comparison instrument (which rerouting policy copes best, and when) | A source of real freight prices or real historical replay — demand, capacities, and tariffs are synthetic or assumed, and are declared as such |
| Deterministic: identical inputs and seed always produce identical outputs | A machine-learning product — ML is a small calibrated component (ML-1, ML-2), not the core |

The core of Ariadne is graph algorithms and simulation. Removing the machine
learning entirely would still leave a working system.

---

## Key features

- **Real open network, abstracted to a hub graph.** Built on AfTS-Db v3
  (CC BY 4.0): 371 continental hubs and 4,106 corridors across road, rail,
  air, maritime, and inland waterway, contracted from the full ~2.25M-edge
  road network with sparse Dijkstra. The locked study region — the
  North–West Africa Corridor (DZA, EGY, LBY, MAR, NER, NGA, TUN) — contains
  111 hubs and 1,217 corridors, 100% connected.
- **Synthetic demand with honest provenance.** 1,000 gravity-model shipments
  (seed `20261201`, reproducible), with capacities calibrated to 65% baseline
  utilization because the source dataset contains no edge capacities.
- **Cascade engine.** Hourly time steps over a 21-day horizon; BPR congestion
  `t = t₀ · (1 + α·(flow/capacity)^β)`; hub transfer queues; per-shipment
  delivered / held / infeasible conservation.
- **Four rerouting policies.** P0 do-nothing baseline, P1 greedy (exposes
  herding), P2 capacity-aware sequential assignment (the main proposed
  policy), and P3 a global OR-Tools MILP optimiser that bounds how close P2
  gets to optimal.
- **Automatic verification (V1–V6)** of every reroute, including a mutation
  test proving broken routes are caught.
- **Itemized costs in USD**, low/base/high: linehaul, transfer handling,
  delay holding, expedite premium, and SLA penalty — always netted against P0.
- **Bottleneck ranking** of every hub and corridor under a 48-hour closure,
  plus a controlled multi-origin/multi-destination cascade laboratory that
  separates primary impact from secondary spillover.
- **Calibrated ML components.** ML-1 fits log-normal/Weibull delay-severity
  distributions on real BTS airline delays (KS-validated, with a frozen
  parametric fallback); ML-2 is a gradient-boosted cascade surrogate that
  answers what-if questions ~12,000× faster than the simulator.
- **Interactive offline dashboard.** FastAPI backend with a bundled
  proportional SVG map — no API keys, no tile servers, no network required.
- **Fully tested.** 23 pytest tests covering behaviour guarantees T1–T7,
  the API, the MILP optimiser, and the surrogate.

---

## Headline results

Results from the frozen configuration (seed `20261201`), 34 scenarios
(4 scripted + 30 seeded-random), identical inputs for every policy:

| Policy | Mean late shipments | Mean delay (h) | Δ vs. P0 | Mean secondary overloads | Mean infeasible | Net saving vs. P0, base (USD) | Capacity violations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| P0 — Do nothing | 7.74 | 258.41 | — | 4.21 | 0.00 | 0 | — |
| P1 — Greedy | 5.50 | 6.62 | −97.4% | 4.00 | 0.32 | 3,860 | — |
| P2 — Capacity-aware | 5.56 | **5.56** | **−97.8%** | **3.91** | 0.44 | 1,127 | **0** |

Three findings worth stating plainly:

1. **Herding is real, and capacity-aware routing suppresses it.** Under tight
   capacity (`0.7×`) on the 72-hour maritime-corridor closure, P1's independent
   rerouting *increases* secondary overloaded edges from 16 to 22 (177.7 h of
   delay), while P2 holds them to 18 and cuts delay a further 4.5× to 39.0 h.
   When capacity is loose (`1.3×`), P1 and P2 converge identically — the regime
   boundary is itself a result.
2. **Delay and cost pull in opposite directions.** P2 achieves the lowest
   delay and zero capacity violations, but on pure mean cost P1 is marginally
   cheaper, because P2's strict capacity enforcement flags slightly more
   shipments infeasible under saturation (0.44 vs. 0.32 mean), which carry
   horizon SLA penalties. Both numbers are reported; neither is hidden.
3. **The network's weak points are its seaports.** Under a 48-hour full
   closure (P0 delay → P2 residual): Sfax 895.0 h → 30.3 h,
   Tangier-Mediterranean 816.5 h → 79.6 h, Oran 656.7 h → 0.0 h.

Phase 6 stretch results: the P3 MILP optimiser reaches `OPTIMAL` on every
scenario with zero capacity violations (P2 sits within ~0–0.5% of optimal),
and the ML-2 surrogate predicts cascade delay at 0.0116 ms per query versus
140.5 ms for the simulator (**12,155× speedup**; held-out MAE 1.10 h,
Spearman 0.61) — evaluated, honestly, against the simulator itself.

---

## Quick start

### Prerequisites

- **Python 3.12** (see `requirements.txt` for pinned version ranges)
- A checkout of this repository, including the processed datasets under
  `data/processed/` (already generated; rebuilding is optional)
- CPU and RAM sufficient for the optional full-network rebuild in step 4
  (the dashboard, tests, and scenario studies run comfortably on a laptop)
- **No GPU, no API keys, and no network access are required.** Optional GPU
  acceleration for the one-time corridor contraction is described in
  `requirements-gpu-cu12.txt`.

### 1. Install

```bash
# From the repository root, create/activate your environment, then:
conda run -n ard python -m pip install -r requirements.txt
# Without conda, the equivalent is:
# python -m pip install -r requirements.txt
```

All dependencies are open source: NumPy, pandas, SciPy, GeoPandas, Shapely,
NetworkX, OR-Tools, scikit-learn, FastAPI/uvicorn, matplotlib, and pytest.

### 2. Verify your installation

```bash
conda run -n ard pytest -v tests/
# Expected: 23 passed
```

The suite covers acceptance tests T1–T7, network and shipment validity,
the dashboard API, the P3 optimiser, the ML-2 surrogate, and the cascade lab.

### 3. Launch the dashboard

```bash
conda run -n ard uvicorn app.server:app --reload --port 8000
```

Then open <http://127.0.0.1:8000>. Pick a hub or corridor, set the closure
duration and remaining capacity, choose a policy, and run the simulation.

### 4. Rebuild the datasets (optional)

The processed datasets ship with the repository. To regenerate them from the
raw AfTS-Db v3 files under `data/raw/` (read-only):

```bash
conda run -n ard python scripts/build_network.py       # continental hub graph (several minutes)
conda run -n ard python scripts/generate_shipments.py  # study region + 1,000 shipments (<1 s)
conda run -n ard python scripts/run_phase4_study.py    # 34-scenario study + figures (~1 min)
conda run -n ard python scripts/run_phase6_stretch.py  # P3 benchmark, ML-2, cascade lab
```

---

## Usage

### Interactive dashboard

The dashboard (`app/server.py`, `app/static/index.html`) is a single-page
application backed by a FastAPI store loaded once from
`data/processed/study_region/` and `data/processed/phase4/`. It provides:

- An offline map of the 111-hub study region with country polygons, hubs,
  and corridors rendered as proportional SVG — no tile server needed.
- A disruption picker (hub or corridor, start time, duration, remaining
  capacity 0–100%) and policy selector (P0/P1/P2).
- Per-policy KPIs (late shipments, delay hours, secondary overloads,
  infeasible shipments, base cost), an itemized low/base/high cost table,
  and a plan-versus-actual comparison.
- Per-shipment detail: planned versus rerouted path, mode chain, delay,
  cost, status, and the V1–V6 verification results for the chosen route.
- Read-only Phase 4 study views: backtest scenarios, bottleneck ranking,
  and the sensitivity sweep.

REST endpoints: `GET /`, `GET /api/network`, `GET /api/shipments`,
`GET /api/shipment/{id}/track`, `POST /api/simulate`,
`GET /api/phase4/backtest`, `GET /api/phase4/bottlenecks`,
`GET /api/phase4/sensitivity`, `GET /api/config`.

### Python API

```python
import pandas as pd

from ariadne import load_config, compare_policies_on_scenario
from ariadne.disruption import Disruption, build_scripted_scenarios

config = load_config("config/parameters.yaml")

study = "data/processed/study_region"
hubs = pd.read_csv(f"{study}/hubs.csv")
corridors = pd.read_csv(f"{study}/corridors.csv")
shipments = pd.read_csv(f"{study}/shipments.csv")

# A hand-built disruption: close one corridor for 72 hours from hour 48.
disruption = Disruption(
    disruption_id="EXAMPLE_1",
    target_type="edge",
    target_id="port_115|port_733|maritime",  # "from_hub|to_hub|mode"
    start_time_h=48.0,
    duration_h=72.0,
    capacity_multiplier=0.0,                  # 0.0 = full closure
    mode="maritime",
    cause="example_corridor_closure",
)

results = compare_policies_on_scenario(
    hubs_df=hubs,
    corridors_df=corridors,
    shipments_df=shipments,
    disruptions=[disruption],
    config=config,
    policies=("P0", "P1", "P2"),
)

for name, result in results.items():
    metrics = result.cascade_result.metrics
    saving = result.cost_summary["net_saving_vs_p0"]["base"]
    print(
        f"{name}: delay={metrics['total_delay_hours']:.1f} h, "
        f"late={metrics['late_shipments']}, "
        f"overloads={metrics['overloaded_secondary_edges']}, "
        f"net saving vs P0=${saving:,.0f}"
    )

# Or reuse the built-in scripted scenarios (busiest seaport/corridor closures):
scenarios = build_scripted_scenarios(hubs, corridors, shipments)
print([s.disruption_id for s in scenarios])
```

Each `PolicyRunResult` carries the cascade outcomes, route overrides,
infeasible shipment IDs, per-route `VerificationResult`s (V1–V6), and the
itemized cost summary by tier. See [WORKING.md](WORKING.md) for the full
semantics of every stage.

### Command-line pipeline

| Script | Purpose | Output |
| --- | --- | --- |
| `scripts/build_network.py` | Contract AfTS-Db v3 into the continental hub graph and rank candidate study regions | `data/processed/network/` |
| `scripts/generate_shipments.py` | Extract the locked study region, generate shipments, calibrate capacities | `data/processed/study_region/` |
| `scripts/run_cascade_smoke.py` | Quick end-to-end cascade smoke run | console |
| `scripts/run_phase3_eval.py` | Phase 3 policy/cost/sensitivity evaluation | `data/processed/phase3/` |
| `scripts/run_phase4_study.py` | 34-scenario backtest-style study, bottleneck ranking, figures | `data/processed/phase4/` |
| `scripts/run_phase6_stretch.py` | P3 MILP benchmark, ML-2 surrogate training/evaluation, cascade lab | `data/processed/phase6/` |

---

## How Ariadne works

```mermaid
flowchart LR
    A[AfTS-Db v3<br/>raw multimodal layers] --> B[Network Builder<br/>sparse Dijkstra contraction]
    B --> C[Twin state<br/>371-hub graph → 111-hub study region]
    C --> D[Shipment Generator<br/>gravity model, 1,000 shipments]
    D --> E[Disruption Injector<br/>ML-1 delay severity]
    E --> F[Cascade Engine<br/>BPR congestion + hub queues]
    F --> G[Reroute and Verify<br/>P0–P3 policies, checks V1–V6]
    G --> H[Cost Engine<br/>low / base / high, net vs P0]
    H --> I[Dashboard and study reports]
    J[ML-2 surrogate<br/>fast what-if prediction] -.trained on.-> F
```

In one paragraph per stage:

1. **Network Builder** (`ariadne/network_builder.py`, `regions.py`) selects
   seaports, inland ports, and airports with at least one route as hubs;
   contracts each mode's detailed network between hub pairs into corridor
   edges with free-flow time, length, and cost rate; and adds transfer links
   with times and fees (seaport turnaround fields from the dataset where
   present, a documented median fill otherwise).
2. **Study region** is chosen by enumerating contiguous 4–7 country groups
   over Natural Earth land adjacency and ranking them by connectivity and
   modal richness. The frozen winner is the 7-country North–West Africa
   corridor.
3. **Shipment Generator** (`shipment_generator.py`) samples origin–destination
   pairs from a gravity model (`wᵢ·wⱼ / d`), plans each route on a
   mode-expanded graph under a generalized time-plus-cost objective, and
   calibrates corridor/hub capacities to a 65% baseline utilization target.
4. **Disruption Injector** (`disruption.py`) applies node/edge closures and
   partial capacity cuts over active windows. Durations can be sampled from
   ML-1, a log-normal/Weibull severity model fitted to real BTS airline
   delays with assumed non-air multipliers.
5. **Cascade Engine** (`cascade.py`) advances every shipment in 1-hour steps
   through its planned (or overridden) route. Edge times inflate with the BPR
   function as flow approaches capacity; hub transfers queue at a service
   rate; blocked shipments wait or are held infeasible.
6. **Reroute and Verify** (`rerouter.py`, `verifier.py`, `optimizer_p3.py`)
   identifies affected shipments and assigns alternatives: P0 waits, P1 takes
   the first structurally valid path independently, P2 commits routes one by
   one in deadline-slack order against a live capacity ledger, and P3 solves
   all affected shipments simultaneously as a MILP. Every assignment must
   pass V1–V6.
7. **Cost Engine** (`cost_engine.py`) itemizes linehaul, transfer handling,
   delay holding, expedite premium, and SLA penalty per shipment, in
   low/base/high tiers, netted against the P0 outcome on identical inputs.
8. **Evaluation** (`evaluation.py`, `sensitivity.py`) replays 34 frozen
   scenarios across policies, sweeps capacity and BPR parameters, and ranks
   every element by closure impact. ML-2 (`surrogate_ml2.py`) learns the
   mapping from disruption features to cascade delay so interactive what-if
   questions do not need a full simulation.

The deep dive — equations, parameter provenance, ledger mechanics, MILP
formulation, feature lists, output schemas, and the reasoning behind every
design decision — is in **[WORKING.md](WORKING.md)**.

---

## Project structure

```text
Ariadne/
├── ariadne/                  # Core library (all simulation and analysis code)
│   ├── config.py             # Frozen-parameter loader (config/parameters.yaml)
│   ├── network_builder.py    # Phase 1a: hub graph construction and validation
│   ├── regions.py            # Natural Earth adjacency and study-region ranking
│   ├── shipment_generator.py # Phase 1b: gravity demand, routing, capacity calibration
│   ├── disruption.py         # Phase 2a: disruption injector and ML-1 severity model
│   ├── cascade.py            # Phase 2b: BPR cascade engine
│   ├── rerouter.py           # Phase 3a: policies P0–P2
│   ├── verifier.py           # Phase 3a: route and cost checks V1–V6
│   ├── cost_engine.py        # Phase 3b: itemized low/base/high costs
│   ├── sensitivity.py        # Phase 3d: capacity/BPR sensitivity sweeps
│   ├── evaluation.py         # Phase 4: scenario suite, bottlenecks, figures, exports
│   ├── optimizer_p3.py       # Phase 6a: OR-Tools MILP policy P3
│   ├── surrogate_ml2.py      # Phase 6b: gradient-boosted cascade surrogate
│   └── cascade_lab.py        # Phase 6c: multi-OD cascade stress laboratory
├── app/
│   ├── server.py             # Phase 5: FastAPI backend and REST API
│   └── static/index.html     # Dashboard frontend (offline SVG map)
├── config/
│   └── parameters.yaml       # Frozen, provenance-tagged parameter table
├── data/
│   ├── raw/                  # Read-only source data (AfTS-Db v3, Natural Earth)
│   └── processed/            # Generated artifacts: network/, study_region/,
│                             # phase3/, phase4/, phase6/
├── docs/
│   └── SPEC.md               # Design specification (design record)
├── REPORTS/
│   ├── User/                 # Human-readable progress and results reports
│   └── Artifacts/            # Phase 0–0c data-discovery audit artifacts
├── scripts/                  # Command-line pipeline entry points
├── tests/                    # pytest suite (T1–T7, API, P3, ML-2, cascade lab)
├── requirements.txt          # CPU-safe pinned dependencies
├── requirements-gpu-cu12.txt # Optional CUDA 12 extras for the one-time contraction
└── WORKING.md                # Deep technical explanation of how Ariadne works
```

---

## Configuration

A single frozen file, `config/parameters.yaml` (frozen 2026-12-04), holds
every parameter. Each group declares its provenance — `dataset`, `cited`, or
`assumed` — and uncertain values are carried as `low / base / high` ranges for
sensitivity analysis rather than point estimates:

| Group | Contents |
| --- | --- |
| `network_rules` | Modal filters (open rail, all road classes, freight transfers), hub definition, region-selection criteria and the locked study region |
| `speeds_kmh` | Free-flow speeds by mode and road class (cited corridor-study benchmarks) |
| `linehaul_cost_usd_per_tkm` | Freight rates per tonne-km by mode and tier (cited World Bank / ITF-OECD / UNCTAD ranges) |
| `transfers` | Seaport turnaround times (dataset fields + documented median fill), mode-transfer times and handling fees, expedite premiums |
| `capacity` | Calibration to 65% baseline utilization (50–75% band), minimum capacities, sensitivity multipliers 0.7×/1.0×/1.3× |
| `congestion_bpr` | BPR α/β: base 0.15/4.0, swept over low/high ranges |
| `business` | Deadline slack (25% base), holding rate (0.10%/day), SLA penalty (1.0%/late day), generalized-cost weights (`w_time` = 1.50 USD/h/t, `w_cost` = 1.00) |
| `simulation` | 1-hour step, 21-day horizon, 1,000 shipments, seed `20261201`, gravity exponent 1.0, k = 5 candidate paths, 30 random scenarios, non-air delay multipliers |

The standing rule is: **freeze first, never tune after seeing results.**
Sensitivity sweeps vary the declared ranges; they never overwrite the frozen
base case.

---

## Datasets and licenses

All data is free and openly licensed. The core system needs no API and runs
fully offline on downloaded data.

| Dataset | Used for | License / notes |
| --- | --- | --- |
| **AfTS-Db v3** (Zenodo, DOI [10.5281/zenodo.17861120](https://doi.org/10.5281/zenodo.17861120)) | Primary multimodal network: maritime, rail, road, air, inland-waterway layers and intermodal transfers; airport/port statistics as gravity weights | **CC BY 4.0**; version pinned in Phase 0, checksums verified. Contains no edge capacities, no freight tariffs, and no observed demand (confirmed in Phase 0) |
| Natural Earth Admin-0 boundaries | Authoritative land-border adjacency for study-region selection | Public domain |
| US DOT BTS Airline On-Time Performance | ML-1 delay-severity calibration (with held-out validation) | Free public data; air-only — non-air modes use declared assumed multipliers |
| Published cost/speed benchmarks (World Bank, ITF-OECD, UNCTAD) | Parameter table ranges in `config/parameters.yaml` | Cited per parameter group; anything not found is marked *assumed* |
| Synthetic shipments | Demand (generated by this project, seed-fixed) | Declared synthetic; not observed demand |

Explicitly not used: DataCo Smart Supply Chain (no network, capacities, or
costs) and any paid or restricted dataset.

---

## Evaluation and testing

There is no historical record of real cascades in the data, so Ariadne cannot
be validated against real outcomes. Evaluation therefore means three things,
stated plainly in every report: (1) replaying a frozen library of scripted
and seeded-random scenarios across policies on identical inputs; (2) validating
ML-1 on held-out real delay data; and (3) stress and sensitivity runs across
the declared parameter ranges.

**Behavioral acceptance tests (pytest, T1–T7):**

| Test | Guarantee |
| --- | --- |
| T1 | Zero disruption ⇒ zero change in ETA and cost versus plan |
| T2 | A longer or larger disruption never *reduces* total delay under P0 |
| T3 | Conservation: every shipment ends delivered, held, or flagged infeasible |
| T4 | No capacity violation after P2 (and after P3) |
| T5 | Identical results for identical seeds (full determinism) |
| T6 | Cost components sum exactly to reported totals |
| T7 | Mutation test: deliberately broken routes are caught by V1–V6 |

Study metrics: late shipments, total delay-hours, cascade size and depth,
secondary overloaded edges, total cost and net saving versus P0 (low/base/
high), and sensitivity of policy rankings to capacity and congestion
parameters. Success is defined as **reporting these results honestly** — not
as proving any policy always wins. (On pure mean cost, greedy P1 does beat
capacity-aware P2 slightly; see [Headline results](#headline-results).)

Run the suite with:

```bash
conda run -n ard pytest -v tests/
```

---

## Scope and limitations

- **Simulation-based prototype, not a live twin.** There is no live feed;
  shipments are synthetic and the network comes from open datasets. This is
  stated as a limitation, not a footnote.
- **Assumed capacities and costs.** AfTS-Db has no edge capacities or freight
  tariffs. Capacities are calibrated to a utilization target and costs are
  cited ranges; conclusions defend *relative* policy rankings, herding
  dynamics, and robustness across sweeps — not absolute real-world prices.
- **No cascade ground truth.** Validation is by behavior tests, baselines,
  and sensitivity, never by matching a real historical event.
- **Air-only delay calibration.** ML-1 is fitted on BTS airline data; other
  modes use declared scaling multipliers.
- **ML-2 is evaluated against the simulator**, because that is the only
  ground truth the project has. It predicts the simulator, not reality.
- **Out of scope by decision:** global real-time feeds, neural forecasting
  models, and live optimization. A previous forecasting attempt (PallasNet)
  found no exploitable spatial signal and a mostly-zero target in the
  available graph data, which is why this design is reactive rather than
  predictive.

---

## Roadmap

Phases 0–6 are complete, including the stretch components (P3 optimiser,
ML-2 surrogate, cascade lab, dashboard). Remaining future work, in priority
order, is documented in [WORKING.md](WORKING.md#16-remaining-future-work):
real-data calibration when suitable open data exists, live-feed
synchronization, historical validation, full multi-mode ML-1 calibration,
optional external context APIs, continental-scale coverage, and optional
method refinements (SALib global sensitivity, event-driven engine).

---

## Development

The workflow is deliberately simple and sequential:

1. Read [WORKING.md](WORKING.md) and `docs/SPEC.md` before changing behavior.
2. Treat `config/parameters.yaml` as frozen. To explore a parameter change,
   add it to a sensitivity sweep; do not retune the base case after seeing
   results.
3. Change one thing at a time, and confirm by running code:
   `conda run -n ard pytest -v tests/`.
4. Keep modules single-purpose (one module per pipeline stage, per the
   project structure above) and preserve the determinism guarantee (T5):
   every random draw must come from the seeded generator.
5. Regenerate artifacts with the scripts in `scripts/` rather than editing
   files under `data/processed/` by hand; `data/raw/` is read-only.

---

## Documentation map

| Document | Contents |
| --- | --- |
| `README.md` (this file) | Overview, quick start, headline results, usage |
| [`WORKING.md`](WORKING.md) | Deep technical explanation: data model, algorithms, equations, parameters, outputs, and troubleshooting |
| `docs/SPEC.md` | Original design specification and decision record (retained as the design record; §16 lists remaining future work) |
| `REPORTS/User/user_report.md` / `.html` | Human-readable progress report, results tables, and presentation guide |
| `REPORTS/Artifacts/AfTS-Db_v3_Phase0{b,c}/` | Phase 0–0c data-discovery audits: inventories, quality flags, connectivity and freight-filter analyses |
| `data/processed/phase4/phase4_study_report.md` | 34-scenario study report with figures |
| `data/processed/phase6/phase6_summary.json` | P3/ML-2/cascade-lab verified metrics |

---

## Attribution

Please cite the datasets, not just the code:

- AfTS-Db v3 — Africa Transport Database, Zenodo DOI
  [10.5281/zenodo.17861120](https://doi.org/10.5281/zenodo.17861120), CC BY 4.0.
- Natural Earth — naturalearthdata.com (public domain).
- US DOT BTS Airline On-Time Performance data.

If you reuse Ariadne's results, please also state the frozen seed
(`20261201`) and configuration (`config/parameters.yaml`, frozen
2026-12-04) so the experiment is reproducible.

---

## License

No project license file is currently included in this repository. The
underlying AfTS-Db v3 dataset is licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), and Natural Earth
data is public domain; please respect those terms for any redistribution of
derived data.
