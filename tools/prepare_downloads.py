"""Turn the public downloads into the files the build scripts read.

    python tools/prepare_downloads.py --raw <folder>

Put these in the folder first (links in CREDITS.md):

    osm/eastern-zone.osm.pbf    Geofabrik, for Odisha
    osm/southern-zone.osm.pbf   Geofabrik, for the Karnataka test
    gob/3a1.csv.gz  3a3.csv.gz  Google Open Buildings v3 point tiles, Odisha
    gob/3bb.csv.gz  3bd.csv.gz  the same, Karnataka
    bounds/adm1.geojson  adm2.geojson   geoBoundaries, India
    ksp/AccidentReports.zip     only for the crash test

Any other state works the same way: download its OSM extract and building tiles
and change the box in tools/build_odisha.py.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "validation")]
import build_karnataka  # noqa: E402
import build_odisha  # noqa: E402
from sahigati.context import load_buildings  # noqa: E402
from sahigati.network import extract_osm  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", required=True)
    raw = Path(ap.parse_args().raw)
    t0 = time.time()
    log = lambda m: print(f"[{time.time() - t0:4.0f}s] {m}", flush=True)
    for pbf, name, box in (("eastern-zone.osm.pbf", "odisha", build_odisha.BBOX), ("southern-zone.osm.pbf", "karnataka", build_karnataka.BBOX)):
        src, out = raw / "osm" / pbf, raw / "osm" / f"{name}.pkl"
        if src.exists() and not out.exists():
            extract_osm(str(src), str(out), box)
            log(f"{out.name} written")
    for tile in ("3a1", "3a3"):
        src, out = raw / "gob" / f"{tile}.csv.gz", raw / "gob" / f"od_{tile}.npy"
        if src.exists() and not out.exists():
            np.save(out, load_buildings([str(src)], build_odisha.BBOX))
            log(f"{out.name} written")
    log("ready")


if __name__ == "__main__":
    main()
