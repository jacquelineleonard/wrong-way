"""
Generate a sample CSV of simulated GPS points you can upload to /api/upload.

Run:
    python -m app.scripts.generate_sample_csv
It writes `sample_traces.csv` to the project root so you can immediately drop
it into the UI's upload widget.
"""
import csv
import random
import time
from pathlib import Path

from app.core import config
from app.services.graph_loader import load_graph
from app.services.simulator import simulate


def main():
    rg = load_graph(config.DEFAULT_PLACE)
    traces = simulate(
        rg,
        scenarios=["normal", "wrong_way", "uturn"],
        seed=7,
        construction_polygons=[],
    )

    out = Path("sample_traces.csv")
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["vehicle_id", "timestamp", "lat", "lon", "heading", "speed"])
        for t in traces:
            for p in t.points:
                w.writerow([p.vehicle_id, p.timestamp, p.lat, p.lon, p.heading, p.speed])
    print(f"Wrote {out.resolve()}")


if __name__ == "__main__":
    main()
