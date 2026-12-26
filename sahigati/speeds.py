"""Approach speed and speed gap.

A bend is dangerous when it surprises the driver. The same 40 km/h bend is far
worse after two straight kilometres than after another 40 km/h bend. We model
the speed a vehicle carries into each point and compare it with the safe speed.
This is the "design consistency" idea of Lamm et al., applied to open map data.
"""
from __future__ import annotations

import numpy as np

# km/h. Legal maxima for cars, MoRTH notification S.O. 1522(E), 6 April 2018:
# 100 on divided roads with four or more lanes, 70 on all other roads.
LEGAL_DIVIDED = 100.0
LEGAL_OTHER = 70.0

ACCEL = 0.50   # m/s^2, ordinary acceleration out of a bend


def approach_profile(v_safe: np.ndarray, v_free: float, step: float, accel: float = ACCEL) -> np.ndarray:
    """Speed carried into each point (km/h) by a driver who has had no warning.

    The driver leaves each slow point at its safe speed and speeds up gently
    until the free speed is reached. No braking is assumed before a hazard,
    because the question is what happens when the hazard comes as a surprise.

    v^2 grows by 2*a*ds per step, so the profile is a running minimum of
    (v_safe^2 - 2*a*s) shifted back by 2*a*s. That avoids a Python loop.
    """
    v_safe = np.asarray(v_safe, float)
    n = len(v_safe)
    top = (v_free / 3.6) ** 2
    if n == 0:
        return v_safe
    gain = 2.0 * accel * step * np.arange(n)
    floor = np.minimum.accumulate((np.minimum(v_safe, v_free) / 3.6) ** 2 - gain)
    v2 = np.full(n, top)
    v2[1:] = np.minimum(top, floor[:-1] + gain[1:])
    return np.sqrt(v2) * 3.6
