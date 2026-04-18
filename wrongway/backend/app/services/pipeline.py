"""
End-to-end pipeline wrapper: traces -> preprocess -> mapmatch -> alerts.
"""
from __future__ import annotations

from typing import Dict, List

from app.models.schemas import AlertEvent, DetectionFrame, DetectionResult, Trace
from app.services.alerts import build_alerts
from app.services.geofence import ConstructionZones
from app.services.graph_loader import RoadGraph
from app.services.mapmatch import match_and_flag
from app.services.preprocess import preprocess_trace


def run_pipeline(traces: List[Trace], rg: RoadGraph, zones: ConstructionZones) -> DetectionResult:
    processed_traces: List[Trace] = []
    per_vehicle: Dict[str, List[DetectionFrame]] = {}

    for trace in traces:
        pp = preprocess_trace(trace)
        processed_traces.append(pp)
        per_vehicle[pp.vehicle_id] = match_and_flag(pp, rg)

    alerts: List[AlertEvent] = build_alerts(per_vehicle, zones)

    # Flatten frames for easy serialization to the frontend
    all_frames: List[DetectionFrame] = []
    for frames in per_vehicle.values():
        all_frames.extend(frames)

    stats = {
        "vehicles": len(processed_traces),
        "frames": len(all_frames),
        "alerts_total": len(alerts),
        "alerts_dangerous": sum(1 for a in alerts if a.severity == "dangerous_wrong_way"),
        "alerts_contextual": sum(1 for a in alerts if a.severity == "contextual_diversion"),
    }

    return DetectionResult(
        traces=processed_traces,
        frames=all_frames,
        alerts=alerts,
        stats=stats,
    )
