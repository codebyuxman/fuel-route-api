"""Small, dependency-light geometry helpers (numpy only)."""

from __future__ import annotations

import numpy as np

EARTH_RADIUS_MILES = 3958.7613


def haversine_miles(lat1, lon1, lat2, lon2):
    """Great-circle distance in miles. Works on scalars or numpy arrays."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(a))


def cumulative_miles(lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
    """Distance from the first point to every point along a polyline."""
    if len(lats) < 2:
        return np.zeros(len(lats))
    seg = haversine_miles(lats[:-1], lons[:-1], lats[1:], lons[1:])
    return np.concatenate(([0.0], np.cumsum(seg)))


def resample_indices(cum: np.ndarray, step_miles: float) -> np.ndarray:
    """Indices of polyline points roughly every `step_miles` (always keeps both ends)."""
    if len(cum) == 0:
        return np.array([], dtype=int)
    marks = np.arange(0.0, cum[-1], step_miles)
    idx = np.unique(np.searchsorted(cum, marks))
    idx = idx[idx < len(cum)]
    if idx.size == 0 or idx[-1] != len(cum) - 1:
        idx = np.append(idx, len(cum) - 1)
    return idx


def nearest_points(
    q_lats: np.ndarray, q_lons: np.ndarray, p_lats: np.ndarray, p_lons: np.ndarray, chunk: int = 2048
) -> tuple[np.ndarray, np.ndarray]:
    """For each query point, the index of and distance (miles) to the nearest polyline point.

    Uses an equirectangular projection, which is accurate to well under 1% at the
    few-mile distances we care about, and is fast enough to vectorise.
    """
    n = len(q_lats)
    best_idx = np.empty(n, dtype=int)
    best_dist = np.empty(n)
    if n == 0:
        return best_idx, best_dist
    lat0 = np.radians(np.mean(p_lats))
    px = np.radians(p_lons) * np.cos(lat0) * EARTH_RADIUS_MILES
    py = np.radians(p_lats) * EARTH_RADIUS_MILES
    qx = np.radians(q_lons) * np.cos(lat0) * EARTH_RADIUS_MILES
    qy = np.radians(q_lats) * EARTH_RADIUS_MILES
    for start in range(0, n, chunk):
        sl = slice(start, start + chunk)
        d2 = (qx[sl, None] - px[None, :]) ** 2 + (qy[sl, None] - py[None, :]) ** 2
        j = np.argmin(d2, axis=1)
        best_idx[sl] = j
        best_dist[sl] = np.sqrt(d2[np.arange(len(j)), j])
    return best_idx, best_dist


def simplify(coords: list[list[float]], max_points: int) -> list[list[float]]:
    """Evenly thin a coordinate list to at most `max_points`, keeping both ends."""
    if len(coords) <= max_points:
        return coords
    idx = np.linspace(0, len(coords) - 1, max_points).round().astype(int)
    return [coords[i] for i in np.unique(idx)]
