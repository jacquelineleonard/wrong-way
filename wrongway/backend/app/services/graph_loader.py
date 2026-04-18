"""
Road network loader. Uses OSMnx to pull a drivable graph for the configured
area, caches it as a pickle, and exposes helpers for edge lookups.

Design notes:
- We keep the graph as a projected GeoDataFrame of edges so we can use
  Shapely's spatial index (STRtree) for fast nearest-edge queries.
- We precompute edge bearings in WGS84 because that's what we compare
  against the vehicle heading.
"""
from __future__ import annotations

import pickle
from pathlib import Path
from typing import Optional, Tuple

import networkx as nx
import osmnx as ox
import geopandas as gpd
import pandas as pd
from shapely.geometry import Point
from shapely.strtree import STRtree

from app.core import config
from app.core.geometry import bearing_deg


class RoadGraph:
    """Wraps an OSMnx MultiDiGraph plus an edges GeoDataFrame with bearings."""

    def __init__(self, G: nx.MultiDiGraph):
        self.G = G
        # edges GeoDataFrame in WGS84 (lat/lon)
        self.edges = ox.graph_to_gdfs(G, nodes=False, edges=True).reset_index()
        # A projected copy for metric distance calculations
        self.edges_proj = self.edges.to_crs(epsg=3857)
        self._annotate_edges()
        self._build_spatial_index()

    def _annotate_edges(self):
        """Add bearing, oneway bool, roundabout bool to each edge."""
        bearings = []
        oneway_flags = []
        roundabouts = []

        for _, row in self.edges.iterrows():
            geom = row.geometry
            # Edge bearing = bearing from first to last coord of the LineString
            if geom is None or geom.is_empty:
                bearings.append(0.0)
            else:
                coords = list(geom.coords)
                x1, y1 = coords[0]
                x2, y2 = coords[-1]
                # coords are (lon, lat)
                bearings.append(bearing_deg(y1, x1, y2, x2))

            # oneway attribute from OSM
            ow = row.get("oneway", False)
            if isinstance(ow, list):
                ow = any(bool(x) for x in ow)
            oneway_flags.append(bool(ow))

            # roundabout: junction=roundabout OR junction=circular
            junction = row.get("junction", None)
            if isinstance(junction, list):
                junction = junction[0] if junction else None
            roundabouts.append(junction in ("roundabout", "circular"))

        self.edges["bearing"] = bearings
        self.edges["oneway_flag"] = oneway_flags
        self.edges["is_roundabout"] = roundabouts
        self.edges_proj["bearing"] = bearings
        self.edges_proj["oneway_flag"] = oneway_flags
        self.edges_proj["is_roundabout"] = roundabouts

    def _build_spatial_index(self):
        """STRtree for fast nearest-edge lookup in projected meters."""
        self._geoms = list(self.edges_proj.geometry)
        self._tree = STRtree(self._geoms)

    def nearest_edge(self, lat: float, lon: float, max_dist_m: float) -> Optional[dict]:
        """Return the nearest edge row dict, or None if beyond max_dist_m."""
        # Project the query point to EPSG:3857
        gser = pd.Series([Point(lon, lat)])
        proj_pt = (
            __import__("geopandas").GeoSeries(gser, crs="EPSG:4326")
            .to_crs(epsg=3857)
            .iloc[0]
        )

        # Query STRtree – Shapely 2 returns indices
        idxs = self._tree.query(proj_pt.buffer(max_dist_m))
        if len(idxs) == 0:
            return None

        best_i = None
        best_d = float("inf")
        for i in idxs:
            d = self._geoms[int(i)].distance(proj_pt)
            if d < best_d:
                best_d = d
                best_i = int(i)

        if best_i is None or best_d > max_dist_m:
            return None

        row = self.edges.iloc[best_i]
        return {
            "u": int(row["u"]),
            "v": int(row["v"]),
            "bearing": float(row["bearing"]),
            "oneway": bool(row["oneway_flag"]),
            "is_roundabout": bool(row["is_roundabout"]),
            "distance_m": float(best_d),
        }


def _cache_path(place: str) -> Path:
    safe = place.replace(",", "_").replace(" ", "_")
    return config.CACHE_DIR / f"graph_{safe}.pkl"


def load_graph(place: str = config.DEFAULT_PLACE) -> RoadGraph:
    """Load graph from cache, or download and cache it."""
    path = _cache_path(place)
    if path.exists():
        with open(path, "rb") as f:
            G = pickle.load(f)
        return RoadGraph(G)

    print(f"[graph] downloading OSM drive network for: {place}")
    G = ox.graph_from_place(place, network_type=config.DEFAULT_NETWORK_TYPE, simplify=True)
    with open(path, "wb") as f:
        pickle.dump(G, f)
    return RoadGraph(G)


def load_graph_bbox(north: float, south: float, east: float, west: float) -> RoadGraph:
    """Alternative: build graph from a bounding box."""
    key = f"bbox_{north:.4f}_{south:.4f}_{east:.4f}_{west:.4f}"
    path = config.CACHE_DIR / f"graph_{key}.pkl"
    if path.exists():
        with open(path, "rb") as f:
            G = pickle.load(f)
        return RoadGraph(G)

    G = ox.graph_from_bbox(north, south, east, west, network_type="drive", simplify=True)
    with open(path, "wb") as f:
        pickle.dump(G, f)
    return RoadGraph(G)


def edges_as_geojson(rg: RoadGraph) -> dict:
    """Export edges to GeoJSON for the frontend map layer."""
    features = []
    for _, row in rg.edges.iterrows():
        if row.geometry is None or row.geometry.is_empty:
            continue
        features.append({
            "type": "Feature",
            "geometry": row.geometry.__geo_interface__,
            "properties": {
                "u": int(row["u"]),
                "v": int(row["v"]),
                "bearing": float(row["bearing"]),
                "oneway": bool(row["oneway_flag"]),
                "is_roundabout": bool(row["is_roundabout"]),
                "name": str(row.get("name", "") or ""),
            },
        })
    return {"type": "FeatureCollection", "features": features}
