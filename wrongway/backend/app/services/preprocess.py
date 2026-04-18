"""
Preprocessing:
- Fill in missing heading/speed from consecutive points
- Light smoothing on lat/lon (moving average) to fight GPS jitter
- Flag low-speed frames (we don't drop them; we keep them so playback looks
  natural, but detection will skip them)
"""
from __future__ import annotations

from typing import List

import numpy as np

from app.core import config
from app.core.geometry import bearing_deg, haversine_m
from app.models.schemas import GPSPoint, Trace


def _moving_average(values: List[float], window: int) -> List[float]:
    if window <= 1 or len(values) < window:
        return list(values)
    arr = np.array(values, dtype=float)
    kernel = np.ones(window) / window
    # 'same' keeps length; pad with edge values to avoid ramp-in bias
    padded = np.pad(arr, (window // 2, window - 1 - window // 2), mode="edge")
    smoothed = np.convolve(padded, kernel, mode="valid")
    return smoothed.tolist()


def preprocess_trace(trace: Trace, smooth_window: int = config.SMOOTH_WINDOW) -> Trace:
    """Return a new Trace with smoothed coords and filled heading/speed."""
    if len(trace.points) < 2:
        return trace

    lats = [p.lat for p in trace.points]
    lons = [p.lon for p in trace.points]
    lats_s = _moving_average(lats, smooth_window)
    lons_s = _moving_average(lons, smooth_window)

    new_points: List[GPSPoint] = []
    n = len(trace.points)
    for i, p in enumerate(trace.points):
        lat = lats_s[i]
        lon = lons_s[i]

        # Speed: central difference where possible
        if p.speed is not None:
            speed = p.speed
        else:
            if 0 < i < n - 1:
                dt = max(trace.points[i + 1].timestamp - trace.points[i - 1].timestamp, 1e-3)
                d = haversine_m(lats_s[i - 1], lons_s[i - 1], lats_s[i + 1], lons_s[i + 1])
                speed = d / dt
            elif i < n - 1:
                dt = max(trace.points[i + 1].timestamp - p.timestamp, 1e-3)
                d = haversine_m(lat, lon, lats_s[i + 1], lons_s[i + 1])
                speed = d / dt
            else:
                dt = max(p.timestamp - trace.points[i - 1].timestamp, 1e-3)
                d = haversine_m(lats_s[i - 1], lons_s[i - 1], lat, lon)
                speed = d / dt

        # Heading: bearing from previous to next smoothed point
        if p.heading is not None:
            heading = p.heading
        else:
            if i < n - 1:
                heading = bearing_deg(lat, lon, lats_s[i + 1], lons_s[i + 1])
            else:
                heading = bearing_deg(lats_s[i - 1], lons_s[i - 1], lat, lon)

        new_points.append(GPSPoint(
            vehicle_id=p.vehicle_id,
            timestamp=p.timestamp,
            lat=lat,
            lon=lon,
            heading=heading,
            speed=speed,
        ))

    return Trace(vehicle_id=trace.vehicle_id, points=new_points)
