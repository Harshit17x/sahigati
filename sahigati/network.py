"""Read an OpenStreetMap extract and build continuous, classified roads."""
from __future__ import annotations

import pickle
import re
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely import linestrings
from shapely.ops import linemerge

from .geometry import STEP, resample

W, S, E, N = 0, 1, 2, 3
CLASSES = ("NH", "SH", "MDR", "ODR", "VR")
CLASS_NAME = {
    "NH": "National Highway", "SH": "State Highway", "MDR": "Major District Road",
    "ODR": "Other District Road", "VR": "Village road",
}
_BY_HIGHWAY = {"motorway": "NH", "trunk": "NH", "primary": "SH", "secondary": "MDR",
               "tertiary": "ODR", "unclassified": "VR"}
_MAIN = set(_BY_HIGHWAY)
_ALL_ROADS = _MAIN | {h + "_link" for h in ("motorway", "trunk", "primary", "secondary", "tertiary")}
_MINOR = {"residential", "living_street", "service", "track"}
_TAGS = ("highway", "ref", "name", "oneway", "lanes", "maxspeed", "bridge", "junction")
_POI_AMENITY = {"school", "college", "hospital", "clinic", "marketplace", "bus_station", "fuel"}
_POI_PLACE = {"city", "town", "village", "hamlet"}


def extract_osm(pbf: str, out: str, bbox: tuple[float, float, float, float]) -> str:
    """Pull roads, side roads and roadside places out of a .osm.pbf file."""
    import osmium

    w, s, e, n = bbox
    inside = lambda x, y: w <= x <= e and s <= y <= n
    roads, minor, pois = [], [], []
    keys = osmium.filter.KeyFilter("highway", "amenity", "place", "railway")
    for o in osmium.FileProcessor(pbf).with_locations().with_filter(keys):
        t = o.tags
        if o.is_node():
            kind = None
            if t.get("amenity") in _POI_AMENITY:
                kind = t.get("amenity")
            elif t.get("highway") in ("bus_stop", "crossing"):
                kind = t.get("highway")
            elif t.get("place") in _POI_PLACE:
                kind = "place:" + t.get("place")
            elif t.get("railway") == "level_crossing":
                kind = "level_crossing"
            if kind and inside(o.lon, o.lat):
                pois.append((kind, o.lon, o.lat, t.get("name:en") or t.get("name") or ""))
            continue
        if not o.is_way():
            continue
        h, a = t.get("highway"), t.get("amenity")
        if h not in _ALL_ROADS and h not in _MINOR and a not in _POI_AMENITY:
            continue
        c = [(q.lon, q.lat, q.ref) for q in o.nodes if q.location.valid()]
        if len(c) < 2 or not inside(c[0][0], c[0][1]):
            continue
        refs = np.array([q[2] for q in c], np.int64)
        xy = np.array([q[:2] for q in c])
        if h in _ALL_ROADS:
            roads.append((o.id, {k: t.get(k) for k in _TAGS if t.get(k)}, xy, refs))
        elif h in _MINOR:
            minor.append((h, refs))
        else:
            pois.append((a, *xy.mean(0), t.get("name:en") or t.get("name") or ""))
    with open(out, "wb") as fh:
        pickle.dump(dict(roads=roads, minor=minor, pois=pois), fh, protocol=5)
    return out


def road_class(tags: dict) -> str | None:
    """Administrative class. The route number wins over the drawing class."""
    h = tags.get("highway", "")
    if h not in _MAIN:
        return None
    ref = re.sub(r"[\s\-]", "", tags.get("ref", "").upper())
    if re.search(r"(^|;)N[HE]\d", ref):
        return "NH"
    if re.search(r"(^|;)SH\d", ref):
        return "SH"
    if "MDR" in ref:
        return "MDR"
    return _BY_HIGHWAY[h]


def road_label(tags: dict) -> str:
    """Short public label such as NH16, SH22 or the road's name."""
    ref = re.sub(r"[\s\-]", "", tags.get("ref", "")).split(";")[0]
    return ref or tags.get("name", "")


@dataclass
class Road:
    """One continuous road, sampled every STEP metres in projected metres."""

    cls: str
    label: str
    divided: bool
    xy: np.ndarray
    step: float = STEP
    extra: dict = field(default_factory=dict)

    @property
    def length_km(self) -> float:
        """Centre-line length. A divided road is drawn once per direction, so halve it."""
        return (len(self.xy) - 1) * self.step / 1000.0 * (0.5 if self.divided else 1.0)


def build_roads(data: dict, epsg: int, classes=CLASSES, min_len: float = 120.0) -> list[Road]:
    """Join map pieces that share a number and touch end to end, then resample."""
    tf = Transformer.from_crs(4326, epsg, always_xy=True)
    groups = defaultdict(list)
    for _id, tags, ll, _refs in data["roads"]:
        cls = road_class(tags)
        if cls not in classes or tags.get("junction") in ("roundabout", "circular"):
            continue
        one = tags.get("oneway") in ("yes", "1", "true", "-1") or tags.get("highway") == "motorway"
        xy = np.column_stack(tf.transform(ll[:, 0], ll[:, 1]))
        if tags.get("oneway") == "-1":
            xy = xy[::-1]
        groups[(cls, road_label(tags), one)].append(xy)
    out: list[Road] = []
    for (cls, label, one), parts in groups.items():
        merged = linemerge([linestrings(p) for p in parts if len(p) > 1], directed=one) if len(parts) > 1 else linestrings(parts[0])
        for line in getattr(merged, "geoms", [merged]):
            if line.length < min_len:
                continue
            p = resample(np.asarray(line.coords)[:, :2])
            step = line.length / max(len(p) - 1, 1)
            for part in split_at_u_turns(p) if one else [p]:
                if (len(part) - 1) * step >= min_len:
                    out.append(Road(cls, label, one, part, step))
    return without_ramps(out)


def without_ramps(roads: list[Road], every: int = 5, long: float = 3000.0) -> list[Road]:
    """Leave out ramps, U-turn loops and service roads.

    A one-way line is half of a divided highway only if the other half runs
    beside it. A short one with no partner is a ramp or a loop. A line that
    keeps within 50 m of a more important road is that road's service road.
    """
    if not any(r.divided for r in roads):
        return roads
    P = [r.xy[::every] for r in roads]
    n = np.array([len(p) for p in P])
    own = np.repeat(np.arange(len(roads)), n)
    h = np.concatenate([np.gradient(p, axis=0) if len(p) > 1 else np.zeros_like(p) for p in P])
    h /= np.maximum(np.hypot(*h.T), 1e-9)[:, None]
    P = np.concatenate(P)
    cls = np.array([CLASSES.index(r.cls) for r in roads])[own]
    one = np.array([r.divided for r in roads])[own]
    group = np.unique([f"{r.cls}|{r.label}" for r in roads], return_inverse=True)[1][own]
    a, b = cKDTree(P).query_pairs(80.0, output_type="ndarray").T
    apart = (own[a] != own[b]) | (np.abs(a - b) > 6)
    a, b = a[apart], b[apart]
    cos, gap = (h[a] * h[b]).sum(1), np.hypot(*(P[a] - P[b]).T)
    partner, served = np.zeros(len(P), bool), np.zeros(len(P), bool)
    m = one[a] & one[b] & (group[a] == group[b]) & (cos < -0.7)
    partner[a[m]] = partner[b[m]] = True
    m = (np.abs(cos) > 0.9) & (gap < 50.0)
    served[a[m & (cls[b] < cls[a])]] = True
    served[b[m & (cls[a] < cls[b])]] = True
    share = lambda x: np.bincount(own, x, len(roads)) / n
    has_partner, is_served = share(partner), share(served)
    return [r for r, p, s in zip(roads, has_partner, is_served)
            if s <= 0.6 and not (r.divided and p < 0.5 and len(r.xy) * r.step < long)]


def split_at_u_turns(p: np.ndarray, reach: int = 3) -> list[np.ndarray]:
    """Cut a one-way line where it doubles back within 60 m.

    Where a divided highway ends, its two carriageways meet at one map point, so
    joining pieces end to end runs up one side and back down the other. No driver
    makes that turn, and left alone it would look like a very sharp bend.
    """
    if len(p) < 2 * reach + 1:
        return [p]
    a, b = p[reach:-reach] - p[: -2 * reach], p[2 * reach :] - p[reach:-reach]
    cos = (a * b).sum(1) / np.maximum(np.hypot(*a.T) * np.hypot(*b.T), 1e-9)
    back = np.flatnonzero(cos < -0.5)          # turned through more than 120 degrees
    if not len(back):
        return [p]
    groups = np.split(back, np.flatnonzero(np.diff(back) > 2 * reach) + 1)
    cuts = [int(g[np.argmin(cos[g])]) + reach for g in groups]
    return [p[i : j + 1] for i, j in zip([0] + cuts, cuts + [len(p) - 1])]


def junctions(data: dict, epsg: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Places where three or more road arms meet.

    Returns coordinates (n, 2), the rank of the best side road there
    (5 = NH, 4 = SH, 3 = MDR, 2 = ODR, 1 = village road, 0 = lane or track) and
    how many side-road arms the point has. Slip lanes do not count as side roads.
    The two most important arms are the through road; the third arm is the side
    road. Counting arms (not map pieces) matters because one highway is often
    drawn as two pieces that happen to meet at a farm lane.
    """
    rank = {c: 5 - i for i, c in enumerate(CLASSES)}
    refs, arms, ranks, xs, ys = [], [], [], [], []
    for _id, tags, ll, r in data["roads"]:
        a = np.full(len(r), 2); a[0] = a[-1] = 1
        refs.append(r); arms.append(a); xs.append(ll[:, 0]); ys.append(ll[:, 1])
        ranks.append(np.full(len(r), rank.get(road_class(tags), -1)))      # -1: slip lane
    main_ref = np.concatenate(refs)
    for _h, r in data["minor"]:
        a = np.full(len(r), 2); a[0] = a[-1] = 1
        refs.append(r); arms.append(a); ranks.append(np.zeros(len(r), int))
    refs, arms, ranks = map(np.concatenate, (refs, arms, ranks))
    order = np.lexsort((-ranks, refs))
    refs, arms, ranks = refs[order], arms[order], ranks[order]
    start = np.r_[0, np.flatnonzero(np.diff(refs)) + 1]
    node = np.repeat(np.arange(len(start)), np.diff(np.r_[start, len(refs)]))
    cum = np.cumsum(arms)
    cum -= np.r_[0, cum[start[1:] - 1]][node]          # arms counted so far at this node
    third = np.flatnonzero((cum >= 3) & (cum - arms < 3))  # the entry holding the third arm
    jref, jrank = refs[third], ranks[third]
    real = np.bincount(node, np.where(ranks >= 1, arms, 0)).astype(int)
    jarms = np.maximum(real[node[third]] - 2, 1)
    uniq, first = np.unique(main_ref, return_index=True)
    keep = np.isin(jref, uniq) & (jrank >= 0)
    pos = first[np.searchsorted(uniq, jref[keep])]
    tf = Transformer.from_crs(4326, epsg, always_xy=True)
    xy = tf.transform(np.concatenate(xs)[pos], np.concatenate(ys)[pos])
    return np.column_stack(xy), jrank[keep], jarms[keep]
