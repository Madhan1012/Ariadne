# Ariadne — Specification

> **Status: Complete — Phases 0–6 built, tested, and verified (23/23 pytest tests passing).** This page is retained as the design record; §16 lists the remaining future work.  
> This page is the single source of truth for what Ariadne is, what it will and will not do, and which free data and tools it uses. Every number marked *assumed* is a scenario input, not a measured fact.

## 1. The project in one paragraph

Ariadne is a **reactive, simulation-based mini digital twin of a multimodal transport network** (road, rail, air, sea, inland waterway). A delay or closure is injected at a node or edge. The twin simulates how that disruption **cascades** onto other shipments through shared capacity, then **reroutes** affected shipments, **verifies** each alternative automatically, and produces an **itemised cost breakdown** compared against doing nothing. It is not a forecasting model: the delay is given, not predicted. It runs on CPU on one machine. Machine learning is a small calibrated component, not the core.

**Pipeline:** delay reported → cascade simulation → rerouting → verification → cost breakdown.

## 2. Honest naming note

A true digital twin stays synchronised with a live physical system. Ariadne has no live feed; shipments are synthetic and the network comes from open datasets. The defensible name is **"simulation-based digital twin prototype"** (a virtual network model with perturbable state and decision support). In the report, state the lack of live synchronisation as a limitation, not a footnote.

## 3. What it does

| Step | Input | Output |
| --- | --- | --- |
| 1. Build network | Open multimodal datasets | Hub graph with mode, length, speed, capacity, transfer links |
| 2. Generate shipments | Hub weights, gravity model | 500–2,000 synthetic shipments with origin, destination, ready time, deadline, planned route |
| 3. Inject disruption | Node or edge, start, duration, severity | Disrupted state (full closure or capacity cut) |
| 4. Simulate cascade | Disrupted state plus shipment load | Per-shipment new ETA, overloaded edges, spillover size and depth |
| 5. Reroute and verify | Policies P0–P3, checks V1–V6 | Verified alternative routes or flagged infeasible shipments |
| 6. Cost | Routes, delays, parameter table | Itemised cost per shipment and total, low / base / high range |

## 4. What you can expect, and what you cannot claim

### Expected outputs

- An interactive scenario: pick a disruption, see affected shipments, spillover, chosen reroutes, and a cost table on a map.
- A bottleneck ranking: which nodes and edges, when disrupted, hurt the network most.
- A policy comparison: do nothing vs greedy vs capacity-aware vs OR-Tools MILP optimiser (P3), on a delay-versus-cost Pareto plot.
- A sensitivity analysis: how conclusions change when capacity and cost parameters change.

### Claims you can defend

- Under the stated assumptions, policy X reduces late shipments and/or total cost versus doing nothing.
- Greedy independent rerouting can *worsen* the cascade (herding onto the same alternative). This is a likely and publishable observation, and it is reported either way.
- Conclusions are robust, or not, across parameter ranges.

### Claims you cannot make

- That cost numbers equal real freight prices.
- That simulated cascades match a real historical event (no ground truth exists in the data).
- That the system predicts delays.
- That it is a live-synchronised digital twin.

## 5. Architecture

```text
Free data  ->  Network Builder  ->  Twin State  ->  Disruption Injector  ->  Cascade Engine  ->  Reroute + Verify  ->  Cost Engine  ->  Dashboard / Reports
                                      (graph +          (+ ML-1 severity)       (congestion,         (P0-P3, V1-V6)          (low/base/high)
                                      synthetic                                  queues, spillover)         ^
                                      shipments)                                        ^------ rerouted load ------+
```

| Module | Technology (all free) | Why this choice |
| --- | --- | --- |
| Network Builder | Python, GeoPandas, SciPy sparse Dijkstra (full-network contraction), NetworkX (abstracted hub graph) | SciPy handles the ~2.25M-edge contraction; NetworkX only on the ≤470-hub abstracted graph |
| Shipment Generator | NumPy, gravity model | No shipment data is public; demand must be synthetic and declared as such |
| Disruption Injector | Python plus ML-1 (SciPy log-normal/Weibull fit on BTS delays, frozen parametric fallback) | Realistic delay lengths instead of arbitrary numbers |
| Cascade Engine | Plain time-stepped Python loop (1 h step, BPR congestion + hub queues) | Simple, testable, deterministic with a seed |
| Reroute and Verify | NetworkX k-shortest paths; OR-Tools (Apache 2.0) MILP for P3 | Textbook algorithms, explainable, no training needed |
| Cost Engine | Python, config-driven | Every parameter visible and sweepable |
| Sensitivity | Parameter sweep in `ariadne/sensitivity.py` (capacity × BPR grid from the frozen config) | Shows how fragile conclusions are |
| Dashboard | FastAPI + offline proportional SVG map (`app/server.py`, `app/static/index.html`) | Runs fully offline on exported results; no API key needed |
| Tests | pytest | Acceptance tests per module (T1–T7, in `tests/`) |

## 6. Technical detail per module

### 6.1 Network Builder

- Load the detailed multimodal network (road, rail, air, maritime, inland waterway) and its intermodal connections.
- **Abstract to a hub graph.** The raw road network has on the order of a million kilometres, which is unusable for simulation. Select 50–200 hubs (major airports, ports, rail terminals, large cities). For each mode, precompute shortest paths between hub pairs on the detailed network and store them as **corridor edges** with length, free-flow speed, and mode.
- Add **transfer links** at hubs that genuinely support more than one mode, each with a transfer time and fee (assumed parameters).
- Output: a directed multigraph with node attributes (type, supported modes, throughput) and edge attributes (mode, length_km, speed_kmh, capacity, cost_rate).
- Validation: graph is connected for the chosen hubs, no orphan nodes, unit sanity checks.

### 6.2 Shipment Generator

- Origin–destination pairs sampled with a **gravity model**: demand between two hubs proportional to the product of their weights (from airport/port statistics) divided by distance.
- Each shipment gets ready time, volume, value, and a deadline (planned transit time plus slack).
- Planned route: fastest or cheapest on a generalised cost `w_time * time + w_cost * cost`.
- Declared limitation: synthetic demand, not observed demand.

### 6.3 Disruption Injector

- Types: node outage, edge outage, capacity reduction (multiplier between 0 and 1).
- Parameters: location, start time, duration, severity. Chosen randomly (seeded) or from scripted scenarios.
- Duration and severity are sampled from the **ML-1 delay-severity model** (see section 7).
- Not implemented (future work, §16): Open-Meteo weather lookups to anchor scenario narratives (for example a storm period at a port), clearly labelled as scenario realism, not causal modelling. The system runs fully offline without them.

### 6.4 Cascade Engine

- Time-stepped loop (step size 1 h or 6 h, configurable).
- Edge travel time under load uses the standard BPR congestion function: `t = t0 * (1 + 0.15 * (flow/capacity)^4)`, with parameters configurable.
- Transfer nodes behave as queues with a service rate; overflow waits.
- Shipments blocked by the disruption either wait or are passed to the rerouting module at decision times.
- Rerouted load is added to alternative edges; congestion recomputed; repeat until the time horizon ends.
- Cascade metrics: number of shipments whose ETA changed, number of overloaded secondary edges, cascade depth (hops and hours from the disruption), total delay-hours.

### 6.5 Reroute and Verify

| Policy | Behaviour | Purpose |
| --- | --- | --- |
| P0 | Do nothing (wait for the disruption to clear) | Baseline |
| P1 | Each shipment independently takes its shortest alternative | Shows herding effect |
| P2 | Capacity-aware sequential assignment, ordered by deadline slack | Main proposed policy |
| P3 (**implemented, Phase 6**) | MILP with OR-Tools over top-k candidate paths, subject to time-indexed capacity constraints | Quality ceiling; verified OPTIMAL with 0 capacity violations |

Every proposed alternative must pass automatic checks:

- **V1** avoids the disrupted element during its active window.
- **V2** is connected end to end.
- **V3** every mode change happens at a valid transfer node.
- **V4** no edge or node exceeds capacity at the time it is used.
- **V5** arrival is within the deadline, or the shortfall is reported.
- **V6** cost components sum to the reported total.

Shipments with no valid alternative are flagged infeasible, not silently dropped.

### 6.6 Cost Engine

Per shipment:

```text
total = linehaul + transfer_handling + delay_holding + expedite_premium + sla_penalty
linehaul          = sum over edges ( length_km * rate[mode] * volume )
transfer_handling = sum over transfers ( fee[hub, mode_pair] * volume )
delay_holding     = delay_days * holding_rate * shipment_value
expedite_premium  = premium[mode_upgrade] * volume   (only if a faster mode is chosen)
sla_penalty       = max(0, lateness_days) * penalty_rate * shipment_value
```

Reported as **net saving versus P0**, with a **low / base / high** range from the parameter sweep. A single point estimate would imply precision the data cannot support.

### 6.7 Dashboard and Reports

- Implemented in Phase 5, after reports and terminal output as planned: FastAPI dashboard (`app/server.py`) with an offline SVG map — scenario picker, map with disruption, affected shipments and reroutes, cost table, policy comparison.
- Exportable scenario reports (Markdown/CSV/JSON tables and figures) — implemented in Phase 4 (`data/processed/phase4/`) and reused as the final project document's evidence.

## 7. Role of machine learning

**Frank summary:** the core of Ariadne is graph algorithms and simulation. Machine learning is a small calibrated component. If ML were removed entirely, the twin would still work with a parametric delay distribution.

| ID | Component | Status | Detail |
| --- | --- | --- | --- |
| ML-1 | Delay-severity model | **Included** | Fit delay duration and severity distributions on real delay records (BTS on-time data, with cause categories). Implemented as a SciPy log-normal/Weibull fit selected by KS test, validated on held-out data (pinball loss), with a frozen parametric log-normal fallback when no BTS CSV is present locally. A LightGBM quantile model conditioned on cause and time features was considered but not implemented (future work, §16). Used by the Disruption Injector to sample realistic durations. **Limitation:** the real data is airline data; non-air modes use assumed scaling multipliers, which must be declared. |
| ML-2 | Cascade surrogate | **Implemented (Phase 6, formerly stretch)** | scikit-learn gradient-boosted regressor trained on simulator outputs to predict total cascade delay from disruption features, giving instant what-if answers. Built after the core passed all acceptance tests; verified on held-out data (**12,155× speedup**, MAE = 1.10 h, Spearman = 0.6136). Evaluated against the simulator itself. |

Not used: deep learning, graph neural networks, attention models, GPUs. The previous experiment (PallasNet) showed no exploitable spatial signal in the available graph and a mostly-zero target; that is the reason forecasting was dropped in favour of this reactive design.

## 8. Datasets (free only)

All licences and attribute schemas were **verified in Phase 0** before any code depended on them.

| Dataset | Used for | Notes |
| --- | --- | --- |
| **AfTS-Db v3** (Zenodo, DOI 10.5281/zenodo.17861120), licence **CC BY 4.0** | **Confirmed primary network (version pinned to v3 in Phase 0, checksums verified).** Ships a ready-made multimodal file (africa_multimodal.gpkg, 2.4 MB) plus airport, maritime, inland-waterway, rail and road layers (roads are 1.6 GB, optional) and a METADATA.xlsx | Includes estimated annual airport and port statistics (gravity-model weights). The two cost CSVs are capital/O&M/investment tables, **not freight tariffs** (confirmed in Phase 0). Edge capacity attributes are absent (confirmed); capacities are therefore calibrated assumptions |
| OpenStreetMap extracts (road, rail), OpenFlights routes, OurAirports, NGA World Port Index | Fallback or alternative region network | Open licences with attribution requirements (OSM is ODbL) |
| US Freight Transload Facilities dataset (ORNL / USACE-ERDC), optional | Mode-transfer nodes if a US variant is chosen | Published for research, not exhaustive |
| BTS Airline On-Time Performance (US DOT) | ML-1 delay severity calibration | Free public data; air-only, see limitation in section 7 |
| Published cost and speed ranges (for example ITF-OECD, World Bank logistics indicators) | Cost and speed parameter table | Values pulled and **cited** in Phase 0; none invented. Anything not found is marked *assumed* |
| Synthetic shipments | Demand | Generated by the project; declared synthetic |

Explicitly not used: DataCo Smart Supply Chain (no network, costs, or capacities) and any paid or restricted dataset.

## 9. APIs and tooling (free only)

**The core system needs no API.** It runs offline on downloaded data.

| Item | Use | Required? | Caveat |
| --- | --- | --- | --- |
| Open-Meteo API | Weather context for scenario realism | Not used (future work, §16) | Free for non-commercial use, no key; check current terms |
| Nominatim (OSM geocoding) | Place-name search in the dashboard | Not used (future work, §16) | Strict rate limit and usage policy; cache results |
| OSM or similar map tiles | Dashboard base map | Not used — bundled offline SVG map instead | Attribution required; respect tile usage policy |
| Python libraries: NetworkX, GeoPandas, NumPy, SciPy, OR-Tools, scikit-learn, FastAPI / uvicorn, pytest | All computation, ML, UI, tests | Yes | All open-source |

No paid APIs at runtime.

## 10. Parameter table (single config file)

Frozen before tuning begins. Values come from cited sources or are labelled *assumed*.

| Parameter group | Examples | Source rule |
| --- | --- | --- |
| Speeds | Free-flow speed per mode | Cited or assumed |
| Capacities | Edge and hub throughput | Dataset attribute if present, else assumed |
| Costs | Rate per tonne-km per mode, transfer fee, expedite premium | Cited range, low / base / high |
| Time | Transfer time, step size, horizon | Assumed |
| Congestion | BPR alpha and beta | Standard defaults, swept |
| Business | Holding rate, SLA penalty rate, deadline slack | Assumed, swept |
| Scale | Number of hubs, shipments, scenarios, seeds | Fixed per experiment |

## 11. Evaluation and acceptance criteria

> **What "backtest" means in this project.** There is no historical record of real cascades in the data, so the simulator cannot be backtested against real outcomes. "Backtest-style" here means: (1) replaying a fixed library of scripted and seeded-random disruption scenarios and comparing policies P0–P2 on identical scenarios; (2) validating ML-1 on a held-out year of real delay data; (3) stress and sensitivity runs across parameter ranges. Reports must say this explicitly.

### Unit and behaviour tests (pytest)

- **T1:** zero disruption leads to zero change in ETA and cost versus the plan.
- **T2:** a longer or larger disruption never *reduces* total delay under P0.
- **T3:** conservation: every shipment ends delivered, held, or flagged infeasible.
- **T4:** no capacity violation after P2 (and P3).
- **T5:** identical results for identical seeds.
- **T6:** cost components sum to totals.
- **T7:** mutation test: deliberately broken routes are caught by V1–V5.

### Study metrics

- Late shipments, total delay-hours, cascade size and depth.
- Total cost and net saving versus P0, with low / base / high range.
- Policy comparison P0 vs P1 vs P2 (vs P3), many random disruptions over multiple seeds.
- Sensitivity of rankings to capacity and cost parameters.

Success is defined as **reporting these results honestly**, not as proving P2 always wins.

## 12. Timeline (completed: Phases 0–6)

| Phase | Duration | Deliverable |
| --- | --- | --- |
| 0. Data discovery | 3–4 days | Schema dump, licence check, region decision, parameter table with citations |
| 1. Network and shipments | Week 1 | Hub graph, validated connectivity, synthetic shipments, planned routes |
| 2. Disruption and cascade | Week 2 | Injector (including ML-1, with a parametric-distribution fallback), cascade engine, tests T1–T5 passing |
| 3. Reroute, verify, cost | Week 3 | Policies P0–P2, checks V1–V6, cost engine, sensitivity sweeps |
| 4. Reports and terminal results | Week 4 | Backtest-style scenario reports (see section 11), structured terminal output (CLI tables, JSON and CSV exports), final figures, written report |
| 5. Dashboard | Completed (Phase 5) | FastAPI interactive offline-map dashboard built on the same exported results |
| 6. Stretch components | Completed (Phase 6) | P3 OR-Tools optimiser, ML-2 cascade surrogate, Multi-OD Cascade Lab — all implemented and verified |

Data cleaning in Phase 0 and Phase 1 is where schedules usually slip.

## 13. Team workflow

| Who | Role |
| --- | --- |
| Project lead | Own scope, freeze the parameter table and region choice, final decisions |
| Design & specification | Write specs, interfaces, acceptance tests; review results |
| Independent reviewer | Attack the spec and results before and after implementation |
| Implementation | Implement, test, debug one module at a time against its acceptance tests; no cross-module edits |

Rules carried over from the PallasNet experience: change one thing at a time, confirm by running code, and never tune parameters after seeing results.

## 14. Risks and limitations

- **Capacity data does not exist** in the chosen dataset (confirmed in Phase 0); capacities are calibrated assumptions (65% baseline utilisation) and conclusions are shown robust to them via the sensitivity sweep.
- **Delay calibration is air-only**; other modes rely on assumed multipliers.
- **No ground truth for cascades**; validation is by behaviour tests, baselines, and sensitivity, not by matching a real event.
- **Scope creep** (global network, real-time feeds, neural models). Out of scope by decision.
- **Licence and attribution** obligations for OSM-derived and other open data.
- **Greedy rerouting may beat the proposed policy in some scenarios**; this is reported as found.

## 15. Decisions (resolved 2026-12-01)

- [x] Region: **AfTS-Db (Africa)**. It is the only packaged, openly licensed (CC BY 4.0), already-integrated multimodal dataset found; the alternatives must be assembled from separate sources. Re-check attributes in Phase 0.
- [x] P3 (OR-Tools optimiser) and ML-2 (surrogate) **implemented in Phase 6** after core completion and verified (P3 OPTIMAL with 0 capacity violations; ML-2 12,155× speedup, held-out MAE = 1.10 h).
- [x] Delivery order followed: (1) reports with backtest-style scenario evaluation, (2) structured terminal results, (3) dashboard (implemented as FastAPI + offline SVG map, not Streamlit).
- [x] Report naming: **"simulation-based digital twin prototype"**.
- [x] Project name: **Ariadne** (the thread that finds the way out of the labyrinth, which is what rerouting does).

## 16. Future work (remaining)

Phases 0–6 are complete. Items originally listed as stretch or optional work — the P3 OR-Tools MILP optimiser, the ML-2 cascade surrogate, the Multi-OD Cascade Lab, the interactive dashboard, and the sensitivity sweep — have all been implemented and verified, and are no longer future work. What genuinely remains, in priority order:

1. **Real-data calibration.** Replace synthetic gravity-model shipments and assumed/calibrated capacities and freight rates with observed demand and tariff data if a suitable openly licensed source becomes available; re-run the sensitivity sweep afterwards. (AfTS-Db contains no shipment demand, edge capacities, or freight tariffs — confirmed in Phase 0.)
2. **Live synchronisation.** Connect live feeds (e.g. port/airline operations, AIS vessel tracking) to move from a simulation-based prototype to a true live digital twin. This was explicitly out of scope for this project.
3. **Historical validation.** Validate cascade predictions against documented real disruptions with known outcomes; no such ground truth exists in the current data, so validation is by behaviour tests (T1–T7), baselines, and sensitivity only.
4. **Full ML-1 calibration.** Fit ML-1 on the full multi-year BTS record and add non-air delay data for road/rail/maritime modes; a LightGBM quantile model conditioned on cause and time features is a possible extension. The current implementation uses a SciPy log-normal/Weibull fit with a frozen parametric fallback.
5. **External context APIs (optional).** Open-Meteo weather lookups for scenario narratives and Nominatim place-name search. The dashboard currently runs fully offline (bundled Natural Earth polygons, proportional SVG map) and needs no API key.
6. **Broader coverage.** Extend the study beyond the locked 7-country North–West Africa region to the full 371-hub continental network that Phase 1a already built; run the passenger-transfer-links variant as a sensitivity case.
7. **Method refinements (optional).** SALib global sensitivity analysis (variance decomposition) in place of the current capacity/BPR grid sweep, and an event-driven (SimPy) cascade engine if finer timesteps than 1 h are ever needed.
