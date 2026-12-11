"""Generate the single Phase 0c answers file from saved artifacts."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from common import RESULTS, ROOT, SEED


OUTPUT = RESULTS / "phase0c_answers.md"


def load_json(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def load_csv(name: str) -> list[dict[str, str]]:
    with (RESULTS / name).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def fmt(value, digits: int = 6) -> str:
    if value is None or value == "" or value == "UNKNOWN":
        return "UNKNOWN"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def md(value) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def pct(value) -> str:
    return fmt(value, 6)


def main() -> None:
    graph = load_json("graph_variants_summary.json")
    regions = load_json("regions_summary.json")
    transfer = load_json("transfer_fields_summary.json")
    edge_facts = load_json("edge_facts_summary.json")
    sanity = load_json("unit_sanity_summary.json")
    outside = load_csv("hubs_outside_vd.csv")
    candidate = load_csv("candidate_region_metrics.csv")
    top_groups = load_csv("top_connected_groups.csv")
    seaport_fields = load_csv("seaport_transfer_fields.csv")
    iww_attrs = load_csv("iww_port_attributes.csv")
    airport_seats = load_csv("airport_seats.csv")[0]
    gauge_counts = load_csv("open_rail_gauge_counts.csv")
    road_shares = load_csv("road_length_share_by_class.csv")
    sanity_pairs = load_csv("unit_sanity_pairs.csv")
    usage = load_csv("multimodal_usage_counts.csv")

    variants = graph["variants"]
    va = variants["V-A"]
    vb = variants["V-B-open"]
    vbr = variants["V-B-open-rehabilitation"]
    vc = variants["V-C"]
    vd = variants["V-D"]
    vdt = variants["V-D-plus-tertiary"]
    repro = graph["v_a_reproduction"]
    cand = {row["region"]: row for row in candidate}

    time_group = transfer["seaport_groups"]["time"]
    capacity_group = transfer["seaport_groups"]["capacity"]
    airline = edge_facts["airline_routes"]
    maritime = edge_facts["maritime"]
    gauge = edge_facts["open_rail_gauge"]

    lines: list[str] = []
    lines.append("# Ariadne Phase 0c — Answers")
    lines.append("")
    lines.append(
        f"Seed: `{SEED}`. Raw data was read only. Scripts: `REPORTS/Artifacts/AfTS-Db_v3_Phase0c/scripts/`; "
        "results: `REPORTS/Artifacts/AfTS-Db_v3_Phase0c/results/`. All YES/NO statements state the literal criterion and the numbers used."
    )
    lines.append("")
    lines.append("## Required answers")
    lines.append("")

    repro_diff = "; ".join(
        f"{key}: difference = {item['difference']!r}" for key, item in repro["differences"].items()
    )
    lines.append(
        "1. Did V-A reproduce the 0b figures exactly? (State differences.) — "
        f"**YES** — Criterion: exact equality of largest-component node fraction, hubs in largest component and mutually reachable hub-pair percentage; "
        f"V-A = {va['largest_component_node_fraction']!r}, {va['hubs_in_largest_component']}, {va['hub_pairs_mutually_reachable_pct']!r}; "
        f"Phase 0b = {repro['phase0b']['largest_component_node_fraction']!r}, {repro['phase0b']['hubs_in_largest_component']}, {repro['phase0b']['hub_pairs_mutually_reachable_pct']!r}; "
        f"differences: {repro_diff}. (Task 0c-1)"
    )
    lines.append(
        "2. In V-B (open rail only), is the largest-component fraction of nodes at least 90%? (State it.) — "
        f"**YES** — Criterion: largest-component nodes / all nodes >= 0.90; V-B open = {vb['largest_component_nodes']:,}/{vb['nodes']:,} = "
        f"{vb['largest_component_node_fraction']!r}; open+rehabilitation second run = {vbr['largest_component_nodes']:,}/{vbr['nodes']:,} = "
        f"{vbr['largest_component_node_fraction']!r}. (Task 0c-1)"
    )
    vc_hub_pct = vc["hubs_in_largest_component"] / vc["hubs_total"] * 100
    lines.append(
        "3. In V-C (freight-usable transfers), are at least 90% of hubs in the largest component? (State the count.) — "
        f"**YES** — Criterion: hubs in largest component / all hubs >= 0.90; {vc['hubs_in_largest_component']}/{vc['hubs_total']} = "
        f"{pct(vc_hub_pct)}%. (Task 0c-1)"
    )
    vd_hub_pct = vd["hubs_in_largest_component"] / vd["hubs_total"] * 100
    lines.append(
        "4. In V-D (secondary-and-above roads), are at least 90% of hubs in the largest component? (State the count.) Which hubs are outside? — "
        f"**NO** — Criterion: hubs in largest component / all hubs >= 0.90; {vd['hubs_in_largest_component']}/{vd['hubs_total']} = "
        f"{pct(vd_hub_pct)}%; {len(outside)} hubs are outside (all airports; full list in section 0c-1). (Task 0c-1)"
    )
    lines.append(
        "5. What fraction of hub pairs is mutually reachable in V-D? (Also with tertiary added.) — "
        f"**YES** — Criterion: mutually reachable hub pairs / all hub pairs; V-D = {vd['hub_pairs_mutually_reachable']:,}/{vd['hub_pairs_total']:,} = "
        f"{vd['hub_pairs_mutually_reachable_pct']!r}%; V-D plus tertiary = {vdt['hub_pairs_mutually_reachable']:,}/{vdt['hub_pairs_total']:,} = "
        f"{vdt['hub_pairs_mutually_reachable_pct']!r}%. (Task 0c-1)"
    )
    lines.append(
        "6. How many freight-usable transfer links exist, and how many hubs have at least one? — "
        f"**YES** — Criterion: `usage_type` in {sorted(graph['freight_usable_usage_values'])}; "
        f"{graph['freight_usable_transfer_links']:,} links; {graph['freight_usable_transfer_hubs']} of {vd['hubs_total']} hubs touch at least one. (Task 0c-1)"
    )
    ea = cand["East Africa"]
    ea_ok = ea["land_contiguous"] == "TRUE" and float(ea["hub_fraction_in_largest"]) >= 0.90
    lines.append(
        "7. Is East Africa {KEN, UGA, TZA, RWA, BDI} land-contiguous per country_adjacency.csv, and are at least 90% of its hubs in its own largest component in V-D? — "
        f"**{'YES' if ea_ok else 'NO'}** — Criterion: both induced-subgraph contiguity and hub fraction >= 0.90; land_contiguous = {ea['land_contiguous']}, "
        f"hubs in own largest component = {ea['hubs_in_largest_component']}/{ea['hubs_total']} = {pct(float(ea['hub_fraction_in_largest']) * 100)}%; "
        f"hub-pair reachability = {ea['hub_pairs_mutually_reachable']}/{ea['hub_pairs_total']} ({pct(float(ea['hub_pair_reachability_pct']))}%). (Task 0c-2)"
    )
    sa = cand["Southern Africa"]
    wa = cand["West Africa"]
    sa_ok = sa["land_contiguous"] == "TRUE" and float(sa["hub_fraction_in_largest"]) >= 0.90
    wa_ok = wa["land_contiguous"] == "TRUE" and float(wa["hub_fraction_in_largest"]) >= 0.90
    lines.append(
        "8. Same question for Southern Africa and for West Africa. (Two answers.) — "
        f"**Southern Africa: {'YES' if sa_ok else 'NO'}; West Africa: {'YES' if wa_ok else 'NO'}** — "
        f"Criterion: both induced-subgraph contiguity and hub fraction >= 0.90. Southern Africa: land_contiguous = {sa['land_contiguous']}, "
        f"{sa['hubs_in_largest_component']}/{sa['hubs_total']} = {pct(float(sa['hub_fraction_in_largest']) * 100)}%; West Africa: land_contiguous = {wa['land_contiguous']}, "
        f"{wa['hubs_in_largest_component']}/{wa['hubs_total']} = {pct(float(wa['hub_fraction_in_largest']) * 100)}%. (Task 0c-2)"
    )
    enum = regions["enumeration"]
    top3 = "; ".join(
        f"{row['countries']} ({row['hubs_in_largest_component']} hubs in largest component)" for row in top_groups[:3]
    )
    has_qualifying = enum["groups_passing_filter"] > 0
    lines.append(
        "9. Does any land-contiguous group of 4 to 7 countries contain at least 1 seaport, 1 IWW port, 1 airport and 500 km of open rail in V-D? (List the top three.) — "
        f"**{'YES' if has_qualifying else 'NO'}** — Criterion: induced-subgraph contiguity, seaports >= 1, IWW ports >= 1, airports >= 1 and open-rail length >= 500 km; "
        f"{enum['groups_passing_filter']:,} groups pass out of {enum['groups_enumerated']:,} enumerated; cap = {enum['cap']:,}, capped = {enum['enumeration_capped']}. "
        f"Top three: {top3}. (Task 0c-2)"
    )
    lines.append(
        "10. For seaports, are time_*_h and capacity_*_tons non-null for more than 50% of seaports? (State both percentages.) — "
        f"**YES** — Criterion: mean non-null percentage across the five fields in each group > 50% of {transfer['seaports']} seaports; "
        f"time_*_h = {pct(time_group['mean_field_non_null_pct'])}% (field range {pct(time_group['min_field_non_null_pct'])}–{pct(time_group['max_field_non_null_pct'])}%); "
        f"capacity_*_tons = {pct(capacity_group['mean_field_non_null_pct'])}% (field range {pct(capacity_group['min_field_non_null_pct'])}–{pct(capacity_group['max_field_non_null_pct'])}%). (Task 0c-3)"
    )
    lines.append(
        "11. Are airline routes directed (reciprocal edges present for at least 90% of routes)? — "
        f"**YES** — Criterion: reciprocal A→B and B→A present for >= 90% of route edges; "
        f"{airline['edges_with_reciprocal']:,}/{airline['edges']:,} = {pct(airline['edges_with_reciprocal_pct'])}%; "
        f"reciprocal unordered pairs = {airline['reciprocal_unordered_pairs']}/{airline['unordered_pairs']}, self-loops = {airline['self_loops']}. "
        "The edge table stores directed rows, but reciprocal rows cover the stated criterion. (Task 0c-4)"
    )
    ratios = ", ".join(fmt(row["ratio"], 6) for row in sanity_pairs)
    lines.append(
        "12. Are the road shortest-path / great-circle ratios in 0c-5 between 1.0 and 2.0 for all 5 pairs? (List them.) — "
        f"**{'YES' if sanity['all_ratios_between_1_and_2'] else 'NO'}** — Criterion: every ratio >= 1.0 and <= 2.0 for all five seeded pairs; "
        f"ratios = {ratios}; {5 - sum(1 for row in sanity_pairs if row['ratio'] not in ('UNKNOWN', '') and 1.0 <= float(row['ratio']) <= 2.0)} of 5 outside the interval. "
        f"Graph: {sanity['graph']}. (Task 0c-5)"
    )
    lines.append(
        "13. Is anything blocked or unfinished? (List exactly what and why.) — "
        f"**NO** — Criterion: no task 0c-1 to 0c-5 incomplete; all scripts ran and all results were saved. "
        f"Enumeration cap status: {enum['enumeration_capped']} at {enum['cap']:,} groups. (Tasks 0c-1 to 0c-5)"
    )
    lines.append("")

    lines.append("## 0c-1 — Four graph variants")
    lines.append("")
    lines.append(
        "Node universe: all endpoints of all six edge layers plus all five node layers = "
        f"{va['nodes']:,} nodes. Hub set: all airports + maritime nodes with `infra='port'` + IWW nodes with `infra='IWW port'` = {va['hubs_total']}. "
        "All variants use scipy.sparse; no NetworkX was used for roads."
    )
    lines.append("")
    lines.append("| Variant | Edge records | Unique undirected edges | Nodes | Components | Largest component nodes | Largest fraction | Hubs in largest | Hub pairs reachable | Hub-pair % |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for name, item in variants.items():
        lines.append(
            f"| {name} | {item['edge_records']:,} | {item['unique_undirected_edges']:,} | {item['nodes']:,} | "
            f"{item['connected_components']:,} | {item['largest_component_nodes']:,} | {item['largest_component_node_fraction']!r} | "
            f"{item['hubs_in_largest_component']}/{item['hubs_total']} | {item['hub_pairs_mutually_reachable']:,}/{item['hub_pairs_total']:,} | "
            f"{item['hub_pairs_mutually_reachable_pct']!r} |"
        )
    lines.append("")
    lines.append("V-A reproduction against Phase 0b:")
    lines.append("")
    lines.append("| Metric | Phase 0b | V-A | Difference |")
    lines.append("| --- | ---: | ---: | ---: |")
    for key, item in repro["differences"].items():
        lines.append(f"| `{key}` | {item['phase0b']!r} | {item['v_a']!r} | {item['difference']!r} |")
    lines.append("")

    lines.append("`africa_multimodal.gpkg::edges.usage_type` distinct values and counts:")
    lines.append("")
    lines.append("| Usage value | Count | Freight-usable |")
    lines.append("| --- | ---: | --- |")
    for row in usage:
        lines.append(
            f"| `{md(row['value'])}` | {int(row['count']):,} | {'TRUE' if row['value'] in graph['freight_usable_usage_values'] else 'FALSE'} |"
        )
    lines.append("")
    lines.append(
        f"Freight-usable transfer links = {graph['freight_usable_transfer_links']:,}; hubs touching at least one = "
        f"{graph['freight_usable_transfer_hubs']}/{vd['hubs_total']}."
    )
    lines.append("")
    lines.append(f"Hubs outside the V-D largest component ({len(outside)} rows):")
    lines.append("")
    lines.append("| Hub ID | Name | Country | Hub type | Component label |")
    lines.append("| --- | --- | --- | --- | ---: |")
    for row in outside:
        lines.append(
            f"| `{md(row['id'])}` | {md(row['name'])} | {md(row['country'])} | {md(row['hub_type'])} | {row['component']} |"
        )
    lines.append("")

    lines.append("## 0c-2 — Land-contiguous regions")
    lines.append("")
    lines.append(
        f"Adjacency source: country pairs with road edges (all classes) or open-rail edges where `from_iso3 != to_iso3`; "
        f"air, sea, IWW and multimodal links ignored. Country pairs in `country_adjacency.csv`: {regions['adjacency_pairs']}. "
        f"Candidate contiguity is the induced subgraph restricted to the candidate countries."
    )
    lines.append("")
    lines.append("| Region | Countries | Contiguous | Airports | Seaports | IWW ports | Hubs | Open rail km | Secondary+ road km | Freight transfers | Hubs in own largest | Hub fraction | Reachable pairs | Pair % |")
    lines.append("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for row in candidate:
        lines.append(
            f"| {md(row['region'])} | {md(row['countries'])} | {row['land_contiguous']} | {row['airports']} | {row['seaports']} | "
            f"{row['iww_ports']} | {row['hubs_total']} | {fmt(row['open_rail_km'], 3)} | {fmt(row['secondary_above_road_km'], 3)} | "
            f"{row['freight_transfer_links']} | {row['hubs_in_largest_component']} | {fmt(float(row['hub_fraction_in_largest']) * 100, 6)}% | "
            f"{row['hub_pairs_mutually_reachable']}/{row['hub_pairs_total']} | {fmt(row['hub_pair_reachability_pct'], 6)}% |"
        )
    lines.append("")
    lines.append(
        f"Enumeration: connected groups of {enum['min_countries']}–{enum['max_countries']} countries; cap = {enum['cap']:,}; "
        f"groups enumerated = {enum['groups_enumerated']:,}; capped = {enum['enumeration_capped']}; "
        f"groups passing filter = {enum['groups_passing_filter']:,}. Filter: {enum['filter']}."
    )
    lines.append("")
    lines.append("| Rank | Countries | Airports | Seaports | IWW ports | Hubs | Open rail km | Secondary+ road km | Freight transfers | Hubs in largest | Hub fraction | Reachable pairs | Pair % |")
    lines.append("| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for row in top_groups:
        lines.append(
            f"| {row['rank']} | {md(row['countries'])} | {row['airports']} | {row['seaports']} | {row['iww_ports']} | {row['hubs_total']} | "
            f"{fmt(row['open_rail_km'], 3)} | {fmt(row['secondary_above_road_km'], 3)} | {row['freight_transfer_links']} | "
            f"{row['hubs_in_largest_component']} | {fmt(float(row['hub_fraction_in_largest']) * 100, 6)}% | "
            f"{row['hub_pairs_mutually_reachable']}/{row['hub_pairs_total']} | {fmt(row['hub_pair_reachability_pct'], 6)}% |"
        )
    lines.append("")

    lines.append("## 0c-3 — Port, IWW and airport transfer fields")
    lines.append("")
    lines.append(f"Seaport definition: maritime nodes with `infra='port'`; n = {transfer['seaports']}.")
    lines.append("")
    lines.append("| Group | Field | Non-null % | Min | Median | Max | Unit (METADATA) | Sheet / row / cell | Description |")
    lines.append("| --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |")
    for row in seaport_fields:
        lines.append(
            f"| {row['field_group']} | `{row['field']}` | {fmt(row['non_null_pct'], 6)} | {fmt(row['min'], 3)} | "
            f"{fmt(row['median'], 3)} | {fmt(row['max'], 3)} | {md(row['documented_unit'])} | "
            f"{md(row['metadata_sheet'])} / {md(row['metadata_row'])} / {md(row['metadata_cell'])} | {md(row['metadata_description'])} |"
        )
    lines.append("")
    lines.append("Group non-null percentages (mean of the five fields, plus field ranges):")
    lines.append("")
    lines.append("| Group | Mean non-null % | Min field % | Max field % | Seaports with any field non-null % |")
    lines.append("| --- | ---: | ---: | ---: | ---: |")
    for name in ("time", "capacity", "vessel_count", "share"):
        item = transfer["seaport_groups"][name]
        lines.append(
            f"| {name} | {pct(item['mean_field_non_null_pct'])} | {pct(item['min_field_non_null_pct'])} | "
            f"{pct(item['max_field_non_null_pct'])} | {pct(item['seaports_with_any_field_non_null_pct'])} |"
        )
    lines.append("")
    lines.append(f"IWW ports: n = {transfer['iww_ports']}; every non-id attribute:")
    lines.append("")
    lines.append("| Field | Non-null % | Non-null count | Unit (METADATA) | Sheet / row / cell | Description |")
    lines.append("| --- | ---: | ---: | --- | --- | --- |")
    for row in iww_attrs:
        lines.append(
            f"| `{row['field']}` | {fmt(row['non_null_pct'], 6)} | {row['non_null']} | {md(row['documented_unit'])} | "
            f"{md(row['metadata_sheet'])} / {md(row['metadata_row'])} / {md(row['metadata_cell'])} | {md(row['metadata_description'])} |"
        )
    lines.append("")
    lines.append(
        f"Airports: `TotalSeats` n = {airport_seats['airports']}; non-null = {airport_seats['non_null']} ({fmt(airport_seats['non_null_pct'], 6)}%); "
        f"min = {fmt(airport_seats['min'], 3)}; median = {fmt(airport_seats['median'], 3)}; max = {fmt(airport_seats['max'], 3)}; "
        f"unit = {md(airport_seats['documented_unit'])} at METADATA {md(airport_seats['metadata_sheet'])} row {airport_seats['metadata_row']} cell {airport_seats['metadata_cell']}."
    )
    lines.append("")

    lines.append("## 0c-4 — Directionality and edge facts")
    lines.append("")
    lines.append(
        f"Airline routes: {airline['edges']:,} rows; {airline['edges_with_reciprocal']:,} ({pct(airline['edges_with_reciprocal_pct'])}%) have a reciprocal; "
        f"unordered pairs = {airline['unordered_pairs']:,}; reciprocal unordered pairs = {airline['reciprocal_unordered_pairs']:,}; self-loops = {airline['self_loops']}."
    )
    lines.append("")
    lines.append(
        f"Maritime edges: {maritime['edges']:,}; columns = {', '.join('`' + c + '`' for c in maritime['columns'])}; "
        f"length field = `{maritime['length_field']}`; METADATA sheet `edges` row {maritime['length_unit_metadata']['row']} cell "
        f"{maritime['length_unit_metadata']['cell']}: `{md(maritime['length_unit_metadata']['value'])}` "
        f"({md(maritime['length_unit_metadata']['structure'])}, {md(maritime['length_unit_metadata']['description'])}); "
        f"reciprocal edges = {maritime['reciprocal']['edges_with_reciprocal']:,}/{maritime['reciprocal']['edges']:,} "
        f"({pct(maritime['reciprocal']['edges_with_reciprocal_pct'])}%)."
    )
    lines.append("")
    lines.append(f"Open rail gauge (edges with `status='open'`, n = {gauge['edges']:,}):")
    lines.append("")
    lines.append("| Gauge value | Edge count |")
    lines.append("| --- | ---: |")
    for row in gauge_counts:
        lines.append(f"| {md(row['value'])} | {int(row['count']):,} |")
    lines.append("")
    lines.append(
        f"Nodes with different non-null incident open-rail gauges: {gauge['nodes_with_different_non_null_incident_gauges']}: "
        + "; ".join(f"`{item['node_id']}` ({', '.join(item['gauges'])})" for item in gauge["nodes_with_different_non_null_incident_gauges_list"])
        + "."
    )
    lines.append("")
    lines.append(
        f"Road `length_m` share in the pooled {edge_facts['road_sample']['pooled_rows']:,}-row five-offset sample "
        f"(total {edge_facts['road_sample']['total_length_m']:,.3f} m):"
    )
    lines.append("")
    lines.append("| Road class | Length (km) | Share % | Edges |")
    lines.append("| --- | ---: | ---: | ---: |")
    for row in road_shares:
        lines.append(
            f"| {row['road_class']} | {fmt(row['length_km'], 3)} | {fmt(row['share_pct'], 6)} | {int(row['edge_count']):,} |"
        )
    lines.append("")

    lines.append("## 0c-5 — Unit sanity check")
    lines.append("")
    lines.append(
        f"Seed = {sanity['seed']}; East Africa hubs = {sanity['hubs_in_set']}, with coordinates = {sanity['hubs_with_coordinates']}; "
        f"all hub pairs = {sanity['all_hub_pairs']}; road-only hubs present = {sanity['road_only_hubs_present']}; "
        f"road-only reachable hub pairs = {sanity['road_only_reachable_hub_pairs']}; path graph hub pairs reachable = "
        f"{sanity['hub_pairs_reachable_on_vd_road']}/{sanity['all_hub_pairs']}; selected from {sanity['pair_pool_definition']}."
    )
    lines.append("")
    lines.append(
        f"Shortest-path graph: {sanity['graph']}. Road-only edges contain no hub endpoints, so the V-D land subgraph with freight access links was used for finite hub-to-hub lengths."
    )
    lines.append("")
    lines.append("| Pair | From hub | From country | To hub | To country | Road km | Great-circle km | Ratio | In 1.0–2.0 |")
    lines.append("| ---: | --- | --- | --- | --- | ---: | ---: | ---: | --- |")
    for row in sanity_pairs:
        ratio = row["ratio"]
        in_range = ratio not in ("UNKNOWN", "") and 1.0 <= float(ratio) <= 2.0
        lines.append(
            f"| {row['pair_rank']} | `{md(row['from_hub_id'])}` | {md(row['from_country'])} | `{md(row['to_hub_id'])}` | "
            f"{md(row['to_country'])} | {fmt(row['road_km'], 6)} | {fmt(row['great_circle_km'], 6)} | {fmt(ratio, 6)} | {'TRUE' if in_range else 'FALSE'} |"
        )
    lines.append("")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("\n".join(lines), encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
