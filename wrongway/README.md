# 🚦 Context-Aware Wrong-Way Driver Detection

Detect dangerous wrong-way driving on OSM road networks while suppressing the
noise that kills production wrong-way systems: U-turns, GPS drift, roundabouts,
and construction-zone contraflow. Explainable, geometry-first, no LSTM / GNN /
CNN / transformer — just bearings, edges, and a small rulebook.

![demo layout](./docs/demo.png)

---

## Architecture

```
GPS traces ──▶ preprocess ──▶ map-match ──▶ per-frame flag ──▶ episode builder ──▶ suppression ──▶ alert
              (smooth,        (nearest       (oneway +         (>= N                (U-turn,
               heading,        OSM edge       heading           consecutive           construction,
               speed)          within 25 m)   delta > 120°)     frames)               cluster)
```

Everything is a pure function of the incoming GPS stream plus the cached OSM
graph and construction GeoJSON. Because the pipeline is stateless per-vehicle
except for the cluster check, it is trivial to parallelize later.

### Layout

```
wrongway/
├── backend/
│   ├── requirements.txt
│   ├── data/
│   │   ├── construction_zones.geojson   ← sample geofence polygons
│   │   └── cache/                       ← pickled OSM graph lands here
│   └── app/
│       ├── main.py                      ← FastAPI app
│       ├── core/
│       │   ├── config.py                ← every tunable threshold
│       │   └── geometry.py              ← haversine, bearing, angle delta
│       ├── models/schemas.py            ← Pydantic schemas
│       ├── services/
│       │   ├── graph_loader.py          ← OSMnx + cache + spatial index
│       │   ├── preprocess.py            ← smoothing, heading, speed
│       │   ├── mapmatch.py              ← snap-to-edge, per-frame flag
│       │   ├── geofence.py              ← construction polygon contains()
│       │   ├── alerts.py                ← episodes + suppression → severity
│       │   ├── simulator.py             ← five scenarios + CSV/GPX import
│       │   └── pipeline.py              ← full run
│       └── scripts/generate_sample_csv.py
└── frontend/
    ├── index.html
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── App.jsx
        ├── main.jsx
        ├── styles.css
        ├── components/  (MapView, AlertFeed, StatsBar, PlaybackControls, UploadWidget)
        ├── hooks/usePlayback.js
        └── utils/api.js
```

---

## Setup

### Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# first run will download & cache the OSM graph for Indiranagar (~1-2 min)
uvicorn app.main:app --reload --port 8000
```

Health check: http://localhost:8000/api/health

To change the study area, edit `backend/app/core/config.py`:

```python
DEFAULT_PLACE = "Indiranagar, Bengaluru, India"  # any OSMnx-recognizable place
```

### Frontend

```bash
cd frontend
npm install
npm run dev                # http://localhost:5173
```

The Vite dev server proxies `/api` and `/ws` to `localhost:8000`.

### Demo flow

1. Open http://localhost:5173
2. Leave all five scenario chips checked
3. Click **Run Simulation**
4. Watch vehicles move along real OSM roads. Green = fine, orange pulse =
   contextual (construction / cluster), red pulse = dangerous wrong-way.
5. Upload your own trace with the CSV/GPX widget (schema below).

### Uploading your own traces

**CSV columns** (required in bold):
**`vehicle_id`**, **`timestamp`** (unix seconds), **`lat`**, **`lon`**, `heading` (deg), `speed` (m/s)

**GPX** — any normal GPX file; each `<trk>` becomes one vehicle.

Generate a starter CSV:

```bash
cd backend && python -m app.scripts.generate_sample_csv
# writes sample_traces.csv
```

---

## Configuration (all in `backend/app/core/config.py`)

| Threshold | Default | What it does |
|---|---|---|
| `HEADING_DELTA_THRESHOLD_DEG` | 120° | vehicle heading must differ from legal edge bearing by at least this much |
| `MIN_SPEED_MPS` | 2.5 (≈ 9 km/h) | anything slower is treated as GPS drift / parking and ignored |
| `MIN_CONSECUTIVE_FRAMES` | 3 | a single suspicious frame is never enough |
| `MAX_SNAP_DISTANCE_M` | 25 m | beyond this, the point is considered off-network |
| `UTURN_MAX_DURATION_S` | 6 s | short opposite motion = U-turn, not alert |
| `UTURN_MAX_DISTANCE_M` | 30 m | AND short along-track distance — both must hold |
| `DIVERSION_MIN_VEHICLES` | 3 | distinct vehicles on same edge → downgrade |
| `DIVERSION_TIME_WINDOW_S` | 120 s | time window for the cluster check |
| `CONSTRUCTION_BUFFER_M` | 15 m | polygon buffer for "inside zone" |

---

## Edge cases & why alerts are suppressed

This is the interesting part — these are the cases that bury naive wrong-way
detectors in false positives.

### 1. **Low-speed GPS drift**
A parked car or a car crawling in a jam produces near-zero speed but highly
noisy heading (GPS chipsets invent headings when the antenna barely moves). We
gate at `MIN_SPEED_MPS = 2.5` in `mapmatch.py` before even computing a
suspicion flag. No speed → no opinion.

### 2. **Brief U-turn**
A legal U-turn (say, at a median opening) briefly puts the car against the
edge's bearing for 2–4 seconds. `alerts.py` measures each suspicious episode
in both time and along-track distance; if it is shorter than 6 s **and**
under 30 m, we drop the episode entirely. The "and" matters — a slow-moving
wrong-way driver could hit the time bound without hitting the distance bound.

### 3. **Roundabout geometry**
Roundabouts are one-way loops but their bearing changes continuously, so
snap-to-nearest-edge plus heading comparison throws false positives at almost
every vehicle. We read `junction = roundabout | circular` from OSM and skip
those edges in the suspicion check. They are still drawn in the UI as dashed
purple so the viewer can see they were deliberately excluded.

### 4. **Construction / diversion contraflow**
When the authorities close one carriageway, legitimate traffic ends up driving
against the legal OSM bearing. A point-in-polygon test against
`data/construction_zones.geojson` (with a 15 m buffer) catches this. If ≥ 50%
of the episode's frames fall inside a zone we **downgrade** the severity from
`dangerous_wrong_way` to `contextual_diversion` — still surfaced so operators
can audit, not flagged as an emergency.

### 5. **Crowd behavior (multi-vehicle diversion)**
If a real wrong-way driver were on a street, they'd be alone. If three or more
distinct vehicles are all driving against the legal bearing on the **same**
OSM edge within a 2-minute window, the most likely explanation is an
unmapped diversion — a closed road, a festival, an accident. The alert is
downgraded to contextual. This is much cheaper than trying to detect closures
from the OSM side.

### 6. **GPS noise spikes**
A single errant lat/lon sample can jerk the heading by 180°. We apply a
3-point moving average on lat/lon in `preprocess.py` before recomputing
heading/speed with a central-difference stencil. Combined with the
"≥ 3 consecutive frames" rule, single-point spikes never create alerts.

### 7. **Off-network driving**
Parking lots, driveways, new roads not in OSM — snap distance exceeds
`MAX_SNAP_DISTANCE_M` and we attach no edge, so no bearing comparison can
happen. Silent, correct no-op.

---

## API

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/health` | — | `{status: "ok"}` |
| GET | `/api/network` | — | road-network GeoJSON |
| GET | `/api/construction_zones` | — | zones GeoJSON |
| POST | `/api/simulate` | `{scenarios: [...], seed: 42}` | `DetectionResult` |
| POST | `/api/upload` | multipart file (.csv/.gpx) | `DetectionResult` |
| WS | `/ws/playback` | — | streams last run frame-by-frame |

`DetectionResult` = `{ traces, frames, alerts, stats }` — see
`backend/app/models/schemas.py` for full shape.

---

## What I deliberately did NOT do

- **No deep learning.** Every decision is a line of explicit code you can
  defend to a traffic authority.
- **No probabilistic map matching** (HMM / Viterbi). Nearest-edge with a
  25 m gate is enough for urban density and makes the demo instant.
- **No live OSM streaming.** The graph is pickled once so the hackathon demo
  doesn't depend on Overpass uptime.

## Possible next steps

- Swap STRtree snap for a real HMM map matcher when traces become sparse or
  GPS is worse (highways, tunnels).
- Push live traces through Kafka → FastAPI → WebSocket to replace
  `/api/simulate` with continuous ingest.
- Learn `HEADING_DELTA_THRESHOLD_DEG` and `MIN_CONSECUTIVE_FRAMES` per road
  class from labelled data — this is the one place a tiny ML model would
  actually earn its keep.
