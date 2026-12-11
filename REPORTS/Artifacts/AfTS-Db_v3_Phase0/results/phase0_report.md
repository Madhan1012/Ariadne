# Ariadne Phase 0 — AfTS-Db v3 Data Discovery

> **Phase 0 only.** This report records what is present in the downloaded AfTS-Db v3 files. It contains no simulator, routing, cleaning, modelling or parameter-tuning code. The raw data directory was treated as read-only.
>
> Dataset record used by the project: Zenodo record `17861120`, DOI `10.5281/zenodo.17861120`, licence stated in the project decision as CC BY 4.0. The licence is **not** recorded inside `METADATA.xlsx`; it is taken from the Zenodo record metadata supplied in the project specification/decision.

## Scope and reproduction

- Data directory: `/home/madhan/Projects/Ariadne/data/raw/afts-db`
- Scripts: `/home/madhan/Projects/Ariadne/REPORTS/Artifacts/AfTS-Db_v3_Phase0/scripts/`
- Outputs: `/home/madhan/Projects/Ariadne/REPORTS/Artifacts/AfTS-Db_v3_Phase0/results/`
- Reproduction from repo root: `conda run -n ard python REPORTS/Artifacts/AfTS-Db_v3_Phase0/scripts/run_all.py`
- Fixed sampling seed: `20261201`
- Road-data rule obeyed: schema plus at most the first 5,000 features of each road layer; the full road GeoPackage was **not** loaded.
- Random sampling was used only where a sample is explicitly reported; all other counts are full-layer counts or `pyogrio.read_info` metadata counts.

---

## Task 1 — Input inventory, checksums and environment

All 10 expected files are present. All MD5 values match the expected values supplied in the Phase 0 brief. No missing files and no extra files were found.

Environment: Linux `7.3.6-arch1-1`, conda env `ard`, Python `3.12.16`; `pandas 3.1.2`, `geopandas 1.2.0`, `pyogrio 0.13.0`, `shapely 2.2.0`, `openpyxl 3.1.5`, `networkx 3.7`, `numpy 2.5.5`.

Evidence: `environment.txt`, `file_inventory.csv`, `file_inventory.json`.

## Task 2 — Complete `METADATA.xlsx` dump

`METADATA.xlsx` contains 2 visible sheets: `edges` (`A1:D54`) and `nodes` (`A1:D50`), with 276 non-empty cells. No formulas, comments, hyperlinks, defined names, hidden rows or hidden columns were found in the dump. Workbook creator/lastModifiedBy is `Silvia Colombo`; created `2025-03-20 13:20:22`, modified `2025-12-01 13:11:51`.

Key metadata statements:

- Common edge fields: `id`, `from_id`, `to_id`, `from_iso3`, `to_iso3`, `component`, `length(/distance)_m (/km)`, `source`.
- Infrastructure-specific edge fields are documented for IWW, railways, roads, maritime, multimodal (`from_infra`, `to_infra`, `link_type`, `usage_type`) and airports (`Orig`, `Dest`, `name_1`, `name_2`, `TotalSeats`).
- Common node fields: `id`, `iso3`, `component`, `source`.
- Maritime node fields include `vessel_count_*`, `share_country_maritime_import/export`, `capacity_*_tons` and `time_*_h`. Metadata defines `capacity_*_tons` as total vessel-capacity volume in metric tons, not corridor throughput.
- Airport node `TotalSeats` is documented as number of seats per airport; airport edge `TotalSeats` is documented as number of seats per route.
- Road fields include `tag_maxspeed`, `tag_lanes`, `lanes`, `paved`, `bridge`, `material`, `asset_type` and `border_road`.

No licence field and no freight-tariff field were found in the workbook.

Evidence: `metadata_dump.md`, `metadata_cells.csv`.

## Task 3 — Layer inventory of all non-road GeoPackages

| File | Layer | Features | CRS | Geometry |
| --- | --- | ---: | --- | --- |
| `africa_airport_network.gpkg` | `edges` | 1,034 | EPSG:4326 | LineString |
| `africa_airport_network.gpkg` | `nodes` | 234 | EPSG:4326 | Point |
| `africa_airport_ourairport.gpkg` | `nodes` | 210 | EPSG:4326 | Point |
| `africa_iww_network.gpkg` | `nodes` | 1,445 | EPSG:4326 | Point |
| `africa_iww_network.gpkg` | `edges` | 1,463 | EPSG:4326 | LineString |
| `africa_maritime_network.gpkg` | `edges` | 754 | EPSG:4326 | LineString |
| `africa_maritime_network.gpkg` | `nodes` | 320 | **EPSG:3395** | Point |
| `africa_multimodal.gpkg` | `edges` | 8,658 | EPSG:4326 | LineString |
| `africa_railways_network.gpkg` | `nodes` | 51,348 | EPSG:4326 | Point |
| `africa_railways_network.gpkg` | `edges` | 51,452 | EPSG:4326 | LineString |

`africa_multimodal.gpkg` has **only** an `edges` layer; no `nodes` layer exists in that file. Maritime nodes use EPSG:3395 while maritime edges use EPSG:4326.

Evidence: `layer_inventory.json`, `column_inventory.csv`, `probe_layers.json`.

## Task 4 — `africa_multimodal.gpkg` deep dive

The file contains 8,658 LineString edges, all CRS EPSG:4326, with no null or invalid geometries. `id`, `from_id`, `to_id`, `from_infra`, `to_infra`, `from_iso3`, `to_iso3`, `link_type`, `usage_type`, `length_m` and `source` are all non-null.

- Unique edge IDs: 8,658; duplicate IDs: 0.
- Duplicate directed `from_id`/`to_id` pairs: 0; self-loops: 0.
- Unique endpoint IDs: 8,435; endpoint records: 17,316.
- Cross-border edges (`from_iso3 != to_iso3`): 10.
- All edges have `source = "['Modelled']"`.

`link_type` counts:

| `link_type` | Edges |
| --- | ---: |
| `rail-road` | 7,430 |
| `air-road` | 468 |
| `sea-road` | 350 |
| `IWW-road` | 264 |
| `sea-rail` | 110 |
| `IWW-rail` | 24 |
| `air-rail` | 12 |

`usage_type` counts: `passenger` 6,816; `freight/passenger` 1,228; `freight` 614.

All 8,658 edges connect different `from_infra` and `to_infra` values. 8,435 unique endpoint IDs appear in at least one cross-infra link. `link_type` is a **canonical unordered pair**, not a directional label: it matches directional `from_infra-to_infra` in 4,329/8,658 rows, but matches an inferred canonical mode order `air < IWW < sea < rail < road` in 8,658/8,658 rows. Direction must be read from `from_infra`/`to_infra`, not from `link_type`.

`length_m` summary: median 77.834 m, p25 47.714 m, p75 148.628 m, max 2,991.304 m, min 5.53e-09 m. The minimum is effectively zero.

Evidence: `multimodal_summary.json`, `multimodal_edges_no_geometry.csv`, `multimodal_link_type_counts.csv`, `multimodal_usage_type_counts.csv`, `multimodal_infra_pairs.csv`, `multimodal_transfer_nodes.csv`.

## Task 5 — Edge attributes, units, speeds, capacities and costs

| Edge layer | Rows inspected | Length field | Speed field(s) | Capacity-like fields | Cost-like fields |
| --- | ---: | --- | --- | --- | --- |
| Airport routes | 1,034 | none | none | `TotalSeats` | none |
| IWW | 1,463 | `length_m` | none | none | none |
| Maritime | 754 | `distance_km` | none | none | none |
| Multimodal | 8,658 | `length_m` | none | none | none |
| Rail | 51,452 | `length_m` | `speed_freight`, `speed_passenger` | none | none |
| Road edges | first 5,000 | `length_m` | `tag_maxspeed` | none | none |

Length-unit checks against endpoint straight-line distance give median reported-km / haversine-km ratios of 1.046 (IWW), 0.998 (maritime), 1.112 (multimodal), 1.119 (rail) and 1.023 (road sample), consistent with route lengths being close to but generally above straight-line distance. Airport route edges have no length/distance field.

Speed fields are sparse: rail `speed_freight` has 1,156 non-null values out of 51,452; road `tag_maxspeed` has 269 non-null values in the first 5,000 road edges. No edge-level capacity, throughput, fare, tariff, rate or price field was found in any inspected edge layer. Maritime `capacity_*_tons` fields are node-level vessel descriptors, not edge capacity.

Evidence: `edge_attribute_summary.json`, `edge_attribute_columns.csv`, `edge_length_unit_checks.json`.

## Task 6 — Cost CSVs

| File | Rows | Columns | Content indicated by headers |
| --- | ---: | ---: | --- |
| `africa_corridors_costs.csv` | 41 | 12 | `corridor_name`, `length_km`, min/max/median capital cost, O&M cost and investment in USD 2025 |
| `africa_rails_costs.csv` | 1,010 | 13 | `line`, `status`, `length_km`, min/max/median capital cost, O&M cost and investment in USD 2025 |

Both files have an unnamed leading index column. No column contains a freight tariff, per-tonne-km rate, shipment charge or price. These are infrastructure investment/cost tables, not observed freight costs.

Corridor median capital cost ranges from USD 239.7M to 10.62B (median across 41 corridors: USD 2.66B). Corridor median investment ranges from USD 372.9M to 16.95B. Rail cost CSV: 967/1,010 rows have `median_capital_cost_USD_2025 = 0`; `status` includes `open` (842), `disused` (83), `abandoned` (16), `unknown` (16), `rehabilitation` (15), `construction` (13), `proposed` (11), `razed` (8), `planned` (4), `suspended` (2).

Evidence: `cost_csv_summary.json`, `cost_csv_columns.csv`, `cost_csv_head.csv`.

## Task 7 — Node coverage by country and mode

Full node-layer counts: airport 234 (57 ISO3 codes), OurAirports 210 (58 ISO2 codes), IWW 1,445 (13 ISO3 codes), maritime 320 (41 ISO3 codes), rail 51,348 (41 ISO3 codes). Road nodes: 2,110,882 in the full layer; only the first 5,000 were sampled for coverage. Multimodal endpoints: 8,435 unique IDs derived from edge attributes.

No duplicate IDs or null geometries were found in the fully inspected node layers. Maritime node CRS remains EPSG:3395. IWW `name` is populated for only 173/1,445 nodes; most are `infra = "IWW route"`.

The per-country table has 272 rows, including a clearly labelled road-sample scope and derived multimodal endpoints.

Evidence: `nodes_per_country_mode.csv`, `node_coverage_summary.json`.

## Task 8 — Airline routes and OurAirports

Airport network nodes: 234, all `infra = airport`, no duplicate IDs, no null IATA codes, one node with null/non-numeric `TotalSeats`. Airport route edges: 1,034; no duplicate IDs, no duplicate directed pairs, no self-loops; all `from_id`, `to_id`, `Orig`, `Dest`, `name_1`, `name_2`, `from_iso3` and `to_iso3` match the corresponding node attributes; 1,028/1,034 routes are cross-border.

Route `TotalSeats`: median 15,967, p25 6,208, p75 41,250, max 367,369. Node `TotalSeats`: median 32,238, max 11,260,449, with one missing value. Airport route source is the World Bank Global Airports source string in every row.

OurAirports has 210 nodes, 210 unique `ident` values and 210 non-null IATA codes. IATA overlap with the airport network is 210/234 (89.7%); `ident` overlap is only 3/234. OurAirports is therefore an auxiliary attribute source, not a complete route-network authority.

Evidence: `airline_routes_summary.json`, `airline_top_routes.csv`, `airline_top_airports.csv`, `airline_ourairport_overlap.csv`.

## Task 9 — Roads schema and sample only

Full road schema was read with `pyogrio.read_info`; no full load was performed.

| Road layer | Full feature count | CRS | Geometry | Features actually loaded |
| --- | ---: | --- | --- | ---: |
| `nodes` | 2,110,882 | EPSG:4326 | Point | 5,000 |
| `edges` | 2,246,823 | EPSG:4326 | LineString | 5,000 |

Full-layer bounds are approximately lon `[-25.246, 57.805]`, lat `[-34.828, 37.301]`. Schema fields include `id`, `iso3`, `component`, `source` for nodes and, for edges, `id`, `from_id`, `to_id`, `from_iso3`, `to_iso3`, `component`, `border_road`, `corridor_name`, `length_m`, `osm_way_id`, `tag_highway`, `tag_surface`, `tag_bridge`, `tag_maxspeed`, `tag_lanes`, `bridge`, `paved`, `material`, `lanes`, `asset_type`, `source`.

All road-derived attribute distributions in this report are explicitly based on the first 5,000 features of each layer, not the full road network.

Evidence: `roads_sample_summary.json`, `roads_sample_rows.csv`, `layer_inventory.json`.

## Task 10 — Data-quality red flags

17 flags were recorded. Highest-severity items:

1. **High** — Maritime node CRS EPSG:3395 differs from maritime edge CRS EPSG:4326.
2. **High** — No edge-level capacity field in any inspected edge layer.
3. **High** — No edge-level cost/fare/tariff/rate/price field.
4. **High** — Cost CSVs contain capital/O&M/investment, not freight tariffs.
5. **High** — Maritime `capacity_*_tons` are node-level vessel descriptors, not corridor capacity.
6. **High** — No observed shipment demand, delay records, disruption events or historical cascade outcomes in the inspected schemas.
7. **Medium** — Speeds are sparse; multimodal transfer length minimum is effectively zero.
8. **Medium** — `link_type` is unordered/canonical; all multimodal links are modelled; freight-specific usage is a minority.
9. **Medium** — Most rail cost rows have zero estimated capital cost; do not read zero as free.
10. **Medium** — Full road network was not loaded; road evidence is sample-based.

Evidence: `quality_flags.json`, `quality_flags.csv`.

## Task 11 — Optional reference code

The optional GitHub reference repository (`https://github.com/nismod/Africa-transport-database`) was **not** cloned or inspected in Phase 0. No reference-code facts are claimed. Any statement about how the original pipeline implements cleaning, routing or graph construction is **UNKNOWN** from this Phase 0 pass.

---

## Summary Answers

| # | Question | Answer | Evidence / task |
| ---: | --- | --- | --- |
| 1 | Are all 10 expected AfTS-Db v3 files present? | YES | T1; `file_inventory.csv`, `environment.txt` |
| 2 | Do all file MD5 checksums match the expected values? | YES | T1; `file_inventory.csv` |
| 3 | Is the CC BY 4.0 licence confirmed from the dataset record? | YES | Zenodo record metadata supplied in project decision; not present in `METADATA.xlsx` (T1/T2) |
| 4 | Is the region confirmed as Africa / AfTS-Db? | YES | T3; all layer bounds and country/ISO code distributions are Africa-oriented |
| 5 | Is a ready-made multimodal GeoPackage present? | YES | T3/T4; `africa_multimodal.gpkg`, 8,658 edges |
| 6 | Does that multimodal file also contain a nodes layer? | NO | T3; only `edges` layer found |
| 7 | Are intermodal transfer links present? | YES | T4; 8,658 cross-infra edges, 8,435 unique endpoint IDs |
| 8 | Are edge-level capacity attributes available? | NO | T5; no capacity/throughput field in any inspected edge layer |
| 9 | Are node-level capacity or activity proxies available? | YES | T2/T5; maritime `capacity_*_tons`, `vessel_count_*`; airport `TotalSeats` |
| 10 | Are observed freight costs or tariffs available? | NO | T6; cost CSVs are capital/O&M/investment; no fare/tariff/rate/price fields |
| 11 | Are any edge speed attributes available? | YES | T5; rail `speed_freight`/`speed_passenger`, road `tag_maxspeed` (partial coverage) |
| 12 | Are edge lengths/distances available with stated units? | YES | T2/T5; `length_m`, `distance_km`; airport route edges have no length field |
| 13 | Are gravity-model weight proxies available? | YES | T2/T8; airport `TotalSeats`, maritime vessel counts/shares/capacities |
| 14 | Is observed shipment demand or historical cascade ground truth present? | NO | T10; no shipment, date, delay, disruption or cascade-outcome fields found |

**INFERRED:** The data can support a hub graph with assumed capacity, speed and cost parameters, but it cannot support real freight prices, real historical cascade validation, delay prediction or a live-synchronised digital-twin claim. These limits are carried into the Ariadne specification.

---

## Output files

Canonical outputs are in `REPORTS/Artifacts/AfTS-Db_v3_Phase0/results/`:

- `phase0_report.md`, `metadata_dump.md`
- `environment.txt`, `file_inventory.csv`, `file_inventory.json`
- `column_inventory.csv`, `layer_inventory.json`, `probe_layers.json`
- `metadata_cells.csv`
- `cost_csv_summary.json`, `cost_csv_columns.csv`, `cost_csv_head.csv`
- `nodes_per_country_mode.csv`, `node_coverage_summary.json`
- `multimodal_summary.json`, `multimodal_edges_no_geometry.csv`, `multimodal_link_type_counts.csv`, `multimodal_usage_type_counts.csv`, `multimodal_infra_pairs.csv`, `multimodal_transfer_nodes.csv`
- `edge_attribute_summary.json`, `edge_attribute_columns.csv`, `edge_length_unit_checks.json`
- `airline_routes_summary.json`, `airline_top_routes.csv`, `airline_top_airports.csv`, `airline_ourairport_overlap.csv`
- `roads_sample_summary.json`, `roads_sample_rows.csv`
- `quality_flags.json`, `quality_flags.csv`

The single-file summary is in `REPORTS/User/`.
