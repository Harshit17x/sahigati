"""Pull the background map for the app out of the same OpenStreetMap file.

    python tools/extract_basemap.py <eastern-zone.osm.pbf> <out.pkl>

Keeps small roads (as shapes), water, rivers, railways and town names inside
the Odisha bounding box. Only used for drawing; the scoring never reads it.
"""
from __future__ import annotations

import pickle
import sys
import time

import numpy as np
import osmium

BBOX = (81.3, 17.7, 87.6, 22.7)
SMALL = {"tertiary": 2, "unclassified": 1, "residential": 0, "living_street": 0, "service": 0, "track": 0, "tertiary_link": 2}


def main(pbf: str, out: str) -> None:
    w, s, e, n = BBOX
    t0 = time.time()
    small, rail, river, water, towns = [], [], [], [], []
    keys = osmium.filter.KeyFilter("highway", "railway", "waterway", "natural", "place")
    fp = osmium.FileProcessor(pbf).with_locations().with_areas(osmium.filter.TagFilter(("natural", "water"))).with_filter(keys)
    for o in fp:
        t = o.tags
        if o.is_node():
            if t.get("place") in ("city", "town") and w <= o.lon <= e and s <= o.lat <= n:
                towns.append((t["place"], t.get("name:en") or t.get("name") or "", o.lon, o.lat, int("".join(c for c in t.get("population", "0") if c.isdigit()) or 0)))
        elif o.is_way():
            h = t.get("highway")
            kind = ("small" if h in SMALL else "rail" if t.get("railway") == "rail" else "river" if t.get("waterway") in ("river", "canal") else None)
            if not kind:
                continue
            c = np.array([(q.lon, q.lat) for q in o.nodes if q.location.valid()])
            if len(c) < 2 or not (w <= c[0, 0] <= e and s <= c[0, 1] <= n):
                continue
            c = np.round(c, 5).astype(np.float32 if kind != "small" else np.float64)
            {"small": lambda: small.append((SMALL[h], c)), "rail": lambda: rail.append(c),
             "river": lambda: river.append((t.get("waterway"), t.get("name:en") or t.get("name") or "", c))}[kind]()
        elif o.is_area() and t.get("natural") == "water":
            for ring in o.outer_rings():
                c = np.array([(q.lon, q.lat) for q in ring if q.location.valid()])
                if len(c) > 3 and w <= c[0, 0] <= e and s <= c[0, 1] <= n:
                    x, y = c[:, 0] * 104.0, c[:, 1] * 110.8  # km at about 20 N
                    if abs(np.dot(x[:-1], y[1:]) - np.dot(x[1:], y[:-1])) / 2 > 0.15:
                        water.append(np.round(c, 5))
    pickle.dump(dict(small=small, rail=rail, river=river, water=water, towns=towns), open(out, "wb"), protocol=5)
    print(f"{len(small)} small roads, {len(rail)} rail, {len(river)} river, {len(water)} water, {len(towns)} towns, {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main(*sys.argv[1:3])
