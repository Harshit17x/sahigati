"""Build the Odisha region pack from public downloads (see CREDITS.md for links).

    python tools/build_odisha.py --raw <raw downloads> --out <work folder>

Needs: osm/odisha.pkl (made by sahigati.network.extract_osm from the Geofabrik
eastern-zone file), gob/od_*.npy or the Google Open Buildings csv.gz tiles, and
bounds/adm1.geojson + adm2.geojson.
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
from scipy.ndimage import binary_dilation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sahigati import context as cx  # noqa: E402
from sahigati import features as ft  # noqa: E402
from sahigati import network as nw  # noqa: E402
from sahigati import pack  # noqa: E402

EPSG, BBOX = 32645, (81.3, 17.7, 87.6, 22.7)
CLASSES = ("NH", "SH", "MDR")
ORIGIN = np.array([-20000.0, 1950000.0])


def shapes(path: Path, inside=None) -> dict[str, shapely.Geometry]:
    g = {f["properties"]["shapeName"]: shapely.geometry.shape(f["geometry"]) for f in json.load(open(path, encoding="utf-8"))["features"]}
    return g if inside is None else {k: v for k, v in g.items() if inside.contains(v.representative_point())}


def clip(road: nw.Road, area, inv) -> list[nw.Road]:
    ll = np.column_stack(inv.transform(road.xy[:, 0], road.xy[:, 1]))
    return [nw.Road(road.cls, road.label, road.divided, road.xy[a : b + 1], road.step)
            for a, b in cx.runs(shapely.contains_xy(area, ll[:, 0], ll[:, 1])) if b - a >= 12]


def buildings_near(files: list[Path], lonlat: np.ndarray, cell: float = 0.005) -> np.ndarray:
    """Read saved lon/lat arrays in slices and keep houses within about 1 km of a road."""
    w, s, e, n = BBOX
    m = np.zeros((int((e - w) / cell) + 2, int((n - s) / cell) + 2), bool)
    q = ((lonlat - [w, s]) / cell).astype(int)
    m[q[:, 0], q[:, 1]] = True
    m = binary_dilation(m, np.ones((5, 5), bool))
    keep = []
    for f in files:
        a = np.load(f, mmap_mode="r")
        for i in range(0, len(a), 2_000_000):
            b = np.asarray(a[i : i + 2_000_000])
            q = ((b - [w, s]) / cell).astype(int)
            keep.append(b[m[q[:, 0], q[:, 1]]])
    return np.concatenate(keep)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    raw, out, t0 = Path(a.raw), Path(a.out), time.time()
    log = lambda m: print(f"[{time.time() - t0:4.0f}s] {m}", flush=True)
    data = pickle.load(open(raw / "osm" / "odisha.pkl", "rb"))
    J = nw.junctions(data, EPSG)
    kinds = np.array([str(p[0]) for p in data["pois"]])
    ll = np.array([[p[1], p[2]] for p in data["pois"]], float)
    places = {k: cx.project(ll[np.isin(kinds, v[0])], EPSG) for k, v in ft.PLACE_KINDS.items()}
    named = [i for i, p in enumerate(data["pois"]) if str(p[0]).startswith("place:") and p[3]]
    names = [(data["pois"][i][3], *xy) for i, xy in zip(named, cx.project(ll[named], EPSG))]
    roads = nw.build_roads(data, EPSG, classes=CLASSES)
    del data
    gc.collect()
    state = shapes(raw / "bounds" / "adm1.geojson")["Odisha"]
    shapely.prepare(state)
    inv = Transformer.from_crs(EPSG, 4326, always_xy=True)
    roads = [q for r in roads for q in clip(r, state, inv)]
    P = np.concatenate([r.xy for r in roads])
    log(f"{len(roads)} roads, {sum(r.length_km for r in roads):.0f} km, {len(J[0])} junctions, {len(names)} named places")
    b = buildings_near(sorted((raw / "gob").glob("od_*.npy")), np.column_stack(inv.transform(P[:, 0], P[:, 1])))
    log(f"{len(b) / 1e6:.1f} million buildings within about 1 km")
    pack.save(out / "odisha_pack.npz", roads, J, places, names, cx.project(b, EPSG), EPSG, ORIGIN)
    log(f"saved {(out / 'odisha_pack.npz').stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
