# Ariadne — User Progress & Results Report

**Updated:** `2026-12-05` · **Seed:** `20261201` · **Conda env:** `ard` · **Frozen Config:** `config/parameters.yaml`

Ariadne is a **reactive, simulation-based digital twin prototype** of an African multimodal freight transport network (road, rail, air, maritime, inland waterway) built on read-only **AfTS-Db v3** (CC BY 4.0) and **Natural Earth** Admin-0 boundaries.

---

## 1. Current Project Progress (Phases 0–4 Complete)

| Phase | Scope | Status | Verified Evidence / Output |
| :--- | :--- | :--- | :--- |
| **Phase 0** | Read-only AfTS-Db v3 audit, MD5 check, metadata dump, 17 quality flags | **Done** | `REPORTS/Artifacts/AfTS-Db_v3_Phase0/` |
| **Phase 0b** | Endpoint resolution (`8,435`), full graph (`2.17M` nodes), road Dijkstra benchmark (`0.34s`) | **Done** | `REPORTS/Artifacts/AfTS-Db_v3_Phase0b/` |
| **Phase 0c** | Freight filters (`V-A`–`V-D`), seaport turnaround coverage (`69.2%`), gauge breaks (`2` nodes) | **Done** | `REPORTS/Artifacts/AfTS-Db_v3_Phase0c/` |
| **Phase 1a** | Continental Network Builder (`371` hubs, `4,106` corridors, 100% connected, circuity median `1.4556`) | **Done** | `data/processed/network/` (`301.9s` on CPU) |
| **Phase 1b** | Study Region (`111` hubs, `1,217` corridors) + `1,000` synthetic shipments + capacity calibration (`65%`) | **Done** | `data/processed/study_region/` (`0.27s` on CPU) |
| **Phase 2** | Disruption Injector (`ML-1` + fallback) & Time-Stepped BPR + Queue Cascade Engine | **Done** | `ariadne/disruption.py`, `ariadne/cascade.py` (`T1–T3, T5` passing) |
| **Phase 3** | Rerouting (`P0`–`P2`), Automated Verification (`V1`–`V6`), Cost Engine (`low/base/high`), Sensitivity | **Done** | `data/processed/phase3/` (`T4, T6, T7` passing) |
| **Phase 4** | 34-scenario backtest-style study, bottleneck ranking, 4 PNG figures, Markdown/CSV/JSON exports | **Done** | `data/processed/phase4/` (`45.2s` on CPU) |
| **Phase 5** | Interactive Web Dashboard (Google Stitch UI + FastAPI + offline proportional SVG map) | **Done** | `app/server.py`, `app/static/index.html`, `tests/test_api.py` |
| **Phase 6** | Stretch goals: `P3` OR-Tools MILP, `ML-2` Cascade Surrogate, Multi-OD Cascade Lab | **Done** | `data/processed/phase6/` (`23/23` tests passing; `P3` OPTIMAL, `ML-2` `12,155×` speedup) |

**Automated Test Suite:** `conda run -n ard pytest -v tests/` → **23 / 23 PASSED** (`16.15s`), covering all acceptance tests **T1–T7**, FastAPI endpoints, `P3` MILP, `ML-2` surrogate, and the Multi-OD Cascade Lab.

---

## 2. Locked Study Region & Demand Summary

- **Study Region:** North–West Africa Multimodal Corridor (`DZA`, `EGY`, `LBY`, `MAR`, `NER`, `NGA`, `TUN`)
  - `111 / 111` hubs in 1 connected component (100%), all **5 modes** active, `16,016 km` open rail, `1,217` internal corridors.
- **Synthetic Demand (`seed=20261201`):** `1,000` shipments (`17.9%` multimodal, `31.4%` cross-border), `1,642` maritime, `1,127` road, `92` rail, `49` air, `9` IWW legs, total planned base cost `\$4,588,444.93`.

---

## 3. Confirmed Phase 3 & Phase 4 Findings

### A. Aggregate Policy Comparison (34 Scenarios: 4 Scripted + 30 ML-1 Random)

| Policy | Mean Late | Mean Delay (h) | Mean Sec. Overloads | Mean Infeasible | Mean Net Saving vs. P0 (Low / Base / High \$) | P2 Cap Violations |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **P0 (Wait)** | 7.74 | 258.41 | 4.21 | 0.00 | `0 / 0 / 0` | — |
| **P1 (Greedy)** | 5.50 | 6.62 (`-97.4%`) | 4.00 | 0.32 | `1,808 / 3,860 / 8,247` | — |
| **P2 (Capacity-Aware)** | 5.56 | **5.56** (`-97.8%`) | **3.91** | 0.44 | `449 / 1,127 / 2,537` | **0** |

### B. Key Research Insights (Zero Post-Hoc Tuning)
1. **Herding Confirmed Under Tight Capacity (`cap_low = 0.7×` on `SCRIPT_MARITIME_CORRIDOR_72H`):**
   - `P1` greedy rerouting increases secondary overloaded edges from **`16 → 22`** (`177.7 h` delay), whereas `P2` suppresses herding to **`18`** overloads and cuts delay **4.5× further to `39.0 h`**.
2. **Clear Regime Boundary (`cap_high = 1.3×`):**
   - When corridor capacities are loose, `P1` and `P2` converge identically (`64.7 h` delay, `0` secondary overloads).
3. **Honest Delay-vs.-Cost Trade-Off:**
   - `P2` consistently achieves the **lowest delay** (`5.56 h` vs. `6.62 h`) and **lowest congestion spillover** (`3.91` vs. `4.00`) with **zero capacity violations (`T4`)**. On pure mean cost, `P1` edges out `P2` slightly because `P2`'s strict capacity enforcement flags slightly more infeasible shipments under saturation (`0.44` vs. `0.32` mean), which carry horizon SLA penalties.

### C. Top 10 Network Bottlenecks (48 h Full Closure)

| Rank | Type | Element | Mode/Type | P0 Delay (h) | P2 Residual Delay (h) | Delay Reduction | P2 Infeasible |
| ---: | :--- | :--- | :--- | ---: | ---: | ---: | ---: |
| 1 | node | Sfax (TUN) | seaport | 895.0 | 30.3 | 96.6% | 6 |
| 2 | node | Tangier-Mediterranean (MAR) | seaport | 816.5 | 79.6 | 90.2% | 6 |
| 3 | node | Oran (DZA) | seaport | 656.7 | 0.0 | 100.0% | 8 |
| 4 | node | Port Nador (MAR) | seaport | 605.6 | 62.7 | 89.6% | 2 |
| 5 | node | Bizerte (TUN) | seaport | 585.5 | 27.9 | 95.2% | 5 |
| 6 | node | Alexandria (EGY) | seaport | 567.2 | 3.0 | 99.5% | 12 |
| 7 | node | Alger (DZA) | seaport | 550.2 | 130.1 | 76.4% | 3 |
| 8 | node | Annaba (DZA) | seaport | 521.5 | 40.7 | 92.2% | 7 |
| 9 | edge | Bizerte → Sfax | maritime | 476.1 | 29.1 | 93.9% | 0 |
| 10 | node | Derna (LBY) | seaport | 459.4 | 78.5 | 82.9% | 1 |

---

## 4. Declared Limitations
- Demand is synthetic (gravity model), capacities are calibrated assumptions (`65%` baseline utilization), freight rates are cited `low / base / high` ranges, and `ML-1` uses parametric air-calibrated delay durations with declared non-air multipliers.
- Results defend **relative policy rankings, herding dynamics, and robustness across sensitivity sweeps** — not absolute real-world freight prices or historical event replay.

---

## 5. Clean Report Layout
- `REPORTS/User/user_report.html` & `REPORTS/User/user_report.md` — Human-readable progress, ML verification, and Professor/Viva guide.
