"""Turn roads plus surroundings into per-point features.

The same function runs on Karnataka (where it is tested against real crashes)
and on Odisha (where it is used), so the tested code is the deployed code.
"""
from __future__ import annotations

import numpy as np
from scipy.ndimage import maximum_filter1d, minimum_filter1d, uniform_filter
from scipy.spatial import cKDTree

from . import geometry as g
from . import speeds as sp
from .context import FRONTAGE_M
from .network import CLASSES, Road

NO_BEND = 200.0
MERGE = 10   # points: last 100 m before a divided road becomes single
JUNCTION_KINDS = (("side_major", 3, 9, 50.0), ("side_district", 2, 2, 50.0),
                  ("side_village", 1, 1, 30.0), ("side_lane", 0, 0, 30.0))
PLACE_KINDS = {
    "bus_stop": (("bus_stop", "bus_station"), 60.0),
    "school": (("school", "college"), 120.0),
    "rail": (("level_crossing",), 60.0),
    "village": (("place:village", "place:hamlet"), 250.0),
}


def bend_speeds(road: Road) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[g.Curve]]:
    """Safe speed from bends, carried-in speed (worse direction) and the gap."""
    curves = g.find_curves(road.xy, road.step)
    if road.divided:  # where two carriageways meet, the map line is a sketch, not a bend
        curves = [c for c in curves if MERGE <= c.apex < len(road.xy) - MERGE]
    v = np.full(len(road.xy), NO_BEND)
    for c in curves:
        v[c.i0 : c.i1 + 1] = np.minimum(v[c.i0 : c.i1 + 1], c.v_safe)
    top = sp.LEGAL_DIVIDED if road.divided else sp.LEGAL_OTHER
    into = sp.approach_profile(v, top, road.step)
    if not road.divided:  # traffic comes from both ends
        into = np.maximum(into, sp.approach_profile(v[::-1], top, road.step)[::-1])
    gap = np.maximum(into - v, 0.0)
    for c in curves:  # the whole bend shares the surprise met at its entry
        gap[c.i0 : c.i1 + 1] = gap[c.i0 : c.i1 + 1].max()
    return v, into, gap, curves


def point_features(roads: list[Road], junction_xy, junction_rank, places: dict[str, np.ndarray],
                   buildings: np.ndarray) -> dict[str, np.ndarray]:
    """Features at every sample point of every road (arrays share one index)."""
    P = np.concatenate([r.xy for r in roads])
    n = np.array([len(r.xy) for r in roads])
    road = np.repeat(np.arange(len(roads)), n)
    end = np.cumsum(n)
    start = end - n
    F: dict[str, np.ndarray] = {
        "xy": P, "road": road, "start": start[road], "end": end[road],
        "cls": np.repeat([CLASSES.index(r.cls) for r in roads], n).astype(np.int8),
        "divided": np.repeat([r.divided for r in roads], n),
        "km": np.repeat([r.step / 1000.0 * (0.5 if r.divided else 1.0) for r in roads], n),
    }
    v, into, gap = (np.concatenate(q) for q in zip(*(bend_speeds(r)[:3] for r in roads)))
    F["v_bend"], F["v_in"], F["gap_bend"] = v.astype(np.float32), into.astype(np.float32), gap.astype(np.float32)

    for name, lo, hi, reach in JUNCTION_KINDS:
        m = (junction_rank >= lo) & (junction_rank <= hi)
        F[name] = near(P, junction_xy[m], reach)
    for name, (_kinds, reach) in PLACE_KINDS.items():
        F[name] = near(P, places.get(name, np.empty((0, 2))), reach)

    # houses facing the road, per 100 m of road
    d, at = cKDTree(P).query(buildings, distance_upper_bound=FRONTAGE_M, workers=-1)
    hits = np.bincount(at[np.isfinite(d)], minlength=len(P)).astype(float)
    F["frontage"] = window_sum(hits, F["start"], F["end"], 5).astype(np.float32)
    F["density"] = area_density(P, buildings).astype(np.float32)
    return F


def near(P: np.ndarray, items: np.ndarray, reach: float) -> np.ndarray:
    if len(items) == 0:
        return np.zeros(len(P), bool)
    d, _ = cKDTree(items).query(P, distance_upper_bound=reach, workers=-1)
    return np.isfinite(d)


def window_sum(x: np.ndarray, start: np.ndarray, end: np.ndarray, half: int) -> np.ndarray:
    """Sum over the points within +-half samples, never crossing onto another road."""
    c = np.r_[0.0, np.cumsum(x)]
    i = np.arange(len(x))
    return c[np.minimum(i + half + 1, end)] - c[np.maximum(i - half, start)]


def area_density(P: np.ndarray, buildings: np.ndarray, cell: float = 100.0, box: int = 11) -> np.ndarray:
    """Buildings per square km in the 1.1 km box around each point."""
    lo = np.minimum(P.min(0), P.min(0)) - 2000.0
    size = np.ceil((P.max(0) + 2000.0 - lo) / cell).astype(int)
    q = ((buildings - lo) / cell).astype(np.int64)
    ok = np.all((q >= 0) & (q < size), axis=1)
    grid = np.bincount(q[ok, 0] * size[1] + q[ok, 1], minlength=int(size[0]) * int(size[1])).astype(np.float32)
    grid = uniform_filter(grid.reshape(size), size=box, mode="constant") * (1000.0 / cell) ** 2
    r = ((P - lo) / cell).astype(np.int64)
    return grid[r[:, 0], r[:, 1]]


def spread(x: np.ndarray, metres: float, step: float = g.STEP, how: str = "max") -> np.ndarray:
    """Widen a hazard by some metres, because crashes end past where they start."""
    k = 2 * int(round(metres / step)) + 1
    return (maximum_filter1d if how == "max" else minimum_filter1d)(x, k)
