"""
Unified schema for GPS traces, frames, and alerts.
"""
from typing import List, Optional, Literal
from pydantic import BaseModel, Field


class GPSPoint(BaseModel):
    vehicle_id: str
    timestamp: float  # unix seconds
    lat: float
    lon: float
    heading: Optional[float] = None  # degrees, 0=N, clockwise
    speed: Optional[float] = None    # m/s


class Trace(BaseModel):
    vehicle_id: str
    points: List[GPSPoint]


class DetectionFrame(BaseModel):
    """A single post-processed GPS frame with detection context."""
    vehicle_id: str
    timestamp: float
    lat: float
    lon: float
    heading: float
    speed: float
    edge_u: Optional[int] = None
    edge_v: Optional[int] = None
    edge_bearing: Optional[float] = None
    is_oneway: bool = False
    is_roundabout: bool = False
    heading_delta: Optional[float] = None
    suspicious: bool = False
    in_construction: bool = False


class AlertEvent(BaseModel):
    alert_id: str
    vehicle_id: str
    severity: Literal["normal", "contextual_diversion", "dangerous_wrong_way"]
    start_ts: float
    end_ts: float
    lat: float
    lon: float
    reason: str
    frame_count: int


class SimulationRequest(BaseModel):
    scenarios: List[str] = Field(
        default_factory=lambda: [
            "normal", "wrong_way", "uturn", "construction_diversion", "cluster_diversion"
        ]
    )
    seed: int = 42


class DetectionResult(BaseModel):
    traces: List[Trace]
    frames: List[DetectionFrame]
    alerts: List[AlertEvent]
    stats: dict
