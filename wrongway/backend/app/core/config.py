"""
Central configuration for the Wrong-Way Driver Detection system.
All thresholds are explainable and hackathon-tunable.
"""
from pathlib import Path

# ---- Paths ----
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# ---- Default study area (small, fast to download) ----
# Central Bengaluru chunk – swap as needed.
DEFAULT_PLACE = "Indiranagar, Bengaluru, India"
DEFAULT_BBOX = None  # (north, south, east, west) overrides place if set
DEFAULT_NETWORK_TYPE = "drive"

# ---- Detection thresholds ----
# Heading delta (deg) above which a vehicle is considered moving opposite the legal direction
HEADING_DELTA_THRESHOLD_DEG = 120.0

# Minimum speed (m/s) for a frame to count toward wrong-way evidence.
# Below this we assume GPS drift / parking maneuver.
MIN_SPEED_MPS = 2.5  # ~9 km/h

# Consecutive suspicious frames required before raising an alert
MIN_CONSECUTIVE_FRAMES = 3

# Map-matching: max snapping distance from point to edge (meters)
MAX_SNAP_DISTANCE_M = 25.0

# ---- Suppression thresholds ----
# U-turn suppression: if the opposite-motion episode is shorter than this in
# either duration or along-edge distance, downgrade to U-turn.
UTURN_MAX_DURATION_S = 6.0
UTURN_MAX_DISTANCE_M = 30.0

# Multi-vehicle diversion: if >= this many distinct vehicles show the same
# opposite-direction pattern on the same edge within a time window -> downgrade.
DIVERSION_MIN_VEHICLES = 3
DIVERSION_TIME_WINDOW_S = 120.0

# Construction geofence buffer (meters) – point within this distance of a
# construction polygon counts as "inside".
CONSTRUCTION_BUFFER_M = 15.0

# ---- Smoothing ----
# Simple moving average window (points) on lat/lon before heading/speed calc
SMOOTH_WINDOW = 3

# ---- Alert severities ----
SEVERITY_NORMAL = "normal"
SEVERITY_CONTEXTUAL = "contextual_diversion"
SEVERITY_DANGEROUS = "dangerous_wrong_way"

# ---- Simulation defaults ----
SIM_TIMESTEP_S = 1.0
SIM_DEFAULT_SPEED_MPS = 11.0  # ~40 km/h
