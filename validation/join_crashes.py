"""Step 2 of the Karnataka test: lay police crashes over the map-only scores.

Writes
  validation/results/same_road.json      where crashes happen compared with the
                                         rest of the same road, plus placebo
  validation/data/karnataka_stretches.npz  100 m stretches with crash counts and
                                         no coordinates, names or dates, so the
                                         next step can be re-run by anyone

    python validation/join_crashes.py --raw <raw downloads> --work <work folder>
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import crashes as cr  # noqa: E402
from sahigati import model as md  # noqa: E402
from sahigati import segments as sg  # noqa: E402
from sahigati import sites as st  # noqa: E402
from sahigati.features import spread  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--work", required=True)
    a = ap.parse_args()
    t0 = time.time()
    Z = np.load(Path(a.work) / "ka_features.npz")
    F = {k: Z[k] for k in Z.files if k not in ("lonlat", "names", "v_in")}
    d = cr.load(str(Path(a.raw) / "ksp" / "AccidentReports.zip"))
    total = d.attrs["total"]
    d = cr.snap(d, F["xy"], 32643)
    del F["xy"]
    rural_pt = F["density"] < md.RURAL_DENSITY
    c = d[(d.d <= cr.MAX_SNAP) & d.Accident_Location.eq("Rural Areas") & rural_pt[d.i.to_numpy()]]
    fatal, ksi = c.i[c.fatal].to_numpy(), c.i[c.ksi].to_numpy()
    s, e = F["start"], F["end"]

    side = F["side_major"] | F["side_district"] | F["side_village"] | F["side_lane"]
    fr = np.round(F["frontage"])
    gap = spread(F["gap_bend"], 30)
    zones = {
        "side_major": ("Side road: NH, SH or MDR joins", F["side_major"]),
        "side_district": ("Side road: district road joins", F["side_district"]),
        "side_village": ("Side road: village road joins", F["side_village"]),
        "side_lane": ("Side road: lane or track joins", F["side_lane"]),
        "bus_stop": ("Mapped bus stop within 60 m", F["bus_stop"]),
        "rail": ("Level crossing within 60 m", F["rail"]),
        "school": ("Mapped school within 120 m", F["school"]),
        "village": ("Mapped village centre within 250 m", F["village"]),
        "front_0": ("No house facing the road", fr == 0),
        "front_1_5": ("1 to 5 houses per 100 m", (fr >= 1) & (fr <= 5)),
        "front_6_15": ("6 to 15 houses per 100 m", (fr >= 6) & (fr <= 15)),
        "front_16": ("16 or more houses per 100 m", fr >= 16),
        "bend_15": ("Bend that needs a sign under IRC:67 cl. 15.4 (15 km/h)", gap >= 15),
        "bend_25": ("Bend 25 km/h or more too tight for the legal speed", gap >= 25),
        "quiet": ("No side road and no house", ~side & (fr == 0)),
    }
    M = st.hazard_masks(F)
    zones["site_village"] = ("Flagged site: village street", M["village"])
    zones["site_junction"] = ("Flagged site: side-road junction", M["junction"])
    zones["site_bend"] = ("Flagged site: bend that needs a sign", M["bend"])
    zones["site_any"] = ("Any flagged site", np.logical_or.reduce(list(M.values())))
    table = []
    for key, (label, mask) in zones.items():
        n, share, r, lo, hi = cr.observed_expected(mask, fatal, s, e)
        rk = cr.observed_expected(mask, ksi, s, e, boot=50)[2]
        pl = [cr.observed_expected(mask, cr.shift_along(fatal, s, e, p), s, e, boot=2)[2] for p in (50, 100)]
        table.append(dict(key=key, label=label, road_share=float(np.average(mask[rural_pt], weights=F["km"][rural_pt])),
                          fatal=n, fatal_share=share, ratio=r, lo=lo, hi=hi, ratio_ksi=rk, placebo_500m=pl[0], placebo_1km=pl[1]))
        print(f"{label:52s} n={n:5d} road {table[-1]['road_share']:6.1%} deaths {share:6.1%}  x{r:.2f} [{lo:.2f}-{hi:.2f}]  placebo {pl[0]:.2f} {pl[1]:.2f}", flush=True)

    # does it hold in rain, for people on foot, and for vehicles that lost control?
    dead = c[c.fatal]
    hit = lambda kinds: dead.Collision_Type.isin(kinds) | dead.Collision_TypeB.isin(kinds)
    wet = dead.Weather.isin(cr.RAIN) | dead.Surface_Condition.isin(cr.WET)
    dry = dead.Weather.isin(cr.CLEAR) & dead.Surface_Condition.eq("Dry")
    conditions = []
    for key, label, who, zone in (
            ("dry", "Clear sky, dry road", dry, "site_any"),
            ("wet", "Rain or wet road", wet, "site_any"),
            ("walking", "Someone walking or cycling was hit", hit(cr.WALKING), "site_any"),
            ("walking_village", "Someone walking or cycling was hit, village streets", hit(cr.WALKING), "site_village"),
            ("alone_bend", "Vehicle skidded, overturned or left the road, bends", hit(cr.ALONE), "site_bend"),
            ("wet_bend", "Rain or wet road, bends", wet, "site_bend")):
        idx = dead.i[who].to_numpy()
        n, share, r, lo, hi = cr.observed_expected(zones[zone][1], idx, s, e)
        pl = np.mean([cr.observed_expected(zones[zone][1], cr.shift_along(idx, s, e, p), s, e, boot=2)[2] for p in (50, 100)])
        conditions.append(dict(key=key, label=label, zone=zone, crashes=len(idx), at_sites=n, share=share, ratio=r, lo=lo, hi=hi, placebo=float(pl)))
        print(f"{label:52s} {n:5d} of {len(idx):5d} ({share:5.1%})  x{r:.2f} [{lo:.2f}-{hi:.2f}]  placebo {pl:.2f}", flush=True)

    # does the map see what the officer wrote down?
    bend = spread((F["v_bend"] < 150).astype(np.int8), 40) > 0
    r = d[(d.d <= cr.MAX_SNAP) & d.Accident_Location.eq("Rural Areas")]
    pick = lambda col, v, m: dict(police_label=v, crashes=int(r[col].eq(v).sum()), found_by_map=float(m[r.i[r[col].eq(v)].to_numpy()].mean()))
    agree = {"bend": [pick("Road_Character", v, bend) for v in ("Sharp Curve", "Curve", "Slight Curve", "Straight and flat")],
             "junction": [pick("Accident_Spot", v, side) for v in ("Junction", "Circle", "Cross roads", "Not Applicable")]}

    seg, sid = sg.to_segments(F)
    S = len(seg["km"])
    for name, y0, y1, col in (("fatal_all", 2016, 2023, "fatal"), ("ksi_2019_21", 2019, 2021, "ksi"),
                              ("fatal_2022_23", 2022, 2023, "fatal"), ("ksi_2022_23", 2022, 2023, "ksi")):
        q = c[c.Year.between(y0, y1) & c[col]]
        seg[name] = np.bincount(sid[q.i.to_numpy()], minlength=S).astype(np.uint8)
    keep = (seg["density"] < md.RURAL_DENSITY) & (seg["district"] >= 0)
    # shuffle road and district numbers so a stretch cannot be traced back to a place
    rng = np.random.default_rng(2026)
    road = np.unique(seg["road"][keep], return_inverse=True)[1]
    dist = rng.permutation(int(seg["district"].max()) + 1)[seg["district"][keep]]
    small = dict(km=np.float32, density=np.float32, frontage=np.float32, gap_bend=np.float32, cls=np.int8, divided=np.int8)
    out = {k: seg[k][keep].astype(t) for k, t in small.items()}
    out |= {k: seg[k][keep].astype(np.int8) for k in sg.FLAGS}
    out |= {k: seg[k][keep] for k in ("fatal_all", "ksi_2019_21", "fatal_2022_23", "ksi_2022_23")}
    out |= dict(road=road.astype(np.int32), district=dist.astype(np.int8))
    (HERE / "data").mkdir(exist_ok=True)
    (HERE / "results").mkdir(exist_ok=True)
    np.savez_compressed(HERE / "data" / "karnataka_stretches.npz", **out)
    gps = d.Year.between(2019, 2023).sum()
    json.dump(dict(records=total, with_gps=len(d), with_gps_2019_23=int(gps), rural_on_road=len(c), fatal=int(len(fatal)), ksi=int(len(ksi)),
                   road_km=float(seg["km"][keep].sum()), stretches=int(keep.sum()),
                   snap_median_m=float(d.d[(d.d <= 500) & d.Accident_Location.eq("Rural Areas")].median()),
                   table=table, conditions=conditions, police_agreement=agree),
              open(HERE / "results" / "same_road.json", "w", encoding="utf-8"), indent=1)
    print(json.dumps(agree, indent=1)); print(f"{keep.sum()} stretches, {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
