"""Step 1 of the Karnataka test: score every rural highway from open maps only.

No crash record is read in this step. Output: one compressed table of 100 m
segments and one of 10 m points, used by the test scripts that follow.

    python validation/build_karnataka.py --raw <folder with raw downloads> --out <work folder>
"""
from __future__ import annotations

import argparse
import gc
import json
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sahigati import context as cx  # noqa: E402
from sahigati import features as ft  # noqa: E402
from sahigati import network as nw  # noqa: E402

EPSG = 32643  # UTM 43N
BBOX = (74.0, 11.5, 78.65, 18.55)
CLASSES = ("NH", "SH", "MDR")


def clip(road: nw.Road, state, inv) -> list[nw.Road]:
    """Keep only the parts of a road inside the state."""
    ll = np.column_stack(inv.transform(road.xy[:, 0], road.xy[:, 1]))
    inside = shapely.contains_xy(state, ll[:, 0], ll[:, 1])
    return [nw.Road(road.cls, road.label, road.divided, road.xy[a : b + 1], road.step)
            for a, b in cx.runs(inside) if b - a >= 12]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    raw, out, t0 = Path(a.raw), Path(a.out), time.time()
    log = lambda m: print(f"[{time.time() - t0:5.0f}s] {m}", flush=True)
    out.mkdir(parents=True, exist_ok=True)

    data = pickle.load(open(raw / "osm" / "karnataka.pkl", "rb"))
    jxy, jrank, _ = nw.junctions(data, EPSG)
    kinds = np.array([str(p[0]) for p in data["pois"]])
    lonlat = np.array([[p[1], p[2]] for p in data["pois"]], float)
    places = {k: cx.project(lonlat[np.isin(kinds, v[0])], EPSG) for k, v in ft.PLACE_KINDS.items()}
    roads = nw.build_roads(data, EPSG, classes=CLASSES)
    del data
    gc.collect()
    log(f"{len(roads)} roads, {len(jxy)} junctions")

    adm = json.load(open(raw / "bounds" / "adm1.geojson", encoding="utf-8"))
    state = next(shapely.geometry.shape(f["geometry"]) for f in adm["features"]
                 if f["properties"]["shapeName"] == "Karnataka")
    shapely.prepare(state)
    inv = Transformer.from_crs(EPSG, 4326, always_xy=True)
    roads = [q for r in roads for q in clip(r, state, inv)]
    P = np.concatenate([r.xy for r in roads])
    ll = np.column_stack(inv.transform(P[:, 0], P[:, 1]))
    log(f"{len(roads)} roads in state, {sum(r.length_km for r in roads):.0f} km")

    b = cx.load_buildings([str(p) for p in sorted((raw / "gob").glob("3b*.csv.gz"))], BBOX, near=ll)
    log(f"{len(b) / 1e6:.1f} million buildings near these roads")
    F = ft.point_features(roads, jxy, jrank, places, cx.project(b, EPSG))
    del b
    gc.collect()

    adm2 = json.load(open(raw / "bounds" / "adm2.geojson", encoding="utf-8"))
    names, geo = [], []
    for f in adm2["features"]:
        g = shapely.geometry.shape(f["geometry"])
        if state.contains(g.representative_point()):
            names.append(f["properties"]["shapeName"])
            geo.append(g)
    tree = shapely.STRtree(geo)
    pt, di = tree.query(shapely.points(ll[::10]), predicate="within")
    dist = np.full(len(ll[::10]), -1)
    dist[pt] = di
    F["district"] = np.repeat(dist, 10)[: len(ll)].astype(np.int16)
    F["lonlat"] = ll.astype(np.float64)
    np.savez_compressed(out / "ka_features.npz", names=np.array(names), **F)
    log(f"saved {len(P)} points, {len(names)} districts")


if __name__ == "__main__":
    main()
