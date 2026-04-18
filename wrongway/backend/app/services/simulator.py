"""
Synthetic GPS trace generator.

We pick real oneway edges from the loaded OSM graph and emit:
  - normal                : vehicle moves WITH the legal bearing
  - wrong_way             : vehicle moves AGAINST the legal bearing, long distance
  - uturn                 : vehicle moves against for ~2-3s then flips back
  - construction_diversion: wrong-way traversal whose points sit inside a
                            construction polygon
  - cluster_diversion     : several vehicles all going wrong-way on the SAME
                            edge within a short time window (simulates an
                            official diversion)

Each scenario writes points into the unified GPSPoint schema.
"""
from __future__ import annotations

import math
import random
import time
from typing import List, Optional, Tuple

import pandas as pd

from app.core import config
from app.core.geometry import bearing_deg, destination_point, haversine_m
from app.models.schemas import GPSPoint, Trace
from app.services.graph_loader import RoadGraph


def _pick_oneway_edge(
    rg: RoadGraph,
    rng: random.Random,
    inside_polygons: Optional[list] = None,
    min_length_m: float = 40.0,
) -> Optional[Tuple[float, float, float, float, float]]:
    """Return (lat1, lon1, lat2, lon2, bearing) of a random one-way edge,
    optionally filtered to those that pass through a given polygon list."""
    oneway_edges = rg.edges[(rg.edges["oneway_flag"]) & (~rg.edges["is_roundabout"])]
    if oneway_edges.empty:
        return None

    tries = 0
    while tries < 200:
        tries += 1
        row = oneway_edges.sample(1, random_state=rng.randint(0, 1_000_000)).iloc[0]
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        coords = list(geom.coords)
        if len(coords) < 2:
            continue
        lon1, lat1 = coords[0]
        lon2, lat2 = coords[-1]
        if haversine_m(lat1, lon1, lat2, lon2) < min_length_m:
            continue

        if inside_polygons:
            # require midpoint to fall inside one of the polygons
            from shapely.geometry import Point
            mid_lon = (lon1 + lon2) / 2
            mid_lat = (lat1 + lat2) / 2
            mp = Point(mid_lon, mid_lat)
            if not any(poly.contains(mp) for poly in inside_polygons):
                continue

        return lat1, lon1, lat2, lon2, bearing_deg(lat1, lon1, lat2, lon2)
    return None


def _emit_straight(
    vehicle_id: str,
    start_lat: float,
    start_lon: float,
    bearing: float,
    speed_mps: float,
    duration_s: float,
    t0: float,
    jitter_m: float = 0.8,
    rng: Optional[random.Random] = None,
) -> List[GPSPoint]:
    rng = rng or random.Random()
    pts: List[GPSPoint] = []
    n = int(duration_s / config.SIM_TIMESTEP_S)
    lat, lon = start_lat, start_lon
    for i in range(n):
        lat, lon = destination_point(lat, lon, bearing, speed_mps * config.SIM_TIMESTEP_S)
        # light gaussian jitter in meters, converted using crude degrees-per-meter
        jlat = rng.gauss(0, jitter_m) / 111_000.0
        jlon = rng.gauss(0, jitter_m) / (111_000.0 * max(0.1, abs(math.cos(math.radians(lat)))))
        pts.append(GPSPoint(
            vehicle_id=vehicle_id,
            timestamp=t0 + i * config.SIM_TIMESTEP_S,
            lat=lat + jlat,
            lon=lon + jlon,
            heading=bearing,
            speed=speed_mps,
        ))
    return pts


def simulate(
    rg: RoadGraph,
    scenarios: List[str],
    seed: int = 42,
    construction_polygons: Optional[list] = None,
) -> List[Trace]:
    rng = random.Random(seed)
    t0 = time.time()
    traces: List[Trace] = []

    for scenario in scenarios:
        if scenario == "normal":
            for k in range(3):
                edge = _pick_oneway_edge(rg, rng)
                if not edge:
                    continue
                lat1, lon1, lat2, lon2, brg = edge
                pts = _emit_straight(
                    vehicle_id=f"NORM-{k+1}",
                    start_lat=lat1, start_lon=lon1,
                    bearing=brg,
                    speed_mps=config.SIM_DEFAULT_SPEED_MPS,
                    duration_s=20.0,
                    t0=t0,
                    rng=rng,
                )
                traces.append(Trace(vehicle_id=f"NORM-{k+1}", points=pts))

        elif scenario == "wrong_way":
            edge = _pick_oneway_edge(rg, rng, min_length_m=80.0)
            if edge:
                lat1, lon1, lat2, lon2, brg = edge
                # Start near the END, drive BACKWARDS (legal bearing + 180)
                reverse = (brg + 180.0) % 360.0
                pts = _emit_straight(
                    vehicle_id="WRONG-1",
                    start_lat=lat2, start_lon=lon2,
                    bearing=reverse,
                    speed_mps=config.SIM_DEFAULT_SPEED_MPS,
                    duration_s=18.0,
                    t0=t0,
                    rng=rng,
                )
                traces.append(Trace(vehicle_id="WRONG-1", points=pts))

        elif scenario == "uturn":
            edge = _pick_oneway_edge(rg, rng, min_length_m=60.0)
            if edge:
                lat1, lon1, lat2, lon2, brg = edge
                reverse = (brg + 180.0) % 360.0
                # Go correct direction for a bit
                fwd = _emit_straight(
                    vehicle_id="UTURN-1",
                    start_lat=lat1, start_lon=lon1,
                    bearing=brg, speed_mps=9.0, duration_s=8.0, t0=t0, rng=rng,
                )
                # Flip direction briefly (this is the "suspicious" chunk we must suppress)
                last = fwd[-1]
                back = _emit_straight(
                    vehicle_id="UTURN-1",
                    start_lat=last.lat, start_lon=last.lon,
                    bearing=reverse, speed_mps=4.0, duration_s=4.0,  # only 4s
                    t0=last.timestamp + 1, rng=rng,
                )
                traces.append(Trace(vehicle_id="UTURN-1", points=fwd + back))

        elif scenario == "construction_diversion":
            # Require construction polygons to contain at least one oneway edge
            if not construction_polygons:
                continue
            edge = _pick_oneway_edge(rg, rng, inside_polygons=construction_polygons, min_length_m=40.0)
            if edge:
                lat1, lon1, lat2, lon2, brg = edge
                reverse = (brg + 180.0) % 360.0
                pts = _emit_straight(
                    vehicle_id="CONSTR-1",
                    start_lat=lat2, start_lon=lon2,
                    bearing=reverse, speed_mps=7.0, duration_s=14.0, t0=t0, rng=rng,
                )
                traces.append(Trace(vehicle_id="CONSTR-1", points=pts))

        elif scenario == "cluster_diversion":
            # Pick one oneway edge and send N vehicles down it backwards
            edge = _pick_oneway_edge(rg, rng, min_length_m=60.0)
            if edge:
                lat1, lon1, lat2, lon2, brg = edge
                reverse = (brg + 180.0) % 360.0
                for k in range(config.DIVERSION_MIN_VEHICLES + 1):
                    pts = _emit_straight(
                        vehicle_id=f"CLUST-{k+1}",
                        start_lat=lat2, start_lon=lon2,
                        bearing=reverse, speed_mps=8.0, duration_s=14.0,
                        t0=t0 + k * 3.0,  # staggered within window
                        rng=rng,
                    )
                    traces.append(Trace(vehicle_id=f"CLUST-{k+1}", points=pts))

    return traces


# ---- CSV / GPX / GeoJSON upload helpers ----

def trace_from_csv(df: pd.DataFrame) -> List[Trace]:
    """Expected columns: vehicle_id, timestamp, lat, lon (heading, speed optional)."""
    required = {"vehicle_id", "timestamp", "lat", "lon"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV missing columns: {missing}")

    traces = []
    for vid, g in df.groupby("vehicle_id"):
        g = g.sort_values("timestamp")
        pts = [
            GPSPoint(
                vehicle_id=str(vid),
                timestamp=float(r["timestamp"]),
                lat=float(r["lat"]),
                lon=float(r["lon"]),
                heading=float(r["heading"]) if "heading" in r and pd.notna(r.get("heading")) else None,
                speed=float(r["speed"]) if "speed" in r and pd.notna(r.get("speed")) else None,
            )
            for _, r in g.iterrows()
        ]
        traces.append(Trace(vehicle_id=str(vid), points=pts))
    return traces


def trace_from_gpx(gpx_text: str) -> List[Trace]:
    import gpxpy
    gpx = gpxpy.parse(gpx_text)
    traces = []
    for i, track in enumerate(gpx.tracks):
        pts = []
        vid = track.name or f"GPX-{i+1}"
        for seg in track.segments:
            for p in seg.points:
                ts = p.time.timestamp() if p.time else 0.0
                pts.append(GPSPoint(
                    vehicle_id=vid, timestamp=ts,
                    lat=p.latitude, lon=p.longitude,
                    heading=None, speed=None,
                ))
        if pts:
            traces.append(Trace(vehicle_id=vid, points=pts))
    return traces
