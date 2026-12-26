"""From a region pack to ranked, costed sites."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import features as ft
from . import model as md
from . import segments as sg
from . import sites as st
from .network import CLASSES

ANCHOR_FILE = Path(__file__).with_name("anchor_odisha.json")

# Road Accidents in India 2024, MoRTH: Annexures 10, 15, 19 and 39 (deaths, Odisha)
OFFICIAL = {"NH": 2358, "SH": 1163, "other": 2621, "all": 6142, "rural": 4426, "urban": 1716}


def score(p: dict) -> tuple[dict, dict, np.ndarray, np.ndarray]:
    """Features, 100 m stretches, stretch number of each point, relative rate of each stretch."""
    F = ft.point_features(p["roads"], p["junction_xy"], p["junction_rank"], p["places"], p["buildings"])
    seg, sid = sg.to_segments(F)
    return F, seg, sid, md.rate(seg, md.load())


def anchor(seg: dict, rate: np.ndarray, official: dict = OFFICIAL) -> dict:
    """Scale the model so state totals for each road class match the official count.

    The official rural share is applied to NH and SH alike. MDR deaths are not
    published on their own, so MDR keeps the MDR-to-SH ratio measured in Karnataka.
    """
    rural = seg["density"] < md.RURAL_DENSITY
    share = official["rural"] / official["all"]
    raw = {c: float((rate * seg["km"])[rural & (seg["cls"] == i)].sum()) for i, c in enumerate(CLASSES[:3])}
    k = {"NH": official["NH"] * share / raw["NH"], "SH": official["SH"] * share / raw["SH"]}
    k["MDR"] = k["SH"]
    km = {c: float(seg["km"][rural & (seg["cls"] == i)].sum()) for i, c in enumerate(CLASSES[:3])}
    return dict(scale=k, rural_km=km, deaths={c: raw[c] * k[c] for c in raw}, per_km={c: raw[c] * k[c] / km[c] for c in raw})


def expected_deaths(F: dict, seg: dict, sid: np.ndarray, rate: np.ndarray, a: dict) -> np.ndarray:
    """Expected deaths a year at every 10 m point of rural road."""
    k = np.array([a["scale"][c] for c in CLASSES[:3]])
    per_point = rate * k[seg["cls"]] * (seg["density"] < md.RURAL_DENSITY)
    return per_point[sid] * F["km"]


def run(p: dict, a: dict | None = None) -> dict:
    F, seg, sid, rate = score(p)
    a = a or json.loads(ANCHOR_FILE.read_text(encoding="utf-8"))
    d = expected_deaths(F, seg, sid, rate, a)
    found = st.build(p, F, d, {i: a["per_km"][c] for i, c in enumerate(CLASSES[:3])})
    return dict(F=F, seg=seg, sid=sid, rate=rate, deaths=d, sites=found, anchor=a)
