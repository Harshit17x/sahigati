"""Cut the pilot district out of the state pack so the repository can run on its own.

    python tools/make_ganjam_pack.py --raw <raw downloads> --work <work folder>

Writes data/ganjam.npz: 1,000-odd km of highway with every junction, named place
and building near it. run.py scores it in a few seconds.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from build_odisha import ORIGIN, clip, shapes  # noqa: E402
from sahigati import pack  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--district", default="Ganjam")
    a = ap.parse_args()
    p = pack.load(Path(a.work) / "odisha_pack.npz")
    raw = Path(a.raw) / "bounds"
    area = shapes(raw / "adm2.geojson", shapes(raw / "adm1.geojson")["Odisha"])[a.district]
    shapely.prepare(area)
    inv = Transformer.from_crs(p["epsg"], 4326, always_xy=True)
    roads = [q for r in p["roads"] for q in clip(r, area, inv)]
    c = pack.crop(p, roads)
    out = ROOT / "data" / f"{a.district.lower()}.npz"
    out.parent.mkdir(exist_ok=True)
    pack.save(out, roads, (c["junction_xy"], c["junction_rank"], c["junction_arms"]), c["places"], c["names"], c["buildings"], p["epsg"], ORIGIN)
    print(f"{out.name}: {len(roads)} roads, {sum(r.length_km for r in roads):.0f} km, {len(c['junction_xy']):,} junctions, "
          f"{len(c['names']):,} named places, {len(c['buildings']):,} buildings, {out.stat().st_size / 1e6:.1f} MB")
    assert np.isfinite(c["buildings"]).all()


if __name__ == "__main__":
    main()
