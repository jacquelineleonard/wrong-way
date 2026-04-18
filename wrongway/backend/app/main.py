"""
FastAPI application.

Endpoints:
  GET  /api/health
  GET  /api/network                 - current road network as GeoJSON
  GET  /api/construction_zones      - current construction polygons as GeoJSON
  POST /api/simulate                - run simulated scenarios + detection
  POST /api/upload                  - upload CSV/GPX and run detection
  WS   /ws/playback                 - live frame streaming after last run
"""
from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
from typing import List, Optional

import pandas as pd
from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.core import config
from app.models.schemas import DetectionResult, SimulationRequest
from app.services import simulator
from app.services.geofence import ConstructionZones
from app.services.graph_loader import edges_as_geojson, load_graph
from app.services.pipeline import run_pipeline


app = FastAPI(title="Context-Aware Wrong-Way Driver Detection")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---- Module-level state (loaded on first request) ----
_ROAD_GRAPH = None
_ZONES: Optional[ConstructionZones] = None
_LAST_RESULT: Optional[DetectionResult] = None

CONSTRUCTION_GEOJSON_PATH = config.DATA_DIR / "construction_zones.geojson"


def _ensure_loaded():
    global _ROAD_GRAPH, _ZONES
    if _ROAD_GRAPH is None:
        _ROAD_GRAPH = load_graph(config.DEFAULT_PLACE)
    if _ZONES is None:
        _ZONES = ConstructionZones(CONSTRUCTION_GEOJSON_PATH)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/network")
def network():
    _ensure_loaded()
    return edges_as_geojson(_ROAD_GRAPH)


@app.get("/api/construction_zones")
def get_zones():
    _ensure_loaded()
    return _ZONES.as_geojson()


@app.post("/api/simulate")
def run_simulate(req: SimulationRequest):
    global _LAST_RESULT
    _ensure_loaded()

    # Pull construction polygons in WGS84 so the simulator can seed a
    # diversion scenario that actually lies inside one.
    polys = _ZONES.polygons if _ZONES else []

    traces = simulator.simulate(
        _ROAD_GRAPH,
        req.scenarios,
        seed=req.seed,
        construction_polygons=polys,
    )
    if not traces:
        raise HTTPException(400, "No traces generated. Pick a scenario list that matches the map area.")

    result = run_pipeline(traces, _ROAD_GRAPH, _ZONES)
    _LAST_RESULT = result
    return json.loads(result.model_dump_json())


@app.post("/api/upload")
async def upload_trace(file: UploadFile = File(...)):
    global _LAST_RESULT
    _ensure_loaded()
    raw = await file.read()
    name = (file.filename or "").lower()

    if name.endswith(".csv"):
        df = pd.read_csv(io.BytesIO(raw))
        traces = simulator.trace_from_csv(df)
    elif name.endswith(".gpx"):
        traces = simulator.trace_from_gpx(raw.decode("utf-8", errors="ignore"))
    else:
        raise HTTPException(400, "Supported formats: .csv, .gpx")

    if not traces:
        raise HTTPException(400, "Parsed file contained no usable trace points.")

    result = run_pipeline(traces, _ROAD_GRAPH, _ZONES)
    _LAST_RESULT = result
    return json.loads(result.model_dump_json())


@app.websocket("/ws/playback")
async def ws_playback(ws: WebSocket):
    """Streams the last run's frames in timestamp order, one batch per sim-second,
    so the frontend can animate without storing everything client-side.
    Fallback: polling /api/simulate also works; WS is just nicer."""
    await ws.accept()
    try:
        if _LAST_RESULT is None:
            await ws.send_json({"event": "error", "message": "No run yet. Call /api/simulate first."})
            await ws.close()
            return

        frames = sorted(_LAST_RESULT.frames, key=lambda f: f.timestamp)
        if not frames:
            await ws.send_json({"event": "end"})
            await ws.close()
            return

        t0 = frames[0].timestamp
        # Bucket by integer seconds offset
        buckets: dict = {}
        for f in frames:
            k = int(f.timestamp - t0)
            buckets.setdefault(k, []).append(json.loads(f.model_dump_json()))

        alerts_by_ts = {}
        for a in _LAST_RESULT.alerts:
            k = int(a.start_ts - t0)
            alerts_by_ts.setdefault(k, []).append(json.loads(a.model_dump_json()))

        max_k = max(buckets.keys())
        for k in range(max_k + 1):
            msg = {
                "event": "tick",
                "t": k,
                "frames": buckets.get(k, []),
                "alerts": alerts_by_ts.get(k, []),
            }
            await ws.send_json(msg)
            await asyncio.sleep(0.2)  # 5x real-time playback
        await ws.send_json({"event": "end"})
    except WebSocketDisconnect:
        return
    finally:
        try:
            await ws.close()
        except Exception:
            pass


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
