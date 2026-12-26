"""Find, rank and cost every speed surprise in a district.

    python run.py                          Ganjam, from the map data in this folder
    python run.py --top 25 --out my_folder
    python run.py --pack other_region.npz

Writes sites.csv (every place, ranked) and work_orders.txt (the first few in
full). No internet, no crash records and no survey are used.
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from collections import Counter
from pathlib import Path

from pyproj import Transformer

from sahigati import engine, pack
from sahigati import treatments as tr
from sahigati.network import CLASS_NAME

ROOT = Path(__file__).resolve().parent
NAME = {"village": "village street", "junction": "side road", "bend": "surprise bend", "bus_stop": "bus stop", "school": "school", "rail": "level crossing"}


def describe(x: dict) -> str:
    where = f", near {x['near']}" if x["near"] else ""
    return f"{' + '.join(NAME[k] for k in x['kinds'])} on {x['label'] or CLASS_NAME[x['cls']]}{where}"


def work_order(x: dict) -> str:
    head = [f"#{x['rank']}  {describe(x)}", f"    {x['lat']:.5f}, {x['lon']:.5f}   {x['metres']} m of road",
            f"    Drivers arrive at {x['arrive']} km/h. Safe speed is {x['safe']} km/h.",
            f"    Expected deaths in ten years: {x['deaths'] * 10:.1f} ({x['times']:.1f} times an average stretch of this road class)", ""]
    rows = [f"    {(round(l['qty']) if l['unit'] == 'no.' else l['qty']):>7g} {l['unit']:<5} {l['item']:<62} {round(l['amount'] * tr.UPLIFT):>9,}   {l['code']}" for l in x["order"]]
    return "\n".join(head + rows + [f"    {'Total, 2026 rupees with GST':<75} {round(x['cost']):>9,}", ""])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pack", default=str(ROOT / "data" / "ganjam.npz"))
    ap.add_argument("--out", default=str(ROOT / "output"))
    ap.add_argument("--top", type=int, default=10)
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = pack.load(Path(a.pack))
    t = time.time()
    R = engine.run(p)
    took = time.time() - t
    S, inv = R["sites"], Transformer.from_crs(p["epsg"], 4326, always_xy=True)
    for x in S:
        x["lon"], x["lat"] = (float(v) for v in inv.transform(x["x"], x["y"]))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "sites.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow("rank road class what near latitude longitude length_m arrive_kmh safe_kmh expected_deaths_per_year deaths_prevented_per_year cost_rupees".split())
        for x in S:
            w.writerow([x["rank"], x["label"], x["cls"], " + ".join(NAME[k] for k in x["kinds"]), x["near"], f"{x['lat']:.5f}", f"{x['lon']:.5f}", x["metres"], x["arrive"], x["safe"],
                        f"{x['deaths']:.4f}", f"{x['saved']:.4f}", round(x["cost"])])
    (out / "work_orders.txt").write_text("\n".join(work_order(x) for x in S[: a.top]), encoding="utf-8")

    km = sum(r.length_km for r in p["roads"])
    kinds = Counter(k for x in S for k in x["kinds"])
    print(f"{km:,.0f} km of highway, {len(p['junction_xy']):,} junctions and {len(p['buildings']):,} buildings scored in {took:.1f} s")
    print(f"{len(S):,} places where the legal speed is not the safe speed: " + ", ".join(f"{n} {NAME[k]}" for k, n in kinds.most_common()))
    print(f"Expected deaths a year on this road: {R['deaths'].sum():.0f}. Treating every place: ₹{sum(x['cost'] for x in S) / 1e7:.1f} crore.\n")
    print(f"First {a.top} by deaths prevented per rupee:")
    for x in S[: a.top]:
        print(f"  {x['rank']:>3}. arrive {x['arrive']:>3}, safe {x['safe']:>2}   ₹{x['cost'] / 1e5:4.1f} lakh   {describe(x)}")
    print(f"\nWrote {out / 'sites.csv'} and {out / 'work_orders.txt'}")


if __name__ == "__main__":
    main()
