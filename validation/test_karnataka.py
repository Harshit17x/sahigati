"""Step 3 of the Karnataka test: can the map rank roads it has never seen?

Runs from the small table shipped in validation/data (no coordinates), so anyone
can repeat it in under a minute:

    python validation/test_karnataka.py

Ten rounds. In each round the crash records of three districts are hidden, the
model is fitted on the other twenty-seven, and the hidden districts are ranked
from the map alone. The ranking is then checked against deadly crashes of
2022-23 and compared with three other ways of choosing where to work.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from sahigati import model as md  # noqa: E402
from sahigati import segments as sg  # noqa: E402

SHARES = (0.02, 0.05, 0.10, 0.15, 0.20, 0.30)
FOLDS, BOOT, SEED = 10, 200, 1


def capture(order, y, km, shares=SHARES):
    cy, ck = np.cumsum(y[order]), np.cumsum(km[order])
    at = np.minimum(np.searchsorted(ck, np.asarray(shares) * ck[-1]), len(order) - 1)
    return cy[at] / max(cy[-1], 1)


def main() -> dict:
    t0 = time.time()
    Z = np.load(HERE / "data" / "karnataka_stretches.npz")
    T = {k: Z[k] for k in Z.files}
    km = np.clip(T["km"].astype(float), 0.005, None)
    y_all, y_new = T["fatal_all"].astype(float), T["fatal_2022_23"].astype(float)
    dist, road = T["district"].astype(int), T["road"]
    X, B, off = md.local_matrix(T), md.base_matrix(T), np.log(km)
    st = sg.strata(road, md.STRATUM)
    names = np.unique(dist)

    # full fit: the model that is deployed
    b, se = md.fit_matched(y_all, X, km, st, dist)
    base = md.fit_poisson(y_all, B, off + X @ b)
    U = np.column_stack([X, T["school"].astype(float), T["rail"].astype(float)])
    bu, su = md.fit_matched(y_all, U, km, st, dist)
    entry = lambda v, s: dict(log=float(v), ratio=float(np.exp(v)), lo=float(np.exp(v - 1.96 * s)), hi=float(np.exp(v + 1.96 * s)))
    local = {n: entry(v, s) for n, v, s in zip(md.LOCAL, b, se)}
    unproven = {n: entry(bu[len(b) + i], su[len(b) + i]) for i, n in enumerate(md.UNPROVEN)}

    # ten rounds on unseen districts
    rng = np.random.default_rng(SEED)
    fold = np.empty(dist.max() + 1, int)
    fold[rng.permutation(names)] = np.arange(len(names)) % FOLDS
    pred, only_class = np.zeros(len(km)), np.zeros(len(km))
    for k in range(FOLDS):
        te = fold[dist] == k
        tr = ~te
        bk, _ = md.fit_matched(y_all[tr], X[tr], km[tr], st[tr], dist[tr])
        ck = md.fit_poisson(y_all[tr], B[tr], off[tr] + X[tr] @ bk)
        pred[te] = np.exp(B[te] @ ck + X[te] @ bk)
        only_class[te] = np.exp(B[te] @ md.fit_poisson(y_all[tr], B[tr], off[tr]))

    # what a district would know from its own crash records, 2019-21
    past = T["ksi_2019_21"].astype(float)
    past5 = sg.window(past, road)                       # fatal + serious in 500 m
    scale = past.sum() / (pred * km).sum()
    expect5 = sg.window(pred * km * scale, road)
    k_eb = md.dispersion(past5, expect5)
    blend = md.blend_with_history(pred, past5, expect5, k_eb)

    tie = rng.random(len(km))
    scores = {"map": pred, "class": only_class, "past": past5 + past / 100.0, "blend": blend}
    order = {n: np.lexsort((tie, -s)) for n, s in scores.items()}
    curve_at = np.r_[np.arange(0.005, 0.1, 0.005), np.arange(0.1, 0.605, 0.01)]
    res = {n: dict(top=dict(zip(map(str, SHARES), capture(o, y_new, km).round(4).tolist())),
                   curve=capture(o, y_new, km, curve_at).round(4).tolist()) for n, o in order.items()}
    # uncertainty: draw whole districts again and again
    draws = {n: [] for n in order}
    for _ in range(BOOT):
        w = np.bincount(rng.choice(names, len(names)), minlength=dist.max() + 1)[dist].astype(float)
        for n, o in order.items():
            draws[n].append(capture(o, y_new * w, km * w))
    for n in order:
        q = np.percentile(draws[n], [2.5, 97.5], axis=0).round(4)
        res[n]["lo"], res[n]["hi"] = dict(zip(map(str, SHARES), q[0].tolist())), dict(zip(map(str, SHARES), q[1].tolist()))
    diff = np.array(draws["map"]) - np.array(draws["past"])
    beat = dict(zip(map(str, SHARES), (diff > 0).mean(0).round(3).tolist()))

    by_class = {}
    for c, label in enumerate(("NH", "SH", "MDR")):
        m = T["cls"] == c
        by_class[label] = dict(km=float(km[m].sum()), fatal=int(y_new[m].sum()), **{
            n: dict(zip(map(str, SHARES), capture(np.lexsort((tie[m], -s[m])), y_new[m], km[m]).round(4).tolist())) for n, s in scores.items() if n != "class"})

    # the black-spot rule: 5 or more fatal/serious crashes in 500 m in three years
    rule = {}
    for need in (5, 3):
        m = past5 >= need
        rule[str(need)] = dict(km=float(km[m].sum()), road_share=float(km[m].sum() / km.sum()), later_deadly=float(y_new[m].sum() / y_new.sum()))
    clean = past5 == 0
    out = dict(
        stretches=len(km), road_km=float(km.sum()), districts=len(names), fatal_all=int(y_all.sum()), fatal_2022_23=int(y_new.sum()), ksi_2019_21=int(past.sum()),
        shares=list(SHARES), curve_at=curve_at.round(4).tolist(), methods=res, map_beats_past_crashes_in_share_of_draws=beat, by_class=by_class,
        black_spot_rule=rule, later_deadly_where_record_was_clean=float(y_new[clean].sum() / y_new.sum()), clean_road_share=float(km[clean].sum() / km.sum()), blend_k=k_eb)
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "ranking.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    md.save(md.MODEL_FILE, trained_on="Karnataka rural NH, SH and MDR, 2016-2023", fatal_crashes=int(y_all.sum()), road_km=float(km.sum()),
            base={n: float(v) for n, v in zip(md.BASE, base)}, local=local, unproven=unproven)

    print("multiplier inside the same 6 km of road (95% interval)")
    for n, v in {**local, **unproven}.items():
        print(f"  {n:15s} {v['ratio']:.2f}  [{v['lo']:.2f} - {v['hi']:.2f}]{'   not proven, not scored' if n in unproven else ''}")
    print("\nshare of 2022-23 deadly crashes found in the top x of road length\n  " + " " * 12 + "".join(f"{s:>8.0%}" for s in SHARES))
    for n, v in res.items():
        print(f"  {n:12s}" + "".join(f"{x:8.1%}" for x in v["top"].values()) + "   10%: [" + f"{v['lo']['0.1']:.1%} - {v['hi']['0.1']:.1%}]")
    print("map beats past crashes in share of draws", beat)
    for c, v in by_class.items():
        print(f"  {c}: " + "; ".join(f"{n} " + "/".join(f"{v[n][str(s)]:.0%}" for s in (.05, .1, .2)) for n in ("map", "past", "blend")))
    print("black-spot rule", rule, "\nclean record", f"{out['later_deadly_where_record_was_clean']:.1%} of deadly crashes on {out['clean_road_share']:.1%} of road; blend k {k_eb:.2f}")
    print(f"{time.time() - t0:.0f} s")
    return out


if __name__ == "__main__":
    main()
