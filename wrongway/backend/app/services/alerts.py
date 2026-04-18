"""
Context-aware alert builder.

Takes the per-vehicle DetectionFrame streams and produces AlertEvents with
one of three severities:

  - normal                  : no alert
  - contextual_diversion    : wrong-way behavior explained by construction
                              zone, multi-vehicle pattern, or short U-turn
  - dangerous_wrong_way     : sustained opposite-direction motion with no
                              plausible context

Suppression order (first match wins after the main grouping step):
  1. Low-speed frames already filtered out in mapmatch (speed gate).
  2. U-turn  : episode shorter than UTURN_MAX_DURATION_S AND shorter than
               UTURN_MAX_DISTANCE_M along-track.
  3. Construction: >= 50% of episode frames fall inside a construction
                   geofence.
  4. Cluster diversion: >= DIVERSION_MIN_VEHICLES distinct vehicles have
                        overlapping opposite-direction episodes on the same
                        (u,v) edge within DIVERSION_TIME_WINDOW_S.
  5. Otherwise -> dangerous_wrong_way.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Dict, List, Tuple

from app.core import config
from app.core.geometry import haversine_m
from app.models.schemas import AlertEvent, DetectionFrame
from app.services.geofence import ConstructionZones


# ---- Types ----
Episode = Tuple[str, int, int]  # (vehicle_id, start_idx, end_idx)  indices into that vehicle's frame list


def _find_episodes(frames: List[DetectionFrame]) -> List[Tuple[int, int]]:
    """Collapse suspicious frames into (start, end) index runs, requiring
    MIN_CONSECUTIVE_FRAMES to count."""
    runs: List[Tuple[int, int]] = []
    i = 0
    n = len(frames)
    while i < n:
        if frames[i].suspicious:
            j = i
            while j < n and frames[j].suspicious:
                j += 1
            length = j - i
            if length >= config.MIN_CONSECUTIVE_FRAMES:
                runs.append((i, j - 1))
            i = j
        else:
            i += 1
    return runs


def _episode_distance_m(frames: List[DetectionFrame], s: int, e: int) -> float:
    d = 0.0
    for k in range(s, e):
        d += haversine_m(frames[k].lat, frames[k].lon, frames[k + 1].lat, frames[k + 1].lon)
    return d


def _episode_duration_s(frames: List[DetectionFrame], s: int, e: int) -> float:
    return frames[e].timestamp - frames[s].timestamp


def _episode_edge(frames: List[DetectionFrame], s: int, e: int) -> Tuple[int, int]:
    """Majority edge (u, v) over the episode."""
    counts: Dict[Tuple[int, int], int] = defaultdict(int)
    for k in range(s, e + 1):
        f = frames[k]
        if f.edge_u is not None and f.edge_v is not None:
            counts[(f.edge_u, f.edge_v)] += 1
    if not counts:
        return (-1, -1)
    return max(counts.items(), key=lambda kv: kv[1])[0]


def _episode_construction_ratio(frames: List[DetectionFrame], s: int, e: int) -> float:
    total = e - s + 1
    if total == 0:
        return 0.0
    hits = sum(1 for k in range(s, e + 1) if frames[k].in_construction)
    return hits / total


def build_alerts(
    per_vehicle_frames: Dict[str, List[DetectionFrame]],
    zones: ConstructionZones,
) -> List[AlertEvent]:
    # 1. Annotate in-construction per frame (once, so the frontend also gets it)
    for vid, frames in per_vehicle_frames.items():
        for f in frames:
            f.in_construction = zones.contains(f.lat, f.lon)

    # 2. Find episodes per vehicle
    all_episodes: List[Tuple[str, int, int]] = []
    for vid, frames in per_vehicle_frames.items():
        for s, e in _find_episodes(frames):
            all_episodes.append((vid, s, e))

    # 3. Pre-compute episode metadata for clustering
    meta = {}
    for vid, s, e in all_episodes:
        frames = per_vehicle_frames[vid]
        meta[(vid, s, e)] = {
            "edge": _episode_edge(frames, s, e),
            "start_ts": frames[s].timestamp,
            "end_ts": frames[e].timestamp,
            "distance": _episode_distance_m(frames, s, e),
            "duration": _episode_duration_s(frames, s, e),
            "construction_ratio": _episode_construction_ratio(frames, s, e),
        }

    # 4. Cluster-diversion lookup: for each edge, how many distinct vehicles
    #    have an overlapping episode within DIVERSION_TIME_WINDOW_S?
    def cluster_size(ep_key) -> int:
        m0 = meta[ep_key]
        edge0 = m0["edge"]
        if edge0 == (-1, -1):
            return 1
        vehicles = set()
        for k, m in meta.items():
            if m["edge"] != edge0:
                continue
            # temporal overlap OR within window
            if (
                m["end_ts"] >= m0["start_ts"] - config.DIVERSION_TIME_WINDOW_S
                and m["start_ts"] <= m0["end_ts"] + config.DIVERSION_TIME_WINDOW_S
            ):
                vehicles.add(k[0])
        return len(vehicles)

    # 5. Classify each episode
    alerts: List[AlertEvent] = []
    for ep_key in all_episodes:
        vid, s, e = ep_key
        frames = per_vehicle_frames[vid]
        m = meta[ep_key]

        mid = (s + e) // 2
        mid_lat = frames[mid].lat
        mid_lon = frames[mid].lon

        # -- U-turn suppression (short + short)
        if m["duration"] <= config.UTURN_MAX_DURATION_S and m["distance"] <= config.UTURN_MAX_DISTANCE_M:
            # Short opposite motion = almost certainly a U-turn or GPS glitch.
            # We don't emit an alert at all — it's noise.
            continue

        # -- Construction suppression
        if m["construction_ratio"] >= 0.5:
            alerts.append(AlertEvent(
                alert_id=str(uuid.uuid4())[:8],
                vehicle_id=vid,
                severity=config.SEVERITY_CONTEXTUAL,
                start_ts=m["start_ts"],
                end_ts=m["end_ts"],
                lat=mid_lat,
                lon=mid_lon,
                reason="Inside construction / diversion zone",
                frame_count=e - s + 1,
            ))
            continue

        # -- Cluster suppression
        if cluster_size(ep_key) >= config.DIVERSION_MIN_VEHICLES:
            alerts.append(AlertEvent(
                alert_id=str(uuid.uuid4())[:8],
                vehicle_id=vid,
                severity=config.SEVERITY_CONTEXTUAL,
                start_ts=m["start_ts"],
                end_ts=m["end_ts"],
                lat=mid_lat,
                lon=mid_lon,
                reason=f"Shared pattern: {cluster_size(ep_key)} vehicles same edge",
                frame_count=e - s + 1,
            ))
            continue

        # -- Otherwise DANGEROUS
        alerts.append(AlertEvent(
            alert_id=str(uuid.uuid4())[:8],
            vehicle_id=vid,
            severity=config.SEVERITY_DANGEROUS,
            start_ts=m["start_ts"],
            end_ts=m["end_ts"],
            lat=mid_lat,
            lon=mid_lon,
            reason=f"Sustained wrong-way on one-way road ({e - s + 1} frames, {m['distance']:.0f} m)",
            frame_count=e - s + 1,
        ))

    return alerts
