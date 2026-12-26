"""Score all of Odisha and write the data files the offline app reads.

    python tools/export_app.py --raw <raw downloads> --work <work folder>

Writes app/data/index.js (whole state), app/data/d_<district>.js (30 files),
results/odisha_sites.csv, and the anchor used by every later run.
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import pickle
import re
import sys
import time
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sahigati import engine, pack  # noqa: E402
from sahigati import sites as st  # noqa: E402
from sahigati import treatments as tr  # noqa: E402
from sahigati.network import CLASSES  # noqa: E402

LON0, LAT0 = 84.4, 20.3
KX, KY = 111320.0 * np.cos(np.radians(LAT0)), 110650.0   # metres per degree
KINDS = ("village", "junction", "bend", "bus_stop", "school", "rail")
# deaths in 2024 as reported for the district (OdishaBytes, 21 Aug 2025); never used to fit anything
CHECK = ("Ganjam", {"NH": 171, "SH": 110})

b64 = lambda a, t: base64.b64encode(np.ascontiguousarray(a, dtype=t).tobytes()).decode()
slug = lambda s: re.sub(r"[^a-z]+", "_", s.lower()).strip("_")


def local(lonlat) -> np.ndarray:
    a = np.asarray(lonlat, float)
    return np.column_stack([(a[:, 0] - LON0) * KX, (a[:, 1] - LAT0) * KY])


def delta(xy) -> list[int]:
    """First point, then steps, as whole metres: small numbers compress well."""
    q = np.round(np.asarray(xy)).astype(int)
    keep = np.r_[True, np.any(np.diff(q, axis=0) != 0, axis=1)]
    q = q[keep]
    return np.vstack([q[:1], np.diff(q, axis=0)]).ravel().tolist() if len(q) else []


def simplify(xy, tol: float):
    return np.asarray(shapely.simplify(shapely.linestrings(xy), tol).coords)


def district_shapes(raw: Path):
    adm1 = json.load(open(raw / "bounds" / "adm1.geojson", encoding="utf-8"))
    state = next(shapely.geometry.shape(f["geometry"]) for f in adm1["features"] if f["properties"]["shapeName"] == "Odisha")
    adm2 = json.load(open(raw / "bounds" / "adm2.geojson", encoding="utf-8"))
    names, geo = [], []
    for f in adm2["features"]:
        g = shapely.geometry.shape(f["geometry"]).buffer(0)
        if state.contains(g.representative_point()):
            names.append(f["properties"]["shapeName"].strip())
            geo.append(g)
    return names, geo


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--work", required=True)
    a = ap.parse_args()
    raw, work, t0 = Path(a.raw), Path(a.work), time.time()
    log = lambda m: print(f"[{time.time() - t0:4.0f}s] {m}", flush=True)
    out = ROOT / "app" / "data"
    out.mkdir(parents=True, exist_ok=True)
    (ROOT / "results").mkdir(exist_ok=True)

    p = pack.load(work / "odisha_pack.npz")
    km_all = sum(r.length_km for r in p["roads"])
    t1 = time.time()
    F, seg, sid, rate = engine.score(p)
    anc = engine.anchor(seg, rate)
    engine.ANCHOR_FILE.write_text(json.dumps(anc, indent=1), encoding="utf-8")
    deaths = engine.expected_deaths(F, seg, sid, rate, anc)
    S = st.build(p, F, deaths, {i: anc["per_km"][c] for i, c in enumerate(CLASSES[:3])})
    seconds = time.time() - t1
    log(f"{km_all:.0f} km scored in {seconds:.0f} s, {len(S)} sites")
    v_safe = st.safe_speed(F, st.hazard_masks(F))
    # inside a bend, show the speed the driver entered with
    v_arrive = np.where(F["v_bend"] < 199, np.maximum(F["v_in"], F["v_bend"] + F["gap_bend"]), F["v_in"])

    inv = Transformer.from_crs(p["epsg"], 4326, always_xy=True)
    L = local(np.column_stack(inv.transform(F["xy"][:, 0], F["xy"][:, 1])))
    names, geo = district_shapes(raw)
    order = np.argsort(names)
    names, geo = [names[i] for i in order], [geo[i] for i in order]
    tree = shapely.STRtree(geo)
    ll = np.column_stack(inv.transform(F["xy"][::10, 0], F["xy"][::10, 1]))
    pt, di = tree.query(shapely.points(ll), predicate="within")
    d10 = np.full(len(ll), -1)
    d10[pt] = di
    # stretches just outside every outline (river mouths, state edge) go to the nearest district
    lost = np.flatnonzero(d10 < 0)
    if len(lost):
        d10[lost] = tree.nearest(shapely.points(ll[lost]))
    dist = np.repeat(d10, 10)[: len(L)]
    for x in S:
        x["district"] = int(dist[(x["i0"] + x["i1"]) // 2])
        x["lon"], x["lat"] = (float(v) for v in inv.transform(x["x"], x["y"]))

    # ---- shared text tables
    labels, places, lines = {}, {}, {}
    idx = lambda table, key: table.setdefault(key, len(table))
    rows = []
    for x in S:
        q = [idx(lines, (l["item"], l["unit"], l["where"], l["code"])) for l in x["order"]]
        x["_order"] = [[k, l["qty"], round(l["amount"] * tr.UPLIFT)] for k, l in zip(q, x["order"])]
        x["_kind"] = sum(1 << KINDS.index(k) for k in x["kinds"])
        lx, ly = local([[x["lon"], x["lat"]]])[0]
        x["_lx"], x["_ly"] = round(lx), round(ly)
        rows.append([x["_lx"], x["_ly"], x["_kind"], x["district"], idx(labels, x["label"]), CLASSES.index(x["cls"]), idx(places, x["near"]),
                     round(x["deaths"] * 1e4), round(x["saved"] * 1e4), round(x["cost"] / 100), x["arrive"], x["safe"], x["metres"]])

    # ---- whole-state map
    base = pickle.load(open(work / "basemap.pkl", "rb"))
    state_roads = []
    for r, s, e in zip(p["roads"], F["start"][np.r_[True, np.diff(F["road"]) != 0]], F["end"][np.r_[True, np.diff(F["road"]) != 0]]):
        state_roads.append([CLASSES.index(r.cls), idx(labels, r.label), int(r.divided), delta(simplify(L[s:e], 40.0))])
    rough = shapely.coverage_simplify(geo, 0.004)
    inside = shapely.union_all(geo).buffer(0.03)
    shapely.prepare(inside)
    keep = lambda c: bool(shapely.contains_xy(inside, c[:, 0], c[:, 1]).any())
    rings = lambda g: [delta(local(np.asarray(q.exterior.coords))) for q in getattr(g, "geoms", [g]) if q.area > 1e-4]
    stats = []
    for i, n in enumerate(names):
        m, mine = dist == i, [x for x in S if x["district"] == i]
        stats.append(dict(name=n, slug=slug(n), rings=rings(rough[i]), km=round(float(F["km"][m].sum())), rural_km=round(float(F["km"][m & (F["density"] < 1000)].sum())),
                          deaths=round(float(deaths[m].sum()), 1), sites=len(mine), cost=round(sum(x["cost"] for x in mine)), saved=round(sum(x["saved"] for x in mine), 2)))
    land = shapely.union_all(geo).buffer(0.002)
    parts = lambda g, kind: [q for q in getattr(g, "geoms", [g]) if q.geom_type == kind and not q.is_empty]
    ponds = [shapely.intersection(shapely.make_valid(shapely.polygons(simplify(w, 0.0008))), land) for w in base["water"] if keep(w) and len(simplify(w, 0.0008)) > 3]
    water = [delta(local(np.asarray(q.exterior.coords))) for g in ponds for q in parts(g, "Polygon")]
    streams = [shapely.intersection(shapely.linestrings(simplify(c, 0.001)), land) for k, n, c in base["river"] if k == "river" and keep(c)]
    rivers = [delta(local(np.asarray(q.coords))) for g in streams for q in parts(g, "LineString")]
    rail = [delta(local(simplify(c, 0.0008))) for c in base["rail"] if keep(c)]
    towns = [[n, *np.round(local([[x, y]])[0]).astype(int).tolist(), int(k == "city"), pop] for k, n, x, y, pop in base["towns"] if n and shapely.contains_xy(inside, x, y)]
    rd = lambda f: json.loads((ROOT / f).read_text(encoding="utf-8"))
    kinds_count = {k: sum(k in x["kinds"] for x in S) for k in KINDS}
    here = dist == names.index(CHECK[0])
    share = engine.OFFICIAL["rural"] / engine.OFFICIAL["all"]
    check = dict(district=CHECK[0], official=CHECK[1], official_rural={c: v * share for c, v in CHECK[1].items()},
                 expected={c: float(deaths[here & (F["cls"] == CLASSES.index(c))].sum()) for c in CHECK[1]})
    log(f"check: {check}")
    index = dict(
        meta=dict(built=time.strftime("%d %B %Y"), km=round(km_all), seconds=round(seconds), sites=len(S), lon0=LON0, lat0=LAT0, kx=KX, ky=KY, kinds=KINDS, kinds_count=kinds_count,
                  classes=CLASSES[:3], official=engine.OFFICIAL, rates=tr.RATES, uplift=[tr.PRICE_RISE, tr.GST], effect={k: v for k, v in tr.EFFECT.items()}, caution=tr.CAUTION),
        districts=stats, roads=state_roads, water=water, rivers=rivers, rail=rail, towns=towns, labels=list(labels), places=list(places), sites=rows,
        lines=[list(k) for k in lines], anchor=anc, check=check, model=rd("sahigati/model.json"), ranking=rd("validation/results/ranking.json"), same_road=rd("validation/results/same_road.json"))
    dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    (out / "index.js").write_text("window.SG=" + dump(index) + ";SG.detail={};\n", encoding="utf-8")
    log(f"index.js {(out / 'index.js').stat().st_size / 1e6:.1f} MB")

    # ---- one detail file per district
    B = cKDTree(p["buildings"])
    small_xy = [np.round(local(c)) for _, c in base["small"]]
    small_mid = np.array([c[len(c) // 2] for c in small_xy])
    small_len = np.array([np.hypot(*np.ptp(c, axis=0)) for c in small_xy])
    small_tree = cKDTree(small_mid)
    ends = np.flatnonzero(np.r_[np.diff(F["road"]) != 0, True]) + 1
    begins = np.r_[0, ends[:-1]]
    missing = 0
    for i, n in enumerate(names):
        mine = [k for k, x in enumerate(S) if x["district"] == i]
        pieces, where = [], {}
        for r in np.unique(F["road"][dist == i]):
            s, e = begins[r], ends[r]
            for u, v in st.runs(dist[s:e] == i, 60):
                a0, a1 = s + u, s + v + 1
                if a1 - a0 < 3:
                    continue
                q = np.round(L[a0:a1] * 10).astype(int)
                step = np.clip(np.diff(q, axis=0), -127, 127)
                road = p["roads"][r]
                where[(int(a0), int(a1))] = len(pieces)
                pieces.append(dict(c=CLASSES.index(road.cls), l=labels[road.label], w=int(road.divided), n=int(a1 - a0), x=int(q[0, 0]), y=int(q[0, 1]),
                                   dx=b64(step[:, 0], np.int8), dy=b64(step[:, 1], np.int8), s=b64(np.round(v_safe[a0:a1]), np.uint8), a=b64(np.round(v_arrive[a0:a1]), np.uint8),
                                   h=b64(np.clip(np.round(F["frontage"][a0:a1]), 0, 255), np.uint8), r=b64(np.clip(np.round(deaths[a0:a1] / np.maximum(F["km"][a0:a1], 1e-9) * 100), 0, 255), np.uint8)))
        spans = np.array(sorted(where)) if where else np.empty((0, 2), int)
        detail, near_pts = [], []
        for k in mine:
            x = S[k]
            shared = np.minimum(spans[:, 1] - 1, x["i1"]) - np.maximum(spans[:, 0], x["i0"]) if len(spans) else np.array([-1])
            j = int(np.argmax(shared))           # a site on a district border belongs to the piece that holds most of it
            if shared[j] < 0:
                missing += 1
                continue
            a0, a1 = spans[j]
            near_pts.append(np.arange(max(x["i0"] - 25, a0), min(x["i1"] + 26, a1), 5))
            other = 0
            if "other" in x:                     # the opposite carriageway
                o0, o1 = x["other"]
                q = int(np.searchsorted(spans[:, 0], (o0 + o1) // 2, side="right") - 1)
                if q >= 0 and spans[q][0] <= o0 and o1 < spans[q][1]:
                    other = [where[tuple(int(z) for z in spans[q])], int(o0 - spans[q][0]), int(o1 - spans[q][0])]
            turn = lambda b: next(([where[tuple(int(z) for z in c)], int(b["first"] - c[0]), int(b["last"] - c[0])] for c in spans if c[0] <= b["first"] and b["last"] < c[1]), None)
            detail.append([k, where[(int(a0), int(a1))], int(max(x["i0"] - a0, 0)), int(min(x["i1"], a1 - 1) - a0), round(x["houses"], 1), x["arms"], x["bus_stops"], x["schools"], x["rail"],
                           round(x["times"], 2), x["near_m"], x["_order"], [[b["radius"], round(b["length"]), b["safe"], b["gap"], int(b["turn"] == "left"), *turn(b)] for b in x["bends"] if turn(b)], other])
        pts = np.unique(np.concatenate(near_pts)) if near_pts else np.empty(0, int)
        got = np.unique(np.concatenate([np.asarray(q, int) for q in B.query_ball_point(F["xy"][pts], 110.0)])) if len(pts) else np.empty(0, int)
        blocks = []
        if len(got):
            bl = local(np.column_stack(inv.transform(*p["buildings"][got].T)))
            o = np.lexsort((bl[:, 1], np.round(bl[:, 0] / 400)))
            blocks = delta(bl[o])
        near_small = {j for q in small_tree.query_ball_point(L[pts[::3]], 420.0) for j in q} if len(pts) else set()
        site_tree = cKDTree(L[pts]) if len(pts) else None
        lanes = []
        for j in sorted(near_small):
            c = small_xy[j]
            if small_len[j] > 900:   # keep only the part of a long road that reaches the site
                c = np.asarray(shapely.segmentize(shapely.linestrings(c), 60.0).coords)
                close = np.isfinite(site_tree.query(c, distance_upper_bound=450.0)[0])
                lanes += [[base["small"][j][0]] + delta(simplify(c[u : v + 1], 3.0)) for u, v in st.runs(close) if v > u]
            else:
                lanes.append([base["small"][j][0]] + delta(simplify(c, 3.0)))
        f = out / f"d_{slug(n)}.js"
        f.write_text(f"SG.detail[{json.dumps(slug(n))}]=" + dump(dict(roads=pieces, sites=detail, houses=blocks, lanes=lanes)) + ";\n", encoding="utf-8")
        if n in ("Ganjam",) or i % 8 == 0:
            log(f"{n}: {len(detail)} sites, {len(got)} houses, {len(lanes)} small roads, {f.stat().st_size / 1e6:.1f} MB")

    with open(ROOT / "results" / "odisha_sites.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow("rank district road class kinds near latitude longitude length_m arrive_kmh safe_kmh houses_per_100m side_roads bus_stops schools bends_needing_sign expected_deaths_per_year times_class_average deaths_prevented_per_year_cautious deaths_prevented_per_year_published cost_rupees_2026".split())
        for x in S:
            w.writerow([x["rank"], names[x["district"]], x["label"], x["cls"], "+".join(x["kinds"]), x["near"], f"{x['lat']:.5f}", f"{x['lon']:.5f}", x["metres"], x["arrive"], x["safe"], round(x["houses"], 1),
                        x["arms"], x["bus_stops"], x["schools"], len(x["bends"]), f"{x['deaths']:.4f}", f"{x['times']:.2f}", f"{x['saved']:.4f}", f"{x['saved_published']:.4f}", round(x["cost"])])
    log(f"sites without a detail page: {missing}")
    total = sum(f.stat().st_size for f in out.glob("*.js"))
    log(f"done: {total / 1e6:.0f} MB in {len(list(out.glob('*.js')))} files")


if __name__ == "__main__":
    main()
