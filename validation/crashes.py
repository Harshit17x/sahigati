"""Read the Karnataka police crash table and place each crash on a road.

Source: Karnataka State Police accident reports 2016-2023, shared for the KSP
Datathon 2024 and mirrored in a public GPL-3.0 repository (see CREDITS.md).
Only these columns are read: year, severity, rural or urban, spot type, weather,
road surface, collision type and coordinates. Raw records are never copied into this project.
"""
from __future__ import annotations

import zipfile

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

COLS = ["Year", "Severity", "Accident_Location", "Accident_SubLocation", "Accident_Spot",
        "Road_Character", "Road_Type", "Weather", "Surface_Condition", "Collision_Type", "Collision_TypeB",
        "Latitude", "Longitude"]
RAIN = ("Light Rain", "Heavy Rain", "Flooding of Slipways/Rivulets", "Hail or Sleet")
WET = ("Wet", "Muddy", "Flooded")
CLEAR = ("Clear", "Fine")
WALKING = ("Hit pedestrian", "Hit bicyclist", "Hit pedal cyclist", "Hit puchcart")
ALONE = ("Skidding or Self accident", "Overturning", "Run Off Road", "Hit fixed object")
MAX_SNAP = 40.0  # metres from the centre line


def load(zip_path: str) -> pd.DataFrame:
    z = zipfile.ZipFile(zip_path)
    name = next(i for i in z.namelist() if i.endswith(".csv") and not i.startswith("__MACOSX"))
    with z.open(name) as fh:
        d = pd.read_csv(fh, usecols=COLS, encoding="cp1252", encoding_errors="replace", low_memory=False)
    total = len(d)
    d["Latitude"] = pd.to_numeric(d.Latitude, errors="coerce")
    d["Longitude"] = pd.to_numeric(d.Longitude, errors="coerce")
    d = d[d.Latitude.between(11.5, 18.6) & d.Longitude.between(74, 78.7)].copy()
    d.attrs["total"] = total
    d["fatal"] = d.Severity.eq("Fatal")
    d["ksi"] = d.Severity.isin(["Fatal", "Grievous Injury"])
    return d.reset_index(drop=True)


def snap(d: pd.DataFrame, xy: np.ndarray, epsg: int) -> pd.DataFrame:
    """Attach the nearest road point (index `i`) and its distance."""
    tf = Transformer.from_crs(4326, epsg, always_xy=True)
    c = np.column_stack(tf.transform(d.Longitude.to_numpy(), d.Latitude.to_numpy()))
    dist, i = cKDTree(xy).query(c, workers=-1)
    return d.assign(d=dist, i=i)


def observed_expected(mask, idx, start, end, window: int = 300, boot: int = 400, seed: int = 0):
    """Share of crashes inside a zone against the share of nearby road inside it.

    Every crash is compared only with points on the same road within 3 km, so
    traffic volume, police station and road class cancel out.
    Returns (crashes in zone, share of crashes, ratio, low, high).
    """
    mask = np.asarray(mask, bool)
    c = np.r_[0, np.cumsum(mask)]
    a = np.maximum(idx - window, start[idx])
    b = np.minimum(idx + window + 1, end[idx])
    n = b - a
    ok = n >= 100
    o = mask[idx][ok].astype(float)
    e = ((c[b] - c[a]) / n)[ok]
    rng = np.random.default_rng(seed)
    r = o.sum() / max(e.sum(), 1e-9)
    s = [o[j].sum() / max(e[j].sum(), 1e-9) for j in (rng.integers(0, len(o), len(o)) for _ in range(boot))]
    lo, hi = np.percentile(s, [2.5, 97.5])
    return int(o.sum()), float(o.mean()), float(r), float(lo), float(hi)


def shift_along(idx, start, end, points: int):
    """Move crashes along their own road; used for the placebo test."""
    j = idx + points
    back = j >= end[idx]
    j[back] = idx[back] - points
    good = (j >= start[idx]) & (j < end[idx])
    return j[good]
