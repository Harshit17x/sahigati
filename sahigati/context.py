"""What stands beside the road: houses, schools, bus stops, side roads."""
from __future__ import annotations

import gzip

import numpy as np
from pyproj import Transformer

FRONTAGE_M = 35.0   # a building centre this close to the centre line fronts the road


def load_buildings(paths: list[str], bbox, near: np.ndarray | None = None, min_conf: float = 0.70) -> np.ndarray:
    """Stream Google Open Buildings centroid files and keep lon/lat inside bbox.

    `near` (lon/lat of road points) limits the result to about 1 km around the
    roads, which is all the later steps need and keeps memory small.
    """
    import pyarrow as pa
    import pyarrow.csv as pc
    from scipy.ndimage import binary_dilation

    w, s, e, n = bbox
    cell = 0.005
    mask = None
    if near is not None:
        mask = np.zeros((int((e - w) / cell) + 2, int((n - s) / cell) + 2), bool)
        q = ((near - [w, s]) / cell).astype(int)
        q = q[np.all((q >= 0) & (q < mask.shape), axis=1)]
        mask[q[:, 0], q[:, 1]] = True
        mask = binary_dilation(mask, np.ones((5, 5), bool))
    cols = ["latitude", "longitude", "area_in_meters", "confidence"]
    opts = pc.ConvertOptions(include_columns=cols, column_types={c: pa.float64() for c in cols})
    keep = []
    for p in paths:
        with gzip.open(p, "rb") as fh:
            for batch in pc.open_csv(fh, read_options=pc.ReadOptions(block_size=1 << 25), convert_options=opts):
                la, lo, ar, co = (batch.column(i).to_numpy(zero_copy_only=False) for i in range(4))
                m = (lo >= w) & (lo <= e) & (la >= s) & (la <= n) & (co >= min_conf) & (ar >= 12)
                if mask is not None:
                    i = np.flatnonzero(m)
                    m = np.zeros(len(m), bool)
                    m[i[mask[((lo[i] - w) / cell).astype(int), ((la[i] - s) / cell).astype(int)]]] = True
                if m.any():
                    keep.append(np.column_stack((lo[m], la[m])))
    return np.concatenate(keep) if keep else np.empty((0, 2))


def project(lonlat: np.ndarray, epsg: int) -> np.ndarray:
    tf = Transformer.from_crs(4326, epsg, always_xy=True)
    return np.column_stack(tf.transform(lonlat[:, 0], lonlat[:, 1]))


def runs(mask: np.ndarray, bridge: int = 0) -> list[tuple[int, int]]:
    """Start/end index pairs of True stretches, joining gaps of up to `bridge`."""
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return []
    cut = np.flatnonzero(np.diff(idx) > bridge + 1)
    return list(zip(idx[np.r_[0, cut + 1]].tolist(), idx[np.r_[cut, len(idx) - 1]].tolist()))
