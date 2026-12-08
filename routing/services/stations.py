"""In-memory station index.

~6.7k stations fit comfortably in a few numpy arrays, so we read them from the
database once per process and answer every request from memory.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np

_lock = threading.Lock()
_index: "StationIndex | None" = None


@dataclass(frozen=True)
class StationIndex:
    ids: np.ndarray
    lats: np.ndarray
    lons: np.ndarray
    prices: np.ndarray
    records: dict  # id -> dict with display fields

    def __len__(self) -> int:
        return len(self.ids)

    def in_bbox(self, min_lat, max_lat, min_lon, max_lon) -> np.ndarray:
        return np.nonzero(
            (self.lats >= min_lat) & (self.lats <= max_lat) & (self.lons >= min_lon) & (self.lons <= max_lon)
        )[0]


def build(rows) -> StationIndex:
    rows = list(rows)
    return StationIndex(
        ids=np.array([r["id"] for r in rows], dtype=int),
        lats=np.array([r["latitude"] for r in rows], dtype=float),
        lons=np.array([r["longitude"] for r in rows], dtype=float),
        prices=np.array([float(r["price"]) for r in rows], dtype=float),
        records={r["id"]: r for r in rows},
    )


def get_index() -> StationIndex:
    global _index
    if _index is None:
        with _lock:
            if _index is None:
                from routing.models import FuelStation

                _index = build(
                    FuelStation.objects.values(
                        "id", "opis_id", "name", "address", "city", "state", "price", "latitude", "longitude"
                    )
                )
    return _index


def reset() -> None:
    global _index
    with _lock:
        _index = None
