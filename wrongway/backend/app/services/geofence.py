"""
Construction / diversion geofence service.

Loads a GeoJSON of polygons (WGS84), projects them to meters, and offers a
fast `contains(lat, lon)` with a configurable buffer.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

import geopandas as gpd
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

from app.core import config


class ConstructionZones:
    def __init__(self, geojson_path: Optional[Path] = None):
        self.polygons = []
        self._tree: Optional[STRtree] = None
        self._proj_polys = []
        if geojson_path is not None and Path(geojson_path).exists():
            self.load(geojson_path)

    def load(self, geojson_path: Path) -> None:
        with open(geojson_path) as f:
            gj = json.load(f)

        polys = []
        for feat in gj.get("features", []):
            geom = shape(feat["geometry"])
            polys.append(geom)
        self.polygons = polys

        if not polys:
            self._tree = None
            self._proj_polys = []
            return

        # Project to meters for buffered contains
        gdf = gpd.GeoDataFrame(geometry=polys, crs="EPSG:4326").to_crs(3857)
        self._proj_polys = [g.buffer(config.CONSTRUCTION_BUFFER_M) for g in gdf.geometry]
        self._tree = STRtree(self._proj_polys)

    def contains(self, lat: float, lon: float) -> bool:
        if self._tree is None or not self._proj_polys:
            return False
        pt = gpd.GeoSeries([Point(lon, lat)], crs="EPSG:4326").to_crs(3857).iloc[0]
        idxs = self._tree.query(pt)
        for i in idxs:
            if self._proj_polys[int(i)].contains(pt):
                return True
        return False

    def as_geojson(self) -> dict:
        return {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "geometry": g.__geo_interface__, "properties": {}}
                for g in self.polygons
            ],
        }
