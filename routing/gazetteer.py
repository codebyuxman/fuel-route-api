"""Offline city lookup built from the US Census Gazetteer files.

The price list only gives highway-exit style addresses ("I-44, EXIT 283 & US-69"),
which street geocoders can't match, but every row has a city and state. Truck
stops sit at or next to the town they're listed under, so the town's internal
point is accurate enough to decide whether a stop is on a route corridor.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

_SUFFIX = re.compile(
    r"\s+(city and borough|consolidated government.*|metropolitan government.*|"
    r"unified government.*|urban county|city|town|village|borough|CDP|"
    r"municipality|plantation|township|charter township)$",
    re.IGNORECASE,
)


def normalize(name: str) -> str:
    s = name.lower()
    for old, new in (("saint ", "st "), ("st. ", "st "), ("ft. ", "fort "), ("mt. ", "mount ")):
        s = s.replace(old, new)
    return re.sub(r"[^a-z0-9]", "", s)


class Gazetteer:
    """(state, normalized city) -> (lat, lon, source)."""

    def __init__(self) -> None:
        self._index: dict[tuple[str, str], tuple[float, float, str, int]] = {}

    def _add(self, key, lat, lon, source, priority):
        current = self._index.get(key)
        if current is None or current[3] > priority:
            self._index[key] = (lat, lon, source, priority)

    def load(self, path: Path, source: str, priority: int) -> None:
        with open(path, encoding="latin-1", newline="") as fh:
            for row in csv.DictReader(fh, delimiter="|"):
                row = {k.strip(): (v or "").strip() for k, v in row.items()}
                state = row["USPS"]
                lat, lon = float(row["INTPTLAT"]), float(row["INTPTLONG"])
                full = row["NAME"].replace(" (balance)", "")
                short = _SUFFIX.sub("", full)
                self._add((state, normalize(short)), lat, lon, source, priority)
                self._add((state, normalize(full)), lat, lon, source, priority)
                # "Nashville-Davidson metropolitan government" -> "Nashville"
                if "-" in short:
                    self._add((state, normalize(short.split("-")[0])), lat, lon, source, priority + 1)

    def lookup(self, city: str, state: str):
        hit = self._index.get((state.upper(), normalize(city)))
        return (hit[0], hit[1], hit[2]) if hit else None

    # A compact copy (state, key, lat, lon, source) is committed so the API can
    # resolve "City, ST" inputs offline without the raw Census files.
    def save_compact(self, path: Path) -> None:
        with open(path, "w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["state", "key", "lat", "lon", "source"])
            for (state, key), (lat, lon, source, _) in sorted(self._index.items()):
                writer.writerow([state, key, f"{lat:.6f}", f"{lon:.6f}", source])

    @classmethod
    def from_compact(cls, path: Path) -> "Gazetteer":
        gaz = cls()
        with open(path, encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                gaz._index[(row["state"], row["key"])] = (float(row["lat"]), float(row["lon"]), row["source"], 0)
        return gaz

    @property
    def states(self) -> set[str]:
        return {state for state, _ in self._index}
