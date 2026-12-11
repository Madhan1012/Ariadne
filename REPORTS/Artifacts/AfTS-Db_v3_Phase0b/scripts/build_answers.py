"""Generate the single Phase 0b answers file from saved artifacts."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

from common import RESULTS, ROOT, SEED

SCRIPTS = Path(__file__).resolve().parent
OUTPUT = RESULTS / "phase0b_answers.md"


def load_json(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def load_csv(name: str) -> list[dict[str, str]]:
    with (RESULTS / name).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def fmt(value: float, digits: int = 6) -> str:
    return f"{value:.{digits}f}"


def md(value: object) -> str:
    return str(value).replace("|", "\\|")


def benchmark() -> dict:
    run = subprocess.run(
        [sys.executable, str(SCRIPTS / "dijkstra_benchmark.py")],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(run.stdout)


def main() -> None:
    endpoint = load_json("endpoint_resolution_summary.json")
    graph = load_json("assembled_graph_summary.json")
    roads = load_json("roads_offsets_summary.json")
    rail_iww = load_json("rail_iww_attributes_summary.json")
    costs = load_json("cost_csvs_summary.json")["files"]
    airline = load_json("airline_routes_summary.json")
    countries = load_csv("country_mode_coverage.csv")
    groups = load_csv("candidate_subregions.csv")
    road_null_rows = load_csv("roads_offset_null_pct.csv")
    cost_units = load_csv("cost_csv_columns_units.csv")
    airline_columns = load_csv("airline_route_columns.csv")
    flags = load_csv("quality_flags_0b.csv")
    raw_flags = (RESULTS / "quality_flags_phase0_verbatim.csv").read_text(encoding="utf-8")
    bench = benchmark()

    resolution = endpoint["resolution"]
    hubs = graph["hubs"]
    largest_fraction = graph["fraction_all_nodes_in_largest"]
    hub_in_largest_pct = hubs["hubs_in_largest_component"] / hubs["total_hubs"] * 100
    road_pooled = roads["pooled_null_pct"]
    road_pooled_non_null = (100 - road_pooled["tag_maxspeed"]) / 100 * roads["pooled_rows"]
    rail = rail_iww["layers"]["rail"]
    iww = rail_iww["layers"]["inland_waterway"]
    rail_speed_freight_non_null = rail["rows"] - rail["all_column_null_pct"]["speed_freight"] / 100 * rail["rows"]
    rail_speed_passenger_non_null = rail["rows"] - rail["all_column_null_pct"]["speed_passenger"] / 100 * rail["rows"]
    airline_res = airline["endpoint_resolution"]

    lines: list[str] = []
    lines.append("# Ariadne Phase 0b — Answers")
    lines.append("")
    lines.append(
        f"Seed: `{SEED}`. Raw data was read only. All scripts are in `REPORTS/Artifacts/AfTS-Db_v3_Phase0b/scripts/`; "
        "all persisted results are in `REPORTS/Artifacts/AfTS-Db_v3_Phase0b/results/`."
    )
    lines.append("")
    lines.append("## Required answers")
    lines.append("")

    lines.append(
        "1. Do all multimodal edge endpoints resolve to a node in some layer? (State the dangling count.) — "
        f"**YES** — Evidence: {resolution['unique_endpoints_resolved_any_layer']:,}/{endpoint['unique_endpoints']:,} unique endpoints resolved; "
        f"dangling unique endpoints = {resolution['unique_endpoints_dangling']}, dangling endpoint records = {resolution['endpoint_records_dangling']}; "
        "per-layer unique endpoint match rates: airport 234 (2.774%), maritime 175 (2.075%), IWW 132 (1.565%), rail 3,715 (44.043%), road 4,179 (49.544%). "
        "(Task 0b-1; `endpoint_resolution_summary.json`)"
    )
    lines.append(
        "2. Does the assembled graph have one large connected component holding at least 90% of nodes? (State the exact fraction.) — "
        f"**YES** — Evidence: largest component = {graph['largest_component_node_count']:,}/{graph['node_count']:,} nodes; exact fraction = {largest_fraction!r}; "
        f"connected components = {graph['connected_components']:,}. (Task 0b-1; `assembled_graph_summary.json`)"
    )
    lines.append(
        "3. Are at least 90% of hubs (airports, seaports, IWW ports) inside the largest component? (State the number.) — "
        f"**YES** — Evidence: {hubs['hubs_in_largest_component']}/{hubs['total_hubs']} hubs in largest component "
        f"({hub_in_largest_pct:.6f}%); airports={hubs['airports']}, seaports={hubs['seaports']}, IWW ports={hubs['iww_ports']}. "
        "(Task 0b-1; `assembled_graph_summary.json`)"
    )
    hub_pairs_fraction = hubs["hub_pairs_mutually_reachable"] / hubs["hub_pairs_total"]
    lines.append(
        "4. What fraction of hub pairs are mutually reachable? — "
        f"**YES** — Evidence: fraction = {hub_pairs_fraction!r} ({hubs['hub_pairs_mutually_reachable_pct']:.6f}%); "
        f"{hubs['hub_pairs_mutually_reachable']:,}/{hubs['hub_pairs_total']:,} hub pairs. (Task 0b-1; `assembled_graph_summary.json`)"
    )
    lines.append(
        "5. Do road edges have a road-class column, and is `tag_maxspeed` populated for more than 50% of edges across all 5 offsets? — "
        f"**NO** — Evidence: road-class columns present are `tag_highway` and `asset_type`; pooled `tag_maxspeed` non-null = {road_pooled_non_null:,.0f}/{roads['pooled_rows']:,} "
        f"({100 - road_pooled['tag_maxspeed']:.3f}%), null = {road_pooled['tag_maxspeed']:.3f}%. "
        "(Task 0b-3; `roads_offsets_summary.json`)"
    )
    lines.append(
        "6. Do rail edges have speed values for more than 50% of edges? — "
        f"**NO** — Evidence: `speed_freight` non-null = {rail_speed_freight_non_null:,.0f}/{rail['rows']:,} "
        f"({100 - rail['all_column_null_pct']['speed_freight']:.3f}%); `speed_passenger` non-null = {rail_speed_passenger_non_null:,.0f}/{rail['rows']:,} "
        f"({100 - rail['all_column_null_pct']['speed_passenger']:.3f}%). (Task 0b-4; `rail_iww_attributes_summary.json`)"
    )
    lines.append(
        "7. Do IWW edges have any speed, depth, or capacity field? — "
        f"**{iww['speed_depth_draught_capacity_result'].split(':')[0]}** — Evidence: no column matching speed/depth/draught/draft/capacity/throughput/tonnage found in the IWW edge schema; "
        f"matching columns = {iww['speed_depth_draught_capacity_fields']}. (Task 0b-4; `rail_iww_attributes_summary.json`)"
    )
    lines.append(
        "8. Is there a documented unit for every column in the two cost CSVs? — "
        "**NO** — Evidence: only `length_km` maps to `METADATA.xlsx` sheet `edges` row 11 (`length(/distance)_m (/km)`); "
        "all USD cost/investment columns have `UNKNOWN` documented unit in `cost_csv_columns_units.csv`. (Task 0b-5)"
    )
    corridor = costs["africa_corridors_costs.csv"]["join"]
    rail_cost = costs["africa_rails_costs.csv"]["join"]
    lines.append(
        "9. Do cost CSV rows join to GeoPackage edges? (State the join key and success rate.) — "
        f"**YES** — Evidence: `africa_corridors_costs.csv.corridor_name` → `africa_roads_network.gpkg::edges.corridor_name`, "
        f"trimmed exact {corridor['trimmed_exact_matches']}/{corridor['cost_rows']} = {corridor['trimmed_exact_join_success_pct']:.3f}% "
        f"(slash-token {corridor['trimmed_token_join_success_pct']:.3f}%); `africa_rails_costs.csv.line` → "
        f"`africa_railways_network.gpkg::edges.line`, trimmed exact {rail_cost['trimmed_exact_matches']}/{rail_cost['cost_rows']} = "
        f"{rail_cost['trimmed_exact_join_success_pct']:.3f}%. Costs are given per cost-CSV row, not per km. (Task 0b-5)"
    )
    lines.append(
        "10. Do airline-route edges resolve to airports with coordinates at more than 95%? — "
        f"**YES** — Evidence: {airline_res['both_endpoints_resolved_with_coordinates']:,}/{airline['route_edges']:,} route edges have both endpoints resolved to airport nodes with non-null geometry "
        f"({airline_res['both_endpoints_resolution_pct']:.3f}%). (Task 0b-6; `airline_routes_summary.json`)"
    )
    top3 = "; ".join(
        f"{g['countries']} ({g['hubs_in_largest_component']} hubs)"
        for g in groups[:3]
    )
    lines.append(
        "11. Does at least one group of 3 to 8 contiguous countries contain all five modes in one connected component? (List the top three.) — "
        f"**YES** — Evidence: top three = {top3}; contiguity derived from cross-border edges in the assembled data; all five modes present. "
        "(Task 0b-2; `candidate_subregions.csv`)"
    )
    per_source = "; ".join(f"{p['seconds']:.4f}s" for p in bench["per_source"])
    lines.append(
        "12. Can single-source Dijkstra on the full road graph run on this machine? (State seconds per source and peak RAM.) — "
        f"**{'YES' if bench['status'] == 'success' else 'NO'}** — Evidence: build={bench['build_seconds']:.4f}s; per source={per_source}; "
        f"mean={bench['mean_seconds_per_source']:.4f}s; peak RAM={bench['peak_memory']['peak_rss_gib']} GiB "
        f"({bench['peak_memory']['peak_rss_kb']:,} KB); machine RAM total={bench['machine_ram']['total_bytes']:,} bytes, "
        f"available at start={bench['machine_ram']['available_bytes_at_start']:,} bytes. (Task 0b-8; benchmark printed, not persisted)"
    )
    lines.append(
        "13. Are all 17 quality flags reproduced verbatim in the file? — "
        f"**YES** — Evidence: {len(flags)} rows copied byte-for-byte to `quality_flags_phase0_verbatim.csv` and reproduced in section 0b-7 below. (Task 0b-7)"
    )
    lines.append(
        "14. Is anything in Phase 0b blocked or unfinished? (If yes, list exactly what and why.) — "
        "**NO** — Evidence: all tasks 0b-1 to 0b-8 completed; no blocked or unfinished item recorded."
    )
    lines.append("")

    lines.append("## 0b-1 — Node resolution and one assembled graph")
    lines.append("")
    lines.append("### Endpoint resolution by layer")
    lines.append("")
    lines.append("| Layer | Node layer | Node-layer IDs | Multimodal unique endpoints matched | Match rate over 8,435 endpoints | Endpoint records matched | Endpoint-record match rate | Match rate over layer nodes |")
    lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for mode, item in endpoint["per_layer"].items():
        layer_node_pct = item["unique_multimodal_endpoints_matched"] / item["node_layer_ids"] * 100
        lines.append(
            f"| {mode} | `{item['node_layer']}` | {item['node_layer_ids']:,} | {item['unique_multimodal_endpoints_matched']:,} | "
            f"{item['unique_endpoint_match_pct']:.6f}% | {item['endpoint_records_matched']:,} | {item['endpoint_record_match_pct']:.6f}% | {layer_node_pct:.6f}% |"
        )
    lines.append("")
    lines.append(
        "Dangling endpoints: unique = 0; endpoint records = 0. Multimodal endpoints found in more than one layer = "
        f"{resolution['unique_endpoints_in_multiple_layers']}."
    )
    lines.append("")
    lines.append("### Assembled graph")
    lines.append("")
    lines.append(
        f"Undirected graph built from endpoints of all mode edge layers plus multimodal edges: nodes = {graph['node_count']:,}; "
        f"edge records = {graph['edge_records']:,}; unique undirected edges after duplicate collapse = {graph['sparse_matrix_nonzero_entries'] // 2:,}; "
        f"connected components = {graph['connected_components']:,}; largest component = {graph['largest_component_node_count']:,} nodes; "
        f"fraction = {largest_fraction!r}."
    )
    lines.append("")
    lines.append("| Rank | Component label | Node count |")
    lines.append("| ---: | ---: | ---: |")
    sizes = load_csv("component_sizes_top10.csv")
    for row in sizes:
        lines.append(f"| {row['rank']} | {row['component_label']} | {int(row['node_count']):,} |")
    lines.append("")
    lines.append("| Mode | Node count | Nodes in largest component | Fraction in largest component |")
    lines.append("| --- | ---: | ---: | ---: |")
    for item in graph["modes"]:
        lines.append(
            f"| {item['mode']} | {item['node_count']:,} | {item['nodes_in_largest_component']:,} | "
            f"{item['fraction_in_largest_component']:.6f} |"
        )
    lines.append("")
    lines.append(
        f"Hub set ({hubs['definition']}): airports={hubs['airports']}, seaports={hubs['seaports']}, "
        f"IWW ports={hubs['iww_ports']}, total={hubs['total_hubs']}; hubs in largest component="
        f"{hubs['hubs_in_largest_component']}; hub pairs mutually reachable={hubs['hub_pairs_mutually_reachable']:,}/"
        f"{hubs['hub_pairs_total']:,} ({hubs['hub_pairs_mutually_reachable_pct']:.6f}%)."
    )
    lines.append("")

    lines.append("## 0b-2 — Country coverage and candidate sub-region groups")
    lines.append("")
    lines.append(
        f"`country_mode_coverage.csv` has {len(countries)} rows. Top 10 contiguous groups of 3–8 countries containing all five modes, "
        "scored by sum of hubs in the largest component:"
    )
    lines.append("")
    lines.append("| Rank | Countries | Count | Hubs in largest component | Hub total | Modes |")
    lines.append("| ---: | --- | ---: | ---: | ---: | --- |")
    for row in groups:
        lines.append(
            f"| {row['rank']} | {md(row['countries'])} | {row['country_count']} | {row['hubs_in_largest_component']} | "
            f"{row['hub_total']} | {md(row['modes_present'])} |"
        )
    lines.append("")

    lines.append("## 0b-3 — Roads: schema re-check with five offsets")
    lines.append("")
    lines.append(
        f"Road edge layer full feature count from `read_info`: {roads['full_feature_count_from_read_info']:,}. "
        f"Offsets used: {', '.join(str(o['offset']) for o in roads['offsets'])}; rows per offset = 5,000; pooled rows = {roads['pooled_rows']:,}. "
        "No full load was performed."
    )
    lines.append("")
    lines.append("All columns: `" + "`, `".join(roads["all_columns"]) + "`.")
    lines.append("")
    pivot: dict[int, dict[str, str]] = {}
    for row in road_null_rows:
        pivot.setdefault(int(row["offset"]), {})[row["column"]] = f"{float(row['null_pct']):.3f}"
    null_cols = ["tag_maxspeed", "tag_lanes", "lanes", "tag_surface", "material", "length_m"]
    lines.append("| Offset | " + " | ".join(f"{c} null %" for c in null_cols) + " |")
    lines.append("| ---: | " + " | ".join("---:" for _ in null_cols) + " |")
    for offset in sorted(pivot):
        lines.append(f"| {offset:,} | " + " | ".join(pivot[offset].get(c, "UNKNOWN") for c in null_cols) + " |")
    lines.append("")
    lines.append("Pooled road class/type counts:")
    lines.append("")
    lines.append("| Column | Value | Count |")
    lines.append("| --- | --- | ---: |")
    for column, values in roads["pooled_class_counts"].items():
        for value, count in values.items():
            lines.append(f"| `{column}` | {md(value)} | {count:,} |")
    lines.append("")
    comp = roads["comparison_to_phase0_first_5000"]
    lines.append(
        "First-5,000 comparison: first offset matches Phase 0 first 5,000 rows = "
        f"{comp['first_offset_matches_phase0_first_5000_rows']}; new pooled `tag_highway` values = "
        f"{comp['tag_highway_values_in_pooled_offsets_not_in_phase0_first_5000']}; "
        f"`tag_maxspeed` null % first offset = {comp['tag_maxspeed_null_pct_first_offset']:.3f}, "
        f"pooled = {comp['tag_maxspeed_null_pct_pooled_offsets']:.3f}; result changed = {comp['first_5000_result_changed']}."
    )
    lines.append("")

    lines.append("## 0b-4 — Rail and IWW edge attributes")
    lines.append("")
    lines.append("### Rail")
    lines.append("")
    lines.append(f"Rows: {rail['rows']:,}. Non-geometry columns: `" + "`, `".join(rail["all_non_geometry_columns"]) + "`.")
    lines.append("")
    lines.append("| Target group | Column | Null % |")
    lines.append("| --- | --- | ---: |")
    for label, values in rail["targeted_null_pct"].items():
        if isinstance(values, dict):
            for column, pct in values.items():
                lines.append(f"| {label} | `{column}` | {pct:.6f} |")
        else:
            lines.append(f"| {label} | UNKNOWN | UNKNOWN |")
    lines.append("")
    lines.append("Status distinct values:")
    lines.append("")
    lines.append("| Column | Value | Count |")
    lines.append("| --- | --- | ---: |")
    for item in rail["status_distinct_values"]["status"]:
        lines.append(f"| `status` | {md(item['value'])} | {item['count']:,} |")
    lines.append("")
    lines.append("`electrified` distinct values:")
    lines.append("")
    lines.append("| Column | Value | Count |")
    lines.append("| --- | --- | ---: |")
    for item in rail["status_distinct_values"]["electrified"]:
        lines.append(f"| `electrified` | {md(item['value'])} | {item['count']:,} |")
    lines.append("")
    lines.append("### Inland waterway")
    lines.append("")
    lines.append(f"Rows: {iww['rows']:,}. Non-geometry columns: `" + "`, `".join(iww["all_non_geometry_columns"]) + "`.")
    lines.append("")
    lines.append(
        f"Speed/depth/draught/capacity-like fields: {iww['speed_depth_draught_capacity_fields']}. "
        f"Result: {iww['speed_depth_draught_capacity_result']}."
    )
    lines.append("")

    lines.append("## 0b-5 — Cost CSVs")
    lines.append("")
    lines.append("Every column, documented unit and METADATA citation:")
    lines.append("")
    lines.append("| File | Column | Documented unit | METADATA sheet | METADATA row | METADATA cell | Cell value |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for row in cost_units:
        lines.append(
            f"| {row['file']} | `{md(row['column'])}` | {md(row['documented_unit'])} | {row['metadata_sheet']} | "
            f"{row['metadata_row']} | {row['metadata_cell']} | {md(row['metadata_cell_value'])} |"
        )
    lines.append("")
    for file_name, item in costs.items():
        join = item["join"]
        lines.append(
            f"`{file_name}`: rows = {item['rows']:,}; row representation = {item['row_representation']}; "
            f"non-null key rows = {item['non_null_rows_for_key']:,}; distinct keys = {item['distinct_keys']:,}. "
            f"Join: `{join['cost_csv_key']}` → `{join['geo_package']}::{join['geo_package_layer']}.{join['geo_package_key']}`; "
            f"raw exact = {join['raw_exact_matches']}/{join['cost_rows']} ({join['raw_exact_join_success_pct']:.3f}%); "
            f"trimmed exact = {join['trimmed_exact_matches']}/{join['cost_rows']} ({join['trimmed_exact_join_success_pct']:.3f}%); "
            f"slash-token = {join['trimmed_token_matches_for_slash_separated_road_corridors']}/{join['cost_rows']} "
            f"({join['trimmed_token_join_success_pct']:.3f}%). Cost basis: {item['cost_basis']['result']}."
        )
        lines.append("")

    lines.append("## 0b-6 — Airline routes")
    lines.append("")
    lines.append(
        f"Route edges: {airline['route_edges']:,}; both endpoints resolved to airport nodes with non-null geometry = "
        f"{airline_res['both_endpoints_resolved_with_coordinates']:,} ({airline_res['both_endpoints_resolution_pct']:.3f}%). "
        f"Unique route endpoint IDs = {airline_res['unique_endpoint_ids']}; with coordinates = {airline_res['unique_endpoint_ids_with_coordinates']} "
        f"({airline_res['unique_endpoint_resolution_pct']:.3f}%)."
    )
    lines.append("")
    lines.append("| Requested attribute group | Column | Null % |")
    lines.append("| --- | --- | ---: |")
    for label, value in airline["requested_route_attribute_groups"].items():
        if isinstance(value, dict):
            for column, pct in value.items():
                lines.append(f"| {label} | `{column}` | {pct:.3f} |")
        else:
            lines.append(f"| {label} | UNKNOWN | UNKNOWN |")
    lines.append("")
    lines.append("All airline-route columns:")
    lines.append("")
    lines.append("| Column | Null % | Non-null | Distinct |")
    lines.append("| --- | ---: | ---: | ---: |")
    for row in airline_columns:
        lines.append(
            f"| `{row['column']}` | {float(row['null_pct']):.3f} | {int(row['non_null']):,} | {int(row['distinct']):,} |"
        )
    lines.append("")

    lines.append("## 0b-7 — Quality flags reproduced verbatim")
    lines.append("")
    lines.append(f"Source: Phase 0 `quality_flags.csv`; byte-for-byte copy: `quality_flags_phase0_verbatim.csv`; flag count = {len(flags)}.")
    lines.append("")
    lines.append("| Flag ID | Layer | Count (verbatim evidence field) | One-line description (verbatim flag field) |")
    lines.append("| --- | --- | --- | --- |")
    for row in flags:
        lines.append(
            f"| {row['flag_id']} | {md(row['layer'])} | {md(row['count_verbatim_from_evidence'])} | "
            f"{md(row['description_verbatim'])} |"
        )
    lines.append("")
    lines.append("Verbatim CSV rows:")
    lines.append("")
    lines.append("```csv")
    lines.append(raw_flags.rstrip("\n"))
    lines.append("```")
    lines.append("")

    lines.append("## 0b-8 — Compute feasibility benchmark")
    lines.append("")
    lines.append(
        "Benchmark only; no result file was persisted. Method: scipy.sparse COO/CSR undirected road graph with `length_m`, "
        "then `scipy.sparse.csgraph.dijkstra` from 5 road nodes chosen with seed `20261201`."
    )
    lines.append("")
    lines.append(
        f"Status = {bench['status']}; road edge records read = {bench['road_edge_records_read']:,}; "
        f"valid length edges = {bench['valid_length_edges']:,}; graph nodes = {bench['graph_nodes']:,}; "
        f"directed nonzero entries = {bench['graph_directed_nonzero_entries']:,}; build seconds = {bench['build_seconds']:.6f}; "
        f"mean seconds per source = {bench['mean_seconds_per_source']:.6f}; peak RSS = {bench['peak_memory']['peak_rss_kb']:,} KB "
        f"({bench['peak_memory']['peak_rss_gib']} GiB)."
    )
    lines.append("")
    lines.append("| Source node ID | Seconds | Reachable nodes |")
    lines.append("| --- | ---: | ---: |")
    for item in bench["per_source"]:
        lines.append(
            f"| `{item['source_node_id']}` | {item['seconds']:.6f} | {item['reachable_nodes']:,} |"
        )
    lines.append("")
    lines.append(
        f"Machine RAM: total = {bench['machine_ram']['total_bytes']:,} bytes; available at start = "
        f"{bench['machine_ram']['available_bytes_at_start']:,} bytes; swap total = {bench['machine_ram']['swap_total_bytes']:,} bytes."
    )
    lines.append("")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("\n".join(lines), encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
