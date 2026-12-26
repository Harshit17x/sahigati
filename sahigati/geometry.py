"""Road shape -> curve radius -> safe speed.

IRC:73 gives engineers the minimum radius for a design speed:

    R = V^2 / (127 * (e + f))      e = 0.07 superelevation, f = 0.15 side friction

SahiGati runs the same equation backwards. It measures R from the map and
returns the speed the curve was effectively built for.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

STEP = 10.0          # metres between samples along a road
HALF_CHORD = 40.0    # metres either side used to fit the three-point circle
E_MAX = 0.07         # IRC:73 maximum superelevation, plain and rolling terrain
F_SIDE = 0.15        # IRC:73 design side friction
R_CURVE = 360.0      # m, IRC:73 radius for 100 km/h: anything flatter is "straight"
MIN_DEFLECTION = 15.0  # degrees; smaller kinks are usually map-drawing noise
SHARP_TURN = 40.0      # degrees; a short bend that turns this much is measured again
SHORT_ARC = 100.0      # m, shorter than this an 80 m chord cuts the corner


@dataclass
class Curve:
    """One horizontal curve on a road. i0..i1 index the resampled points."""

    i0: int
    i1: int
    apex: int
    radius: float       # m, tightest sustained radius
    deflection: float   # degrees turned through, always positive
    turn: str           # "left" or "right" in the direction the line is drawn
    v_safe: float       # km/h


def resample(xy: np.ndarray, step: float = STEP) -> np.ndarray:
    """Return points at equal spacing (about `step` metres) along a polyline."""
    xy = np.asarray(xy, float)
    d = np.hypot(*np.diff(xy, axis=0).T)
    xy = xy[np.r_[True, d > 0.05]]
    if len(xy) < 2:
        return xy
    s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
    q = np.linspace(0.0, s[-1], max(int(round(s[-1] / step)), 1) + 1)
    return np.c_[np.interp(q, s, xy[:, 0]), np.interp(q, s, xy[:, 1])]


def curvature(p: np.ndarray, step: float = STEP, half_chord: float = HALF_CHORD) -> np.ndarray:
    """Signed curvature (1/m, left positive) from a circle through three points."""
    n, k = len(p), int(round(half_chord / step))
    out = np.zeros(n)
    if n < 2 * k + 1:
        return out
    a, b, c = p[: n - 2 * k], p[k : n - k], p[2 * k :]
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    prod = np.hypot(*(b - a).T) * np.hypot(*(c - b).T) * np.hypot(*(c - a).T)
    out[k : n - k] = 2.0 * cross / np.maximum(prod, 1e-9)
    # 30 m moving average: removes single-vertex spikes, keeps real bends
    return np.convolve(np.pad(out, 1, mode="edge"), np.ones(3) / 3.0, mode="valid")


def speed_for_radius(radius, e: float = E_MAX, f: float = F_SIDE):
    """IRC:73 run in reverse: safe speed in km/h for a curve radius in metres."""
    return np.sqrt(127.0 * np.asarray(radius, float) * (e + f))


def radius_for_speed(v_kmh, e: float = E_MAX, f: float = F_SIDE):
    """IRC:73 as published: minimum radius in metres for a design speed in km/h."""
    return np.asarray(v_kmh, float) ** 2 / (127.0 * (e + f))


def _short_radius(p: np.ndarray, i: int, j: int, side: float, step: float) -> float:
    """Radius from a 40 m chord, for hairpins and tight corners."""
    a = max(i - 6, 0)
    k = side * curvature(p[a : j + 7], step, half_chord=HALF_CHORD / 2)
    return 1.0 / max(float(np.convolve(k, np.ones(2) / 2, mode="valid").max()), 1e-6)


def find_curves(p: np.ndarray, step: float = STEP) -> list[Curve]:
    """Group consecutive bending points into curves and rate each one."""
    k = curvature(p, step)
    bend = np.abs(k) >= 1.0 / R_CURVE
    sign = np.sign(k)
    out: list[Curve] = []
    i, n = 0, len(k)
    while i < n:
        if not bend[i]:
            i += 1
            continue
        j = i
        # extend while bending the same way, bridging gaps of up to 20 m
        while j + 1 < n and (
            (bend[j + 1] and sign[j + 1] == sign[i])
            or (j + 3 < n and np.any(bend[j + 2 : j + 4] & (sign[j + 2 : j + 4] == sign[i])))
        ):
            j += 1
        seg = np.abs(k[i : j + 1])
        turned = float(np.degrees(np.sum(seg) * step))
        if turned >= MIN_DEFLECTION:
            w = min(3, len(seg))
            sustained = np.convolve(seg, np.ones(w) / w, mode="valid")
            r = 1.0 / float(sustained.max())
            if turned >= SHARP_TURN and r * np.radians(turned) < SHORT_ARC:
                r = min(r, _short_radius(p, i, j, sign[i], step))
            out.append(
                Curve(i, j, i + int(np.argmax(sustained)) + w // 2, r, turned,
                      "left" if sign[i] > 0 else "right", float(speed_for_radius(r)))
            )
        i = j + 1
    return out
