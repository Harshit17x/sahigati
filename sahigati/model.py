"""The risk model: how much deadlier is a stretch than the rest of the same road?

Two parts, both fitted on Karnataka police crash records and both small enough
to print on one page:

1. local multipliers, fitted by comparing 100 m stretches only with other
   stretches of the same road within 6 km. Traffic, police station and road
   class are the same on both sides of that comparison, so they cancel out.
2. a base rate per km for each road class.

Expected deaths in another state = base x multipliers, scaled so that the total
for each road class equals that state's official death count.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

LOCAL = ("side_major", "side_district", "side_village", "side_lane", "bus_stop", "village", "frontage_log", "bend")
UNPROVEN = ("school", "rail")  # tested, but the interval includes "no effect": listed, never scored
BASE = ("const", "NH", "SH", "divided")
BEND_GAP = 15.0      # km/h; IRC:67-2012 clause 15.4 requires a curve sign beyond this
RURAL_DENSITY = 1000.0  # buildings per square km in the surrounding 1.1 km box
STRATUM = 60         # 100 m stretches per comparison group (6 km)
MODEL_FILE = Path(__file__).with_name("model.json")


def local_matrix(seg: dict, names=LOCAL) -> np.ndarray:
    cols = []
    for n in names:
        if n == "frontage_log":
            cols.append(np.log1p(np.asarray(seg["frontage"], float)))
        elif n == "bend":
            cols.append((np.asarray(seg["gap_bend"], float) >= BEND_GAP).astype(float))
        else:
            cols.append(np.asarray(seg[n], float))
    return np.column_stack(cols)


def base_matrix(seg: dict) -> np.ndarray:
    c = np.asarray(seg["cls"])
    return np.column_stack([np.ones(len(c)), c == 0, c == 1, np.asarray(seg["divided"], bool)]).astype(float)


def fit_poisson(y, X, offset, iterations: int = 40):
    """Poisson regression by Newton steps."""
    b = np.zeros(X.shape[1])
    b[0] = np.log(y.sum() / np.exp(offset).sum())
    for _ in range(iterations):
        mu = np.exp(X @ b + offset)
        step = np.linalg.solve((X * mu[:, None]).T @ X, X.T @ (y - mu))
        b += step
        if np.abs(step).max() < 1e-8:
            break
    return b


def fit_matched(y, X, km, stratum, cluster, iterations: int = 30):
    """Conditional Poisson regression inside strata, with errors clustered by district.

    Strata with no crash carry no information and drop out.
    """
    S = int(stratum.max()) + 1
    n = np.bincount(stratum, y, S)
    use = n[stratum] > 0
    y, X, km, stratum, cluster = y[use], X[use], km[use], stratum[use], cluster[use]
    b = np.zeros(X.shape[1])
    safe = np.where(n > 0, n, 1.0)[:, None]
    for _ in range(iterations):
        w = km * np.exp(X @ b)
        p = w / np.bincount(stratum, w, S)[stratum] * n[stratum]
        m = np.column_stack([np.bincount(stratum, p * X[:, j], S) for j in range(X.shape[1])])
        H = (X * p[:, None]).T @ X - (m / safe).T @ m
        step = np.linalg.solve(H, X.T @ (y - p))
        b += step
        if np.abs(step).max() < 1e-8:
            break
    U = np.zeros((int(cluster.max()) + 1, X.shape[1]))
    np.add.at(U, cluster, X * (y - p)[:, None])
    Hi = np.linalg.inv(H)
    return b, np.sqrt(np.diag(Hi @ (U.T @ U) @ Hi))


def blend_with_history(pred, observed_window, pred_window, k: float):
    """Empirical Bayes: move the map estimate toward the record where a record exists."""
    return pred * (k + observed_window) / (k + pred_window)


def dispersion(observed, expected) -> float:
    """Moment estimate of the gamma shape used for blending."""
    extra = np.sum((observed - expected) ** 2 - observed)
    return float(np.clip(np.sum(expected ** 2) / max(extra, 1e-9), 0.05, 50.0))


def save(path: Path, **parts) -> None:
    path.write_text(json.dumps(parts, indent=1), encoding="utf-8")


def load(path: Path = MODEL_FILE) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def rate(seg: dict, model: dict) -> np.ndarray:
    """Relative deadly-crash rate per km for each stretch."""
    lo = np.array([model["local"][n]["log"] for n in LOCAL])
    ba = np.array([model["base"][n] for n in BASE])
    return np.exp(base_matrix(seg) @ ba + local_matrix(seg) @ lo)
