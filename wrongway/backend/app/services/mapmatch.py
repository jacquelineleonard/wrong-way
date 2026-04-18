"""
Map matching + per-frame wrong-way check.

We use a simple nearest-edge snap (fine for urban demos where edges are
dense). For each frame we produce a DetectionFrame with:
- the matched edge's legal bearing
- heading delta (0..180)
- a `suspicious` flag that is True only if:
    * edge is one-way
    * edge is NOT a roundabout
    * vehicle speed >= MIN_SPEED_MPS
    * heading delta > HEADING_DELTA_THRESHOLD_DEG
"""
from __future__ import annotations

from typing import List

from app.core import config
from app.core.geometry import angle_delta_deg
from app.models.schemas import DetectionFrame, Trace
from app.services.graph_loader import RoadGraph


def match_and_flag(trace: Trace, rg: RoadGraph) -> List[DetectionFrame]:
    frames: List[DetectionFrame] = []
    for p in trace.points:
        edge = rg.nearest_edge(p.lat, p.lon, config.MAX_SNAP_DISTANCE_M)
        frame = DetectionFrame(
            vehicle_id=p.vehicle_id,
            timestamp=p.timestamp,
            lat=p.lat,
            lon=p.lon,
            heading=p.heading or 0.0,
            speed=p.speed or 0.0,
        )
        if edge is None:
            frames.append(frame)
            continue

        frame.edge_u = edge["u"]
        frame.edge_v = edge["v"]
        frame.edge_bearing = edge["bearing"]
        frame.is_oneway = edge["oneway"]
        frame.is_roundabout = edge["is_roundabout"]
        frame.heading_delta = angle_delta_deg(frame.heading, edge["bearing"])

        if (
            frame.is_oneway
            and not frame.is_roundabout
            and frame.speed >= config.MIN_SPEED_MPS
            and frame.heading_delta is not None
            and frame.heading_delta > config.HEADING_DELTA_THRESHOLD_DEG
        ):
            frame.suspicious = True

        frames.append(frame)
    return frames
