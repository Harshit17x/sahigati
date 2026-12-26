"""Cut 10 m road points into 100 m stretches, the unit the risk model works on."""
from __future__ import annotations

import numpy as np

from .features import spread

FLAGS = ("side_major", "side_district", "side_village", "side_lane", "bus_stop", "school", "rail", "village")
POINTS = 10  # ten points of 10 m


def to_segments(F: dict) -> tuple[dict, np.ndarray]:
    """Return the stretch table and the stretch number of every point."""
    n = len(F["km"])
    part = (np.arange(n) - F["start"]) // POINTS
    new = np.r_[True, (np.diff(F["road"]) != 0) | (np.diff(part) != 0)]
    sid = np.cumsum(new) - 1
    at = np.flatnonzero(new)
    size = np.diff(np.r_[at, n])
    seg = {"km": np.add.reduceat(F["km"].astype(float), at), "road": F["road"][at], "cls": F["cls"][at],
           "divided": F["divided"][at], "first": at, "size": size}
    for k in FLAGS:
        seg[k] = np.maximum.reduceat(F[k].astype(np.int8), at)
    for k in ("density", "frontage"):
        seg[k] = np.add.reduceat(F[k].astype(float), at) / size
    seg["gap_bend"] = np.maximum.reduceat(spread(F["gap_bend"], 30), at)
    if "district" in F:
        seg["district"] = F["district"][at]
    return seg, sid


def strata(road: np.ndarray, length: int) -> np.ndarray:
    """Number consecutive stretches of one road in groups of `length`."""
    first = np.r_[0, np.flatnonzero(np.diff(road)) + 1]
    pos = np.arange(len(road)) - np.repeat(first, np.diff(np.r_[first, len(road)]))
    return np.cumsum(np.r_[True, (np.diff(road) != 0) | (np.diff(pos // length) != 0)]) - 1


def window(x: np.ndarray, road: np.ndarray, half: int = 2) -> np.ndarray:
    """Sum over neighbouring stretches of the same road (half=2 gives 500 m)."""
    x = np.asarray(x, float)
    w = x.copy()
    for o in range(1, half + 1):
        same = road[o:] == road[:-o]
        w[o:] += np.where(same, x[:-o], 0.0)
        w[:-o] += np.where(same, x[o:], 0.0)
    return w
