"""A region pack: every map input the engine needs, in one small file.

Coordinates are metres in the region's UTM zone, stored as whole decimetres.
The Ganjam pack ships with this repository. The state pack is built with
tools/build_odisha.py from public downloads.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .network import CLASSES, Road

DM = 10.0  # decimetres per metre


def save(path: Path, roads: list[Road], junctions: tuple, places: dict[str, np.ndarray],
         names: list[tuple[str, float, float]], buildings, epsg: int, origin: np.ndarray) -> None:
    q = lambda a: np.round((np.asarray(a, float) - origin) * DM).astype(np.int32) if len(a) else np.empty((0, 2), np.int32)
    part = {f"place_{k}": q(v) for k, v in places.items()}
    # buildings sorted along a grid compress far better
    b = q(buildings)
    if len(b):
        b = b[np.lexsort((b[:, 0], b[:, 1] // 2000, b[:, 0] // 2000))]
    np.savez_compressed(
        path, epsg=epsg, origin=origin, n=np.array([len(r.xy) for r in roads], np.int32),
        xy=q(np.concatenate([r.xy for r in roads])), cls=np.array([CLASSES.index(r.cls) for r in roads], np.int8),
        divided=np.array([r.divided for r in roads]), step=np.array([r.step for r in roads], np.float32),
        label=np.array([r.label for r in roads]), junction_xy=q(junctions[0]), junction_rank=np.asarray(junctions[1], np.int8),
        junction_arms=np.asarray(junctions[2], np.int8),
        buildings=b, name_text=np.array([n[0] for n in names]), name_xy=q([n[1:] for n in names]), **part)


def load(path: Path) -> dict:
    Z = np.load(path)
    o = Z["origin"]
    m = lambda a: a.astype(float) / DM + o
    cut = np.cumsum(Z["n"])[:-1]
    roads = [Road(CLASSES[c], str(l), bool(d), xy, float(s)) for c, l, d, xy, s in
             zip(Z["cls"], Z["label"], Z["divided"], np.split(m(Z["xy"]), cut), Z["step"])]
    return dict(epsg=int(Z["epsg"]), roads=roads, junction_xy=m(Z["junction_xy"]), junction_rank=Z["junction_rank"].astype(int), junction_arms=Z["junction_arms"].astype(int),
                places={k[6:]: m(Z[k]) for k in Z.files if k.startswith("place_")}, buildings=m(Z["buildings"]),
                names=[(str(t), *xy) for t, xy in zip(Z["name_text"], m(Z["name_xy"]))])


def crop(p: dict, keep_roads: list[Road], margin: float = 1500.0) -> dict:
    """Same pack, limited to what lies near the given roads."""
    from scipy.spatial import cKDTree
    tree = cKDTree(np.concatenate([r.xy[::20] for r in keep_roads]))
    near = lambda a: a[np.isfinite(tree.query(a, distance_upper_bound=margin)[0])] if len(a) else a
    j = np.isfinite(tree.query(p["junction_xy"], distance_upper_bound=margin)[0])
    ok = np.isfinite(tree.query(np.array([n[1:] for n in p["names"]]), distance_upper_bound=4 * margin)[0])
    return dict(p, roads=keep_roads, junction_xy=p["junction_xy"][j], junction_rank=p["junction_rank"][j], junction_arms=p["junction_arms"][j],
                places={k: near(v) for k, v in p["places"].items()}, buildings=near(p["buildings"]),
                names=[n for n, k in zip(p["names"], ok) if k])
