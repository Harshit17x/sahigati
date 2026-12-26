"""Group scored road points into work sites, each with a diagnosis and a costed order."""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

from . import geometry as g
from . import model as md
from . import speeds as sp
from . import treatments as tr
from .context import runs
from .features import bend_speeds
from .network import CLASSES

# safe speeds from the Indian codes, km/h
SAFE = {"village": 40.0, "junction": 50.0, "bus_stop": 40.0, "school": 30.0, "rail": 30.0}
VILLAGE_HOUSES = 6.0     # houses facing the road per 100 m
VILLAGE_MIN = 15         # points: a village street is at least 150 m long
VILLAGE_BRIDGE = 15      # points: gaps up to 150 m stay in the same village
JOIN = 5                 # points: hazards within 50 m belong to one site
SERIES = 15              # points: bends within 150 m of each other are treated together
LONGEST = 100            # points: 1 km, the longest calming zone IRC:99 cl. 4.2 asks for
OWNER = 45.0             # m: a junction belongs to the higher-class road that passes here


def hazard_masks(F: dict) -> dict[str, np.ndarray]:
    rural = F["density"] < md.RURAL_DENSITY
    lively = F["frontage"] >= VILLAGE_HOUSES
    village = np.zeros(len(lively), bool)
    bend = F["gap_bend"] > md.BEND_GAP
    for s, e in _roads(F):
        for a, b in runs(lively[s:e], VILLAGE_BRIDGE):
            if b - a + 1 >= VILLAGE_MIN:
                village[s + a : s + b + 1] = True
        for a, b in runs(bend[s:e], SERIES):
            bend[s + a : s + b + 1] = True
    return {
        "village": village & rural,
        "junction": (F["side_major"] | F["side_district"] | F["side_village"]) & rural,
        "bus_stop": F["bus_stop"] & rural, "school": F["school"] & rural, "rail": F["rail"] & rural,
        "bend": bend & rural,
    }


def _roads(F: dict):
    s = np.flatnonzero(np.r_[True, np.diff(F["road"]) != 0])
    return zip(s, np.r_[s[1:], len(F["road"])])


def _groups(xy: np.ndarray, radius: float) -> int:
    """How many separate places a handful of map points stand for."""
    left, n = list(range(len(xy))), 0
    while left:
        near = np.hypot(*(xy[left] - xy[left[0]]).T) <= radius
        left = [k for k, q in zip(left, near) if not q]
        n += 1
    return n


def side_roads(xy: np.ndarray, arms: np.ndarray, line: np.ndarray, divided: bool) -> int:
    """Side roads that join at one site.

    At a gap in the median the crossing road touches both carriageways, so the
    short link between them is counted twice over and has to be taken out.
    """
    left, n = list(range(len(xy))), 0
    while left:
        near = np.hypot(*(xy[left] - xy[left[0]]).T) <= 40.0
        here = [k for k, q in zip(left, near) if q]
        left = [k for k, q in zip(left, near) if not q]
        total = int(arms[here].sum())
        n += total - 2 if divided and total >= 3 and len(set(line[here])) > 1 else total
    return n


def build(p: dict, F: dict, deaths: np.ndarray, class_rate: dict[int, float]) -> list[dict]:
    """`deaths` is expected deaths a year at every point; `class_rate` is the average per km."""
    M = hazard_masks(F)
    P, cls = F["xy"], F["cls"]
    rank = np.asarray(p["junction_rank"])
    use = rank >= 1
    nodes, narms = p["junction_xy"][use], np.asarray(p["junction_arms"])[use]
    _, near = cKDTree(P).query(nodes, k=12, distance_upper_bound=OWNER, workers=-1)
    owner = np.where(near < len(P), np.r_[cls, 99][np.minimum(near, len(P))], 99).min(1)
    line = np.r_[F["road"], -1][np.minimum(near[:, 0], len(P))]
    tree = {"node": cKDTree(nodes)} | {k: cKDTree(v) for k, v in p["places"].items() if len(v)}
    reach = {"bus_stop": 60.0, "school": 120.0, "rail": 60.0}
    place_names = [n[0] for n in p["names"]]
    name_tree = cKDTree(np.array([n[1:] for n in p["names"]]))
    any_hazard = np.logical_or.reduce(list(M.values()))
    speed_safe = safe_speed(F, M)

    found = []
    for s, e in _roads(F):
        r = int(F["road"][s])
        road = p["roads"][r]
        curves = None
        for a, b in runs(any_hazard[s:e], JOIN):
            parts = max(1, int(np.ceil((b - a + 1) / LONGEST)))
            for q in np.array_split(np.arange(a, b + 1), parts):
                i0, i1 = s + int(q[0]), s + int(q[-1])
                pts = P[i0 : i1 + 1]
                ids = sorted({k for near in tree["node"].query_ball_point(pts[::2], 40.0) for k in near})
                ids = [k for k in ids if owner[k] >= cls[i0]]
                arms = side_roads(nodes[ids], narms[ids], line[ids], road.divided) if ids else 0
                count = {}
                for k, m in reach.items():
                    near = {j for w in tree[k].query_ball_point(pts[::3], m) for j in w} if k in tree and M[k][i0 : i1 + 1].any() else set()
                    count[k] = _groups(p["places"][k][sorted(near)], 80.0) if near else 0
                bends = []
                if M["bend"][i0 : i1 + 1].any():
                    if curves is None:
                        _, into, _, curves = bend_speeds(road)
                    for c in curves:
                        gap = float(np.max(F["v_in"][s + c.i0 : s + c.i1 + 1]) - c.v_safe)
                        if s + c.apex >= i0 and s + c.apex <= i1 and gap > md.BEND_GAP:
                            bends.append(dict(radius=c.radius, length=(c.i1 - c.i0 + 1) * road.step, safe=c.v_safe, gap=gap, turn=c.turn, at=s + c.apex, first=s + c.i0, last=s + c.i1))
                has_village = bool(M["village"][i0 : i1 + 1].mean() > 0.3)
                if not (has_village or arms or bends or any(count.values())):
                    continue
                found.append(_site(p, F, road, r, i0, i1, has_village, arms, count, bends, deaths, class_rate, speed_safe))
    found = _pair_carriageways(found, F)
    for x in found:
        _price(x)
    d, at = name_tree.query(np.array([[x["x"], x["y"]] for x in found]))
    for x, dd, k in zip(found, d, at):
        x["near"] = place_names[k] if dd <= 2500 else ""
        x["near_m"] = int(dd) if dd <= 2500 else None
    found.sort(key=lambda x: -x["saved"] / x["cost"])
    for n, x in enumerate(found, 1):
        x["rank"] = n
    return found


def safe_speed(F: dict, M: dict) -> np.ndarray:
    v = np.where(F["divided"], sp.LEGAL_DIVIDED, sp.LEGAL_OTHER).astype(float)
    for k, s in SAFE.items():
        v = np.where(M[k], np.minimum(v, s), v)
    return np.minimum(v, np.where(M["bend"], F["v_bend"], 999.0))


def _site(p, F, road, r, i0, i1, has_village, arms, count, bends, deaths, class_rate, speed_safe) -> dict:
    kinds = [k for k, on in (("village", has_village), ("junction", arms and not has_village), ("school", count["school"] and not has_village),
                             ("bus_stop", count["bus_stop"] and not count["school"] and not has_village), ("bend", bends), ("rail", count["rail"])) if on]
    here, km = float(deaths[i0 : i1 + 1].sum()), float(F["km"][i0 : i1 + 1].sum())
    mid = (i0 + i1) // 2 if not (len(kinds) == 1 and bends) else min((b["at"] for b in bends), key=lambda k: F["v_bend"][k])
    return dict(
        road=r, i0=i0, i1=i1, cls=CLASSES[int(F["cls"][i0])], label=road.label, divided=road.divided, kinds=kinds, x=float(F["xy"][mid, 0]), y=float(F["xy"][mid, 1]),
        metres=round((i1 - i0 + 1) * road.step), houses=float(F["frontage"][i0 : i1 + 1].mean()), arms=arms, bus_stops=count["bus_stop"], schools=count["school"], rail=count["rail"],
        bends=[{k: (round(v, 1) if isinstance(v, float) else v) for k, v in b.items()} for b in bends],
        arrive=round(float(np.max(F["v_in"][i0 : i1 + 1]))), safe=min([SAFE[k] for k in kinds if k in SAFE] + [b["safe"] for b in bends]),
        deaths=here, times=here / max(km * class_rate[int(F["cls"][i0])], 1e-9), parts=1)


def _price(x: dict) -> None:
    """Write the work order, its cost and what it should prevent."""
    lanes, ways = (2, x["parts"]) if x["divided"] else (1, 2)     # lanes each way; directions that need signs
    k, order = x["kinds"], []
    if "village" in k:
        order += tr.village(x["arrive"], ways, lanes, x["metres"], x["arms"], x["bus_stops"] + x["schools"])
    elif "junction" in k:
        order += tr.junction(x["arrive"], ways, lanes, x["arms"])
    if "school" in k or "bus_stop" in k:
        order += tr.stop(x["arrive"], ways, lanes, "school" in k)
    for b in x["bends"]:
        order += tr.bend(b["safe"] + b["gap"], 1 if x["divided"] else 2, lanes, b["radius"], b["length"], b["safe"])
    if "rail" in k:
        order += tr.rail(x["arrive"], ways, lanes)
    x["order"] = _merge_lines(order)
    x["cost"] = tr.total(x["order"])
    x["effect"] = max((tr.EFFECT[{"school": "stop", "bus_stop": "stop"}.get(q, q)][0] for q in k if q != "rail"), default=0.0)
    x["saved_published"] = x["deaths"] * x["effect"]
    x["saved"] = x["saved_published"] * tr.CAUTION
    x["safe"] = int(x["safe"] // 5 * 5)


def _merge_lines(order: list[dict]) -> list[dict]:
    """Add up identical items so an order has one row per thing to buy."""
    out: dict = {}
    for l in order:
        k = (l["item"], l["where"])
        if k in out:
            out[k]["qty"] = round(out[k]["qty"] + l["qty"], 1)
            out[k]["amount"] += l["amount"]
        else:
            out[k] = dict(l)
    return list(out.values())


def _pair_carriageways(found: list[dict], F: dict) -> list[dict]:
    """A divided highway is drawn as two lines. Join the two halves of each site."""
    div = [k for k, x in enumerate(found) if x["divided"]]
    if not div:
        return found
    pts, own = [], []
    for k in div:
        q = F["xy"][found[k]["i0"] : found[k]["i1"] + 1 : 3]
        pts.append(q); own.append(np.full(len(q), k))
    pts, own = np.concatenate(pts), np.concatenate(own)
    pairs = cKDTree(pts).query_pairs(45.0, output_type="ndarray")
    a, b = own[pairs[:, 0]], own[pairs[:, 1]]
    m = a != b
    key, n = np.unique(np.sort(np.column_stack([a[m], b[m]]), axis=1), axis=0, return_counts=True)
    taken, gone = set(), set()
    for (i, j), _ in sorted(zip(map(tuple, key), n), key=lambda t: -t[1]):
        A, B = found[i], found[j]
        if i in taken or j in taken or A["road"] == B["road"] or A["cls"] != B["cls"]:
            continue
        taken |= {i, j}
        gone.add(j)
        A["deaths"] += B["deaths"]
        for k in ("arms", "bus_stops", "schools", "rail", "arrive"):
            A[k] = max(A[k], B[k])
        A["times"] = (A["times"] + B["times"]) / 2
        A["bends"] = A["bends"] + B["bends"]
        kinds = set(A["kinds"]) | set(B["kinds"])
        if "village" in kinds:
            kinds -= {"junction", "school", "bus_stop"}      # the village order already covers them
        A["kinds"] = sorted(kinds, key=("village", "junction", "school", "bus_stop", "bend", "rail").index)
        A["safe"], A["parts"] = min(A["safe"], B["safe"]), 2
        A["other"] = (B["i0"], B["i1"])
    return [x for k, x in enumerate(found) if k not in gone]
