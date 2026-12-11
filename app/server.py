"""Phase 5: FastAPI Backend for the Ariadne Interactive Digital Twin Dashboard.

Serves the Google Stitch HTML frontend at `/` and exposes live `/api/*` endpoints
backed directly by Ariadne's real study-region network, Natural Earth true-to-scale
African geography, Phase 4 exports, and live cascade + rerouting + cost engine.

Run from project root:
    conda run -n ard uvicorn app.server:app --reload --port 8000
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any, Literal

import geopandas as gpd
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ariadne.cascade import CascadeResult, run_cascade_simulation
from ariadne.config import load_config
from ariadne.disruption import Disruption, parse_edge_key
from ariadne.regions import load_country_boundaries
from ariadne.rerouter import compare_policies_on_scenario
from ariadne.shipment_generator import (
    build_mode_expanded_routing_graph,
    get_transfer_time_and_fee,
    plan_route_on_expanded_graph,
)


class SimulateRequest(BaseModel):
    targetType: Literal["hub", "corridor", "node", "edge"] = "hub"
    targetId: str
    startTimeH: float = Field(default=0.0, ge=0.0, le=504.0)
    durationH: float = Field(default=48.0, ge=1.0, le=240.0)
    capacityRemainingPct: float = Field(default=0.0, ge=0.0, le=100.0)
    policy: Literal["P0", "P1", "P2"] = "P2"
    selectedShipmentId: str | None = None
    originHub: str | None = None
    destHub: str | None = None


def _geom_to_svg_path(geom, project_fn) -> str:
    """Convert a Shapely Polygon or MultiPolygon into an SVG path `d` string."""
    polys = []
    if geom is None or geom.is_empty:
        return ""
    if geom.geom_type == "Polygon":
        polys = [geom]
    elif geom.geom_type == "MultiPolygon":
        polys = list(geom.geoms)
    else:
        return ""

    parts: list[str] = []
    for poly in polys:
        coords = list(poly.exterior.coords)
        if len(coords) < 3:
            continue
        pts = [project_fn(float(lon), float(lat)) for lon, lat in coords]
        seg = " ".join(f"{'M' if i == 0 else 'L'} {x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
        parts.append(seg + " Z")
    return " ".join(parts)


class TwinStore:
    """In-memory read-only store loaded once from data/processed/ and config/parameters.yaml."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.config = load_config(root / "config" / "parameters.yaml")
        sdir = root / "data" / "processed" / "study_region"
        p4dir = root / "data" / "processed" / "phase4"

        if not (sdir / "hubs.csv").is_file():
            raise RuntimeError(
                f"Missing study region data in {sdir}. Run scripts/generate_shipments.py first."
            )

        self.hubs_df = pd.read_csv(sdir / "hubs.csv")
        self.corridors_df = pd.read_csv(sdir / "corridors.csv")
        self.shipments_df = pd.read_csv(sdir / "shipments.csv")
        self.expected_total_cost_base = round(float(self.shipments_df["planned_total_cost_usd"].sum()), 2)

        # Precompute undisrupted baseline cascade once (~0.15s)
        self.baseline: CascadeResult = run_cascade_simulation(
            self.hubs_df, self.corridors_df, self.shipments_df, self.config, disruptions=[]
        )
        # Mode-expanded routing graph for ad-hoc custom Origin -> Destination routes
        self.expanded_graph = build_mode_expanded_routing_graph(
            self.hubs_df, self.corridors_df, self.config
        )

        # Load real offline Natural Earth country polygons for the 7 study-region countries
        reg_cfg = self.config["network_rules"]["region_selection"]
        study_isos = set(reg_cfg["selected_study_region"]["countries"])
        plot_shp = root / reg_cfg.get("plot_shapefile", reg_cfg["boundary_shapefile"])
        if not plot_shp.is_file():
            plot_shp = root / reg_cfg["boundary_shapefile"]

        boundaries = load_country_boundaries(
            plot_shp,
            iso_columns_priority=list(reg_cfg["iso_columns_priority"]),
            iso_overrides=dict(reg_cfg["iso_overrides"]),
        )
        region_gdf = boundaries[boundaries["iso3"].isin(study_isos)].copy()

        # True-aspect proportional equirectangular projection into wide 1100x580 SVG canvas
        minx, miny, maxx, maxy = region_gdf.total_bounds
        lon_min = min(float(minx), float(self.hubs_df["lon"].min())) - 1.5
        lon_max = max(float(maxx), float(self.hubs_df["lon"].max())) + 1.5
        lat_min = min(float(miny), float(self.hubs_df["lat"].min())) - 1.5
        lat_max = max(float(maxy), float(self.hubs_df["lat"].max())) + 1.5

        mean_lat_rad = math.radians(0.5 * (lat_min + lat_max))
        cos_lat = math.cos(mean_lat_rad)

        vb_w, vb_h = 1100.0, 580.0
        pad_x, pad_y = 32.0, 26.0
        geo_w = (lon_max - lon_min) * cos_lat
        geo_h = lat_max - lat_min
        scale = min((vb_w - 2 * pad_x) / max(geo_w, 1e-6), (vb_h - 2 * pad_y) / max(geo_h, 1e-6))
        offset_x = (vb_w - geo_w * scale) * 0.5
        offset_y = (vb_h - geo_h * scale) * 0.5

        def project(lon: float, lat: float) -> tuple[float, float]:
            x = offset_x + (lon - lon_min) * cos_lat * scale
            y = offset_y + (lat_max - lat) * scale
            return round(x, 1), round(y, 1)

        self.project = project
        self.country_paths: list[dict[str, Any]] = []
        for row in region_gdf.itertuples(index=False):
            simp = row.geometry.simplify(0.06, preserve_topology=True)
            d_str = _geom_to_svg_path(simp, project)
            pt = simp.representative_point()
            lx, ly = project(float(pt.x), float(pt.y))
            self.country_paths.append(
                {
                    "iso3": str(row.iso3),
                    "d": d_str,
                    "labelX": lx,
                    "labelY": ly,
                }
            )

        self.hub_records: list[dict[str, Any]] = []
        self.hub_by_id: dict[str, dict[str, Any]] = {}
        for row in self.hubs_df.itertuples(index=False):
            hid = str(row.hub_id)
            short = str(row.name) if str(row.name) != "UNKNOWN" else hid
            iso = str(row.iso3)
            htype = str(row.hub_type)
            x, y = project(float(row.lon), float(row.lat))
            rec = {
                "id": hid,
                "name": f"{short} ({iso}) [{htype}]",
                "short": short,
                "iso3": iso,
                "type": htype,
                "lon": round(float(row.lon), 4),
                "lat": round(float(row.lat), 4),
                "x": x,
                "y": y,
            }
            self.hub_records.append(rec)
            self.hub_by_id[hid] = rec

        # Build corridor records (deduplicate symmetric undirected pairs for clean dropdown/map)
        self.corridor_records: list[dict[str, Any]] = []
        seen_undir: set[tuple[str, str, str]] = set()
        for row in self.corridors_df.itertuples(index=False):
            u, v, m = str(row.from_hub), str(row.to_hub), str(row.mode)
            key_u = (min(u, v), max(u, v), m)
            if key_u in seen_undir:
                continue
            seen_undir.add(key_u)
            u_short = self.hub_by_id.get(u, {}).get("short", u)
            v_short = self.hub_by_id.get(v, {}).get("short", v)
            self.corridor_records.append(
                {
                    "id": f"{u}|{v}|{m}",
                    "name": f"{u_short} -> {v_short} [{m}]",
                    "from": u,
                    "to": v,
                    "mode": m,
                    "length_km": round(float(row.length_km), 1),
                    "free_flow_time_h": round(float(row.free_flow_time_h), 2),
                }
            )

        # Load Phase 4 exports if present
        self.backtest_df = (
            pd.read_csv(p4dir / "backtest_scenarios.csv")
            if (p4dir / "backtest_scenarios.csv").is_file()
            else pd.DataFrame()
        )
        self.bottlenecks_df = (
            pd.read_csv(p4dir / "bottleneck_ranking.csv")
            if (p4dir / "bottleneck_ranking.csv").is_file()
            else pd.DataFrame()
        )
        self.sensitivity_df = (
            pd.read_csv(p4dir / "sensitivity_sweep.csv")
            if (p4dir / "sensitivity_sweep.csv").is_file()
            else pd.DataFrame()
        )
        self.study_summary = (
            json.loads((p4dir / "study_summary.json").read_text(encoding="utf-8"))
            if (p4dir / "study_summary.json").is_file()
            else {}
        )

        self.default_shipments = self._format_baseline_shipments(limit=120)

    def _mode_chain_label(self, modes: list[str]) -> str:
        if not modes:
            return "—"
        dedup = [modes[0]]
        for m in modes[1:]:
            if m != dedup[-1]:
                dedup.append(m)
        return " -> ".join(m.upper() if m == "iww" else m.capitalize() for m in dedup)

    def _compute_hub_arrival_hours(self, hubs_seq: list[str], modes_seq: list[str]) -> list[float]:
        corr_t = getattr(self, "_corr_time_lookup", None)
        if corr_t is None:
            corr_t = {
                (str(r.from_hub), str(r.to_hub), str(r.mode)): float(r.free_flow_time_h)
                for r in self.corridors_df.itertuples(index=False)
            }
            self._corr_time_lookup = corr_t
        hub_lk = getattr(self, "_hub_df_lookup", None)
        if hub_lk is None:
            hub_lk = self.hubs_df.set_index("hub_id").to_dict(orient="index")
            self._hub_df_lookup = hub_lk
        arr = [0.0]
        t_acc = 0.0
        prev_m: str | None = None
        for i, m in enumerate(modes_seq):
            if i + 1 >= len(hubs_seq):
                break
            if prev_m is not None and prev_m != m:
                t_xfer, _ = get_transfer_time_and_fee(hub_lk.get(hubs_seq[i], {}), prev_m, m, self.config)
                t_acc += float(t_xfer)
            t_acc += corr_t.get((hubs_seq[i], hubs_seq[i + 1], m), 6.0)
            arr.append(round(t_acc, 1))
            prev_m = m
        return arr

    def _format_baseline_shipments(self, limit: int = 120) -> list[dict[str, Any]]:
        horizon_h = float(self.config["simulation"]["horizon_days"]) * 24.0
        df = self.shipments_df.copy()
        df["_in_horizon"] = ((df["ready_time_h"] + df["planned_transit_time_h"]) <= (horizon_h - 48.0)).astype(int)
        ordered = df.sort_values(
            by=["_in_horizon", "planned_n_transfers", "planned_n_hops", "planned_total_cost_usd"],
            ascending=[False, False, False, False],
        ).head(limit)
        out: list[dict[str, Any]] = []
        for row in ordered.itertuples(index=False):
            hubs_seq = json.loads(row.planned_path_hubs)
            modes_seq = json.loads(row.planned_path_modes)
            mode_lbl = self._mode_chain_label(modes_seq)
            out.append(
                {
                    "id": str(row.shipment_id),
                    "origin": str(row.origin_hub),
                    "dest": str(row.dest_hub),
                    "status": "Delivered",
                    "plannedMode": mode_lbl,
                    "reroutedMode": mode_lbl,
                    "rerouted": False,
                    "delayH": 0.0,
                    "readyTimeH": round(float(row.ready_time_h), 1),
                    "cost": round(float(row.planned_total_cost_usd), 0),
                    "totalHours": max(1, int(round(float(row.planned_transit_time_h)))),
                    "plannedPath": hubs_seq,
                    "plannedModes": modes_seq,
                    "path": hubs_seq,
                    "hubArrivalHours": self._compute_hub_arrival_hours(hubs_seq, modes_seq),
                    "verifications": {"V1": True, "V2": True, "V3": True, "V4": True, "V5": True, "V6": True},
                }
            )
        return out


app = FastAPI(title="Ariadne Digital Twin API", version="1.1.0")
_store: TwinStore | None = None


def get_store() -> TwinStore:
    global _store
    if _store is None:
        _store = TwinStore(ROOT)
    return _store


static_dir = ROOT / "app" / "static"
if static_dir.is_dir():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    # The revamped dashboard is the primary frontend; index.html is kept as a fallback.
    for name in ("revamped.html", "index.html"):
        candidate = ROOT / "app" / "static" / name
        if candidate.is_file():
            return FileResponse(candidate)
    raise HTTPException(status_code=404, detail="Frontend HTML not found")


@app.get("/api/network")
def api_network() -> dict[str, Any]:
    store = get_store()
    return {
        "hubs": store.hub_records,
        "corridors": store.corridor_records,
        "country_paths": store.country_paths,
    }


@app.get("/api/shipments")
def api_shipments() -> dict[str, Any]:
    store = get_store()
    return {"shipments": store.default_shipments}


@app.get("/api/route")
def api_route(origin: str, dest: str) -> dict[str, Any]:
    """Plan the exact mode-expanded baseline route between any two hubs."""
    store = get_store()
    if origin not in store.hub_by_id or dest not in store.hub_by_id:
        raise HTTPException(status_code=404, detail="Origin or destination hub not found")
    if origin == dest:
        raise HTTPException(status_code=400, detail="Origin and destination must differ")
    planned = plan_route_on_expanded_graph(store.expanded_graph, origin, dest)
    if planned is None or len(planned["hubs"]) < 2:
        raise HTTPException(status_code=404, detail="No multimodal route found between hubs")
    vol_t = 40.0
    tot_usd = round((float(planned["linehaul_cost_per_t"]) + float(planned["transfer_cost_per_t"])) * vol_t, 0)
    return {
        "origin": origin,
        "dest": dest,
        "path": planned["hubs"],
        "modes": planned["modes"],
        "mode": store._mode_chain_label(planned["modes"]),
        "totalHours": max(1, int(round(float(planned["transit_time_h"])))),
        "cost": tot_usd,
        "hubArrivalHours": store._compute_hub_arrival_hours(planned["hubs"], planned["modes"]),
    }


@app.get("/api/shipment/{shipment_id}/track")
def api_shipment_track(shipment_id: str, time_h: float = 48.0) -> dict[str, Any]:
    store = get_store()
    sub = store.shipments_df[store.shipments_df["shipment_id"] == shipment_id]
    if sub.empty:
        raise HTTPException(status_code=404, detail=f"Shipment {shipment_id} not found")
    row = sub.iloc[0]
    hubs_seq = json.loads(row["planned_path_hubs"])
    total_h = max(1.0, float(row["planned_transit_time_h"]))
    frac = max(0.0, min(1.0, float(time_h) / total_h))
    return {
        "shipment_id": shipment_id,
        "origin": str(row["origin_hub"]),
        "dest": str(row["dest_hub"]),
        "path": hubs_seq,
        "time_h": float(time_h),
        "totalHours": int(round(total_h)),
        "progress_frac": round(frac, 4),
    }


@app.post("/api/simulate")
def api_simulate(req: SimulateRequest) -> dict[str, Any]:
    store = get_store()
    t_type = "node" if req.targetType in ("hub", "node") else "edge"
    target_id = req.targetId

    if t_type == "node":
        if target_id not in store.hub_by_id:
            target_id = store.hub_records[0]["id"]
        hrec = store.hub_by_id[target_id]
        mode = "maritime" if hrec["type"] == "seaport" else ("air" if hrec["type"] == "airport" else "iww")
        target_label = hrec["name"]
    else:
        if "|" not in target_id:
            target_id = store.corridor_records[0]["id"]
        u, v, mode = parse_edge_key(target_id)
        u_short = store.hub_by_id.get(u, {}).get("short", u)
        v_short = store.hub_by_id.get(v, {}).get("short", v)
        target_label = f"{u_short} -> {v_short} [{mode}]"

    disruption = Disruption(
        disruption_id="LIVE_SIM",
        target_type=t_type,
        target_id=target_id,
        start_time_h=float(req.startTimeH),
        duration_h=float(req.durationH),
        capacity_multiplier=round(float(req.capacityRemainingPct) / 100.0, 4),
        mode=mode,
        cause="interactive_dashboard",
    )

    sim_shipments_df = store.shipments_df
    sim_baseline = store.baseline
    sel_id = (req.selectedShipmentId or "").strip()

    # If the user picked custom Start -> End nodes on the map without a matching
    # pre-generated shipment, synthesize a live CUSTOM_OD shipment so the real
    # cascade, P0/P1/P2 rerouter, and cost engine evaluate THAT exact OD route.
    origin_id = (req.originHub or "").strip()
    dest_id = (req.destHub or "").strip()
    if (
        not sel_id
        and origin_id
        and dest_id
        and origin_id != dest_id
        and origin_id in store.hub_by_id
        and dest_id in store.hub_by_id
    ):
        planned_od = plan_route_on_expanded_graph(store.expanded_graph, origin_id, dest_id)
        if planned_od is not None and len(planned_od["hubs"]) >= 2:
            vol_t = 40.0
            val_per_t = 1500.0
            transit_h = max(1.0, float(planned_od["transit_time_h"]))
            lh_usd = round(float(planned_od["linehaul_cost_per_t"]) * vol_t, 2)
            xf_usd = round(float(planned_od["transfer_cost_per_t"]) * vol_t, 2)
            tot_usd = round(lh_usd + xf_usd, 2)
            # Align custom departure so CUSTOM_OD reaches a disrupted mid-route
            # node/edge right inside [startTimeH, startTimeH + durationH].
            ph = planned_od["hubs"]
            pm = planned_od["modes"]
            hub_arrs = store._compute_hub_arrival_hours(ph, pm)
            t_reach = 0.0
            target_on_path = False
            for i_leg, leg_mode in enumerate(pm):
                u_leg, v_leg = ph[i_leg], ph[i_leg + 1]
                if t_type == "node" and u_leg == target_id:
                    t_reach = hub_arrs[i_leg]
                    target_on_path = True
                    break
                if t_type == "edge":
                    eu, ev, em = parse_edge_key(target_id)
                    if leg_mode == em and {u_leg, v_leg} == {eu, ev}:
                        t_reach = hub_arrs[i_leg]
                        target_on_path = True
                        break
                if t_type == "node" and v_leg == target_id:
                    t_reach = hub_arrs[i_leg + 1]
                    target_on_path = True
                    break
            ready_h = max(0.0, float(req.startTimeH) - t_reach + 1.0)
            # If target is on the custom route later than [startTimeH, startTimeH + durationH]
            # (e.g. user left Start Time at 0h for a target reached at 80h), shift the
            # disruption window to cover the arrival at that target so the injection hits.
            if target_on_path and (ready_h + t_reach >= disruption.end_time_h or ready_h + t_reach < disruption.start_time_h):
                disruption = Disruption(
                    disruption_id=disruption.disruption_id,
                    target_type=disruption.target_type,
                    target_id=disruption.target_id,
                    start_time_h=max(0.0, round(ready_h + t_reach - 1.0, 1)),
                    duration_h=disruption.duration_h,
                    capacity_multiplier=disruption.capacity_multiplier,
                    mode=disruption.mode,
                    cause=disruption.cause,
                )
            custom_row = pd.DataFrame(
                [
                    {
                        "shipment_id": "CUSTOM_OD",
                        "origin_hub": origin_id,
                        "dest_hub": dest_id,
                        "origin_iso3": store.hub_by_id[origin_id]["iso3"],
                        "dest_iso3": store.hub_by_id[dest_id]["iso3"],
                        "ready_time_h": ready_h,
                        "volume_tonnes": vol_t,
                        "value_per_tonne_usd": val_per_t,
                        "shipment_value_usd": vol_t * val_per_t,
                        "planned_path_hubs": json.dumps(planned_od["hubs"]),
                        "planned_path_modes": json.dumps(planned_od["modes"]),
                        "planned_n_hops": len(planned_od["modes"]),
                        "planned_n_transfers": int(planned_od["transfer_count"]),
                        "planned_length_km": round(float(planned_od["total_length_km"]), 2),
                        "planned_transit_time_h": round(transit_h, 4),
                        "deadline_h": round(ready_h + transit_h * 1.25, 4),
                        "planned_linehaul_cost_usd": lh_usd,
                        "planned_transfer_cost_usd": xf_usd,
                        "planned_total_cost_usd": tot_usd,
                    }
                ]
            )
            sim_shipments_df = pd.concat([store.shipments_df, custom_row], ignore_index=True)
            sim_baseline = run_cascade_simulation(
                store.hubs_df, store.corridors_df, sim_shipments_df, store.config, disruptions=[]
            )
            sel_id = "CUSTOM_OD"

    pol_map = compare_policies_on_scenario(
        hubs_df=store.hubs_df,
        corridors_df=store.corridors_df,
        shipments_df=sim_shipments_df,
        disruptions=[disruption],
        config=store.config,
        baseline_result=sim_baseline,
    )

    pol_labels = {
        "P0": "P0 (Do Nothing)",
        "P1": "P1 (Greedy)",
        "P2": "P2 (Capacity-Aware)",
    }
    kpi_rows = []
    comparison_bars = [
        {
            "label": "Expected (Plan)",
            "delayH": 0.0,
            "costUsd": round(store.expected_total_cost_base),
        }
    ]
    for pkey in ("P0", "P1", "P2"):
        m = pol_map[pkey].cascade_result.metrics
        cost_b = round(float(pol_map[pkey].cost_summary["totals_by_tier"]["base"]["total"]))
        delay_h = round(float(m["total_delay_hours"]), 1)
        kpi_rows.append(
            {
                "policy": pol_labels[pkey],
                "late": int(m["late_shipments"]),
                "delay": delay_h,
                "overloads": int(m["overloaded_secondary_edges"]),
                "infeasible": int(m["infeasible_count"]),
                "costBase": cost_b,
            }
        )
        comparison_bars.append(
            {
                "label": f"Actual ({pkey})",
                "delayH": delay_h,
                "costUsd": cost_b,
            }
        )

    sel = pol_map[req.policy]
    tots = sel.cost_summary["totals_by_tier"]
    sav = sel.cost_summary["net_saving_vs_p0"]
    cost_rows = [
        {"label": "Linehaul Freight", "low": round(tots["low"]["linehaul"]), "base": round(tots["base"]["linehaul"]), "high": round(tots["high"]["linehaul"])},
        {"label": "Transfer Handling", "low": round(tots["low"]["transfer_handling"]), "base": round(tots["base"]["transfer_handling"]), "high": round(tots["high"]["transfer_handling"])},
        {"label": "Delay Holding", "low": round(tots["low"]["delay_holding"]), "base": round(tots["base"]["delay_holding"]), "high": round(tots["high"]["delay_holding"])},
        {"label": "Expedite Premium", "low": round(tots["low"]["expedite_premium"]), "base": round(tots["base"]["expedite_premium"]), "high": round(tots["high"]["expedite_premium"])},
        {"label": "SLA Penalty", "low": round(tots["low"]["sla_penalty"]), "base": round(tots["base"]["sla_penalty"]), "high": round(tots["high"]["sla_penalty"])},
        {"label": "Total Scenario Cost", "low": round(tots["low"]["total"]), "base": round(tots["base"]["total"]), "high": round(tots["high"]["total"]), "bold": True},
        {"label": "Net Saving vs. P0", "low": round(sav.get("low", 0.0)), "base": round(sav.get("base", 0.0)), "high": round(sav.get("high", 0.0)), "bold": True},
    ]

    out_by_id = sel.cascade_result.shipment_outcomes_df.set_index("shipment_id").to_dict(orient="index")
    cost_by_id = sel.cost_summary["base_cost_df"].set_index("shipment_id")["total"].to_dict()
    affected_set = set(sel.affected_shipment_ids)

    cand_df = sim_shipments_df.copy()
    cand_df["_is_rerouted"] = cand_df["shipment_id"].isin(sel.route_overrides).astype(int)
    cand_df["_has_hub_detour"] = [
        1
        if (
            str(r.shipment_id) in sel.route_overrides
            and sel.route_overrides[str(r.shipment_id)][0] != json.loads(r.planned_path_hubs)
        )
        else 0
        for r in cand_df.itertuples(index=False)
    ]
    cand_df["_is_aff"] = cand_df["shipment_id"].isin(affected_set).astype(int)
    cand_df["_delay"] = cand_df["shipment_id"].map(
        lambda sid: float(out_by_id[sid]["delay_vs_baseline_h"])
        if np.isfinite(out_by_id[sid]["delay_vs_baseline_h"])
        else 999.0
    )
    # Surface shipments with an actual hub detour FIRST so the map immediately shows original vs new route!
    cand_df = cand_df.sort_values(
        by=["_has_hub_detour", "_is_rerouted", "_is_aff", "_delay", "planned_n_hops"],
        ascending=[False, False, False, False, False],
    )
    ranked_df = cand_df
    cand_df = cand_df.head(80)
    # Always include the caller's selected shipment (or CUSTOM_OD) so the frontend
    # can draw ITS route instead of another shipment's.
    if sel_id and sel_id not in set(cand_df["shipment_id"].astype(str)):
        extra = ranked_df[ranked_df["shipment_id"].astype(str) == sel_id]
        if not extra.empty:
            cand_df = pd.concat([cand_df, extra], ignore_index=True)

    shp_rows: list[dict[str, Any]] = []
    for row in cand_df.itertuples(index=False):
        sid = str(row.shipment_id)
        planned_h = json.loads(row.planned_path_hubs)
        planned_m = json.loads(row.planned_path_modes)
        was_rerouted = sid in sel.route_overrides
        if was_rerouted:
            actual_h, actual_m = sel.route_overrides[sid]
        else:
            actual_h, actual_m = planned_h, planned_m

        out_rec = out_by_id[sid]
        delay_h = float(out_rec["delay_vs_baseline_h"]) if np.isfinite(out_rec["delay_vs_baseline_h"]) else 0.0
        verif = sel.verifications.get(sid)
        checks = verif.checks if verif is not None else {"V1": True, "V2": True, "V3": True, "V4": True, "V5": not bool(out_rec["is_late"]), "V6": True}

        shp_rows.append(
            {
                "id": sid,
                "origin": str(row.origin_hub),
                "dest": str(row.dest_hub),
                "status": str(out_rec["status"]).capitalize(),
                "plannedMode": store._mode_chain_label(planned_m),
                "reroutedMode": store._mode_chain_label(actual_m),
                "rerouted": bool(was_rerouted and (actual_h != planned_h or actual_m != planned_m)),
                "delayH": round(delay_h, 1),
                "readyTimeH": round(float(row.ready_time_h), 1),
                "plannedCost": round(float(row.planned_total_cost_usd), 0),
                "plannedTotalHours": max(1, int(round(float(row.planned_transit_time_h)))),
                "cost": round(float(cost_by_id.get(sid, row.planned_total_cost_usd)), 0),
                "totalHours": max(1, int(round(float(row.planned_transit_time_h) + delay_h))),
                "plannedPath": planned_h,
                "path": actual_h,
                "verifications": checks,
            }
        )

    # Build per-policy route breakdown (planned, P0, P1, P2) for the selected shipment
    selected_routes: dict[str, Any] | None = None
    selected_affected = False
    if sel_id:
        sel_match = sim_shipments_df[sim_shipments_df["shipment_id"].astype(str) == sel_id]
        if not sel_match.empty:
            srow = sel_match.iloc[0]
            planned_h = json.loads(srow["planned_path_hubs"])
            planned_m = json.loads(srow["planned_path_modes"])
            base_transit = float(srow["planned_transit_time_h"])
            base_cost = round(float(srow["planned_total_cost_usd"]), 0)
            selected_routes = {
                "shipmentId": sel_id,
                "planned": {
                    "path": planned_h,
                    "modes": planned_m,
                    "hubArrivalHours": store._compute_hub_arrival_hours(planned_h, planned_m),
                    "cost": base_cost,
                    "timeH": max(1, int(round(base_transit))),
                    "delayH": 0.0,
                    "mode": store._mode_chain_label(planned_m),
                    "rerouted": False,
                },
            }
            for idx_p, pkey in enumerate(("P0", "P1", "P2")):
                pres = pol_map[pkey]
                p_out_df = pres.cascade_result.shipment_outcomes_df
                p_out_row = p_out_df[p_out_df["shipment_id"].astype(str) == sel_id].iloc[0]
                p_cost_df = pres.cost_summary["base_cost_df"]
                p_cost_rows = p_cost_df[p_cost_df["shipment_id"].astype(str) == sel_id]
                p_cost = round(float(p_cost_rows.iloc[0]["total"]), 0) if not p_cost_rows.empty else base_cost
                was_rr = sel_id in pres.route_overrides
                act_h, act_m = pres.route_overrides[sel_id] if was_rr else (planned_h, planned_m)
                p_delay = (
                    float(p_out_row["delay_vs_baseline_h"])
                    if np.isfinite(p_out_row["delay_vs_baseline_h"])
                    else float(req.durationH)
                )
                if sel_id in pres.affected_shipment_ids:
                    selected_affected = True
                selected_routes[pkey] = {
                    "path": act_h,
                    "cost": p_cost,
                    "timeH": max(1, int(round(base_transit + max(0.0, p_delay)))),
                    "delayH": round(max(0.0, p_delay), 1),
                    "mode": store._mode_chain_label(act_m),
                    "rerouted": bool(was_rr and (act_h != planned_h or act_m != planned_m)),
                    "status": str(p_out_row["status"]).capitalize(),
                    "kpi": kpi_rows[idx_p],
                }

    return {
        "targetLabel": target_label,
        "policy": req.policy,
        "affectedCount": len(affected_set),
        "selectedShipmentId": sel_id or None,
        "selectedAffected": selected_affected,
        "selectedRoutes": selected_routes,
        "kpi": kpi_rows,
        "costs": cost_rows,
        "comparisonBars": comparison_bars,
        "shipments": shp_rows,
    }


@app.get("/api/phase4/backtest")
def api_phase4_backtest() -> dict[str, Any]:
    """Return strictly 15 backtest rows: top 5 impactful scenarios x 3 policies (5 each for P0, P1, P2)."""
    store = get_store()
    df = store.backtest_df
    if df.empty:
        return {"scenarios": [], "byScenario": [], "summary": store.study_summary}

    # Pick the top 5 scenarios by P0 delay hours (most meaningful scenarios to compare P0 vs P1 vs P2)
    p0_ranked = (
        df[df["policy"] == "P0"]
        .sort_values(by=["total_delay_hours", "affected"], ascending=[False, False])
        .head(5)["scenario_id"]
        .tolist()
    )
    sub = df[df["scenario_id"].isin(p0_ranked)].copy()

    rows_15: list[dict[str, Any]] = []
    by_scenario: list[dict[str, Any]] = []

    for sid in p0_ranked:
        grp = sub[sub["scenario_id"] == sid]
        by_pol = grp.set_index("policy").to_dict(orient="index")
        p0 = by_pol.get("P0", {})
        p1 = by_pol.get("P1", {})
        p2 = by_pol.get("P2", {})

        short_id = str(sid).replace("SCRIPT_", "").replace("_", " ").title()[:22]
        by_scenario.append(
            {
                "id": str(sid),
                "shortLabel": short_id,
                "p0Delay": round(float(p0.get("total_delay_hours", 0.0)), 1),
                "p1Delay": round(float(p1.get("total_delay_hours", 0.0)), 1),
                "p2Delay": round(float(p2.get("total_delay_hours", 0.0)), 1),
                "p0Cost": round(float(p0.get("cost_base_usd", 0.0)), 0),
                "p1Cost": round(float(p1.get("cost_base_usd", 0.0)), 0),
                "p2Cost": round(float(p2.get("cost_base_usd", 0.0)), 0),
                "p1Saving": round(float(p1.get("saving_vs_p0_base_usd", 0.0)), 0),
                "p2Saving": round(float(p2.get("saving_vs_p0_base_usd", 0.0)), 0),
            }
        )

        for pol in ("P0", "P1", "P2"):
            rec = by_pol.get(pol)
            if not rec:
                continue
            suite_lbl = "Scripted" if str(rec.get("suite")) == "scripted" else "Random ML-1"
            mode_raw = str(rec.get("mode", "maritime"))
            mode_lbl = "IWW" if mode_raw.lower() == "iww" else mode_raw.capitalize()
            rows_15.append(
                {
                    "id": str(sid),
                    "suite": suite_lbl,
                    "mode": mode_lbl,
                    "target": str(rec.get("target_id", "")),
                    "dur": int(round(float(rec.get("duration_h", 0)))),
                    "policy": pol,
                    "affected": int(rec.get("affected", 0)),
                    "rerouted": int(rec.get("rerouted", 0)),
                    "infeasible": int(rec.get("infeasible", 0)),
                    "late": int(rec.get("late_shipments", 0)),
                    "delay": round(float(rec.get("total_delay_hours", 0.0)), 1),
                    "overloads": int(rec.get("overloaded_secondary_edges", 0)),
                    "costBase": round(float(rec.get("cost_base_usd", 0.0)), 0),
                    "savingBase": round(float(rec.get("saving_vs_p0_base_usd", 0.0)), 0),
                }
            )

    return {"scenarios": rows_15, "byScenario": by_scenario, "summary": store.study_summary}


@app.get("/api/phase4/bottlenecks")
def api_phase4_bottlenecks() -> dict[str, Any]:
    """Return strictly Top 10 network bottlenecks (48h full closure, P0 vs P2)."""
    store = get_store()
    df = store.bottlenecks_df.head(10)
    if df.empty:
        return {"bottlenecks": []}

    rows = []
    for rank, row in enumerate(df.itertuples(index=False), start=1):
        el_type = "Hub" if str(row.element_type) == "node" else "Corridor"
        rows.append(
            {
                "rank": rank,
                "type": el_type,
                "targetId": str(row.target_id),
                "name": str(row.label),
                "mode": str(row.mode_or_type),
                "shipments": int(row.baseline_shipments_touching),
                "p0Delay": round(float(row.p0_delay_hours), 1),
                "p2Delay": round(float(row.p2_residual_delay_hours), 1),
                "reduction": round(float(row.p2_delay_reduction_pct), 1),
                "infeasible": int(row.p2_infeasible),
            }
        )
    return {"bottlenecks": rows}


@app.get("/api/phase4/sensitivity")
def api_phase4_sensitivity() -> dict[str, Any]:
    store = get_store()
    df = store.sensitivity_df
    if df.empty:
        return {"sensitivity": []}

    rows = []
    for pt, grp in df.groupby("sweep_point", sort=False):
        by_pol = grp.set_index("policy").to_dict(orient="index")
        p1 = by_pol.get("P1", {})
        p2 = by_pol.get("P2", {})
        rows.append(
            {
                "point": str(pt),
                "p1Overloads": int(p1.get("overloaded_secondary_edges", 0)),
                "p2Overloads": int(p2.get("overloaded_secondary_edges", 0)),
                "p1Delay": round(float(p1.get("total_delay_hours", 0.0)), 2),
                "p2Delay": round(float(p2.get("total_delay_hours", 0.0)), 2),
            }
        )
    return {"sensitivity": rows}


@app.get("/api/config")
def api_config() -> dict[str, Any]:
    store = get_store()
    cfg = store.config
    sp = cfg["speeds_kmh"]
    lh = cfg["linehaul_cost_usd_per_tkm"]
    bpr = cfg["congestion_bpr"]
    cap = cfg["capacity"]
    sim = cfg["simulation"]

    rows = [
        {"group": "Free-Flow Speeds", "param": "road_by_highway_class / modes", "value": f"Road 80->25, Rail {sp['rail']['default_kmh']}, Sea {sp['maritime']['default_kmh']}, IWW {sp['iww']['default_kmh']}, Air {sp['air']['default_kmh']} km/h", "provenance": "Cited"},
        {"group": "Linehaul Freight Costs", "param": "USD / tonne-km (low/base/high)", "value": f"Sea {lh['maritime']['base']}, IWW {lh['iww']['base']}, Rail {lh['rail']['base']}, Road {lh['road']['base']}, Air {lh['air']['base']}", "provenance": "Cited Range"},
        {"group": "Seaport Turnaround", "param": "time_container_h + median fill", "value": f"AfTS-Db v3 (~69% populated); fallback {cfg['transfers']['seaport_time_h']['missing_fill_fallback_h']} h", "provenance": "Dataset + Assumed"},
        {"group": "Capacity Calibration", "param": "target_baseline_utilization", "value": f"{cap['target_baseline_utilization_base']*100:.0f}% base; sweep {cap['sensitivity_multipliers']['low']}x / {cap['sensitivity_multipliers']['base']}x / {cap['sensitivity_multipliers']['high']}x", "provenance": "Assumed"},
        {"group": "BPR Congestion", "param": "alpha / beta", "value": f"alpha={bpr['alpha']['base']} ({bpr['alpha']['low']}-{bpr['alpha']['high']}), beta={bpr['beta']['base']} ({bpr['beta']['low']}-{bpr['beta']['high']})", "provenance": "Cited (BPR)"},
        {"group": "Simulation Scale", "param": "seed / step / horizon / shipments", "value": f"seed={cfg['meta']['seed']}, dt={sim['step_hours']}h, {sim['horizon_days']}d, {sim['num_shipments']} shipments", "provenance": "Frozen"},
    ]
    return {"frozen_config": rows, "raw_config": cfg}
