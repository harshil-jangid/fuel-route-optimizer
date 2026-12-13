import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

EARTH_RADIUS_MILES = 3958.7613
_MILES_PER_DEGREE_LAT = 69.0
_DEFAULT_BOUNDARY_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "us_contiguous_boundary.json"
)


@dataclass(frozen=True, slots=True)
class Coordinate:
    lat: float
    lng: float


def haversine_miles(a: Coordinate, b: Coordinate) -> float:
    lat1, lng1 = math.radians(a.lat), math.radians(a.lng)
    lat2, lng2 = math.radians(b.lat), math.radians(b.lng)
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    sin_lat = math.sin(dlat / 2.0)
    sin_lng = math.sin(dlng / 2.0)
    h = sin_lat * sin_lat + math.cos(lat1) * math.cos(lat2) * sin_lng * sin_lng
    return 2.0 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(h)))


def haversine_miles_array(
    lats1: NDArray[np.float64],
    lngs1: NDArray[np.float64],
    lats2: NDArray[np.float64],
    lngs2: NDArray[np.float64],
) -> NDArray[np.float64]:
    r_lat1 = np.radians(lats1)
    r_lng1 = np.radians(lngs1)
    r_lat2 = np.radians(lats2)
    r_lng2 = np.radians(lngs2)
    dlat = r_lat2 - r_lat1
    dlng = r_lng2 - r_lng1
    h = np.sin(dlat / 2.0) ** 2 + np.cos(r_lat1) * np.cos(r_lat2) * np.sin(dlng / 2.0) ** 2
    clipped = np.clip(h, 0.0, 1.0)
    result: NDArray[np.float64] = 2.0 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(clipped))
    return result


def miles_to_chord(miles: float) -> float:
    # Chord length on the unit sphere corresponding to a great-circle distance in miles.
    return 2.0 * math.sin(miles / (2.0 * EARTH_RADIUS_MILES))


def chord_to_miles(chord: float) -> float:
    clamped = min(1.0, max(0.0, chord / 2.0))
    return 2.0 * EARTH_RADIUS_MILES * math.asin(clamped)


def chord_to_miles_array(chords: NDArray[np.float64]) -> NDArray[np.float64]:
    clamped = np.clip(chords / 2.0, 0.0, 1.0)
    result: NDArray[np.float64] = 2.0 * EARTH_RADIUS_MILES * np.arcsin(clamped)
    return result


def coords_to_unit_vectors(
    lats: NDArray[np.float64],
    lngs: NDArray[np.float64],
) -> NDArray[np.float64]:
    r_lat = np.radians(lats)
    r_lng = np.radians(lngs)
    cos_lat = np.cos(r_lat)
    result: NDArray[np.float64] = np.column_stack(
        (cos_lat * np.cos(r_lng), cos_lat * np.sin(r_lng), np.sin(r_lat))
    )
    return result


def densify_route(
    points: Sequence[Coordinate],
    max_step_miles: float,
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    if not points:
        empty = np.empty(0, dtype=np.float64)
        return empty, empty, empty
    if len(points) == 1 or max_step_miles <= 0:
        lats = np.array([p.lat for p in points], dtype=np.float64)
        lngs = np.array([p.lng for p in points], dtype=np.float64)
        if len(points) == 1:
            return lats, lngs, np.zeros(1, dtype=np.float64)
        segs = haversine_miles_array(lats[:-1], lngs[:-1], lats[1:], lngs[1:])
        cum = np.concatenate(([0.0], np.cumsum(segs)))
        return lats, lngs, cum

    raw_lats = np.array([p.lat for p in points], dtype=np.float64)
    raw_lngs = np.array([p.lng for p in points], dtype=np.float64)
    seg_miles = haversine_miles_array(raw_lats[:-1], raw_lngs[:-1], raw_lats[1:], raw_lngs[1:])
    steps = np.maximum(1, np.ceil(seg_miles / max_step_miles).astype(np.int64))

    out_lats: list[NDArray[np.float64]] = []
    out_lngs: list[NDArray[np.float64]] = []
    for idx, count in enumerate(steps):
        if count == 1:
            out_lats.append(raw_lats[idx : idx + 1])
            out_lngs.append(raw_lngs[idx : idx + 1])
        else:
            frac = np.arange(count, dtype=np.float64) / float(count)
            out_lats.append(raw_lats[idx] + frac * (raw_lats[idx + 1] - raw_lats[idx]))
            out_lngs.append(raw_lngs[idx] + frac * (raw_lngs[idx + 1] - raw_lngs[idx]))

    out_lats.append(raw_lats[-1:])
    out_lngs.append(raw_lngs[-1:])

    dense_lats = np.concatenate(out_lats)
    dense_lngs = np.concatenate(out_lngs)
    dense_segs = haversine_miles_array(
        dense_lats[:-1], dense_lngs[:-1], dense_lats[1:], dense_lngs[1:]
    )
    cumulative = np.concatenate(([0.0], np.cumsum(dense_segs)))
    return dense_lats, dense_lngs, cumulative


def simplify_polyline(
    points: Sequence[Coordinate],
    tolerance_miles: float,
) -> tuple[Coordinate, ...]:
    n = len(points)
    if n <= 2 or tolerance_miles <= 0:
        return tuple(points)

    # Local equirectangular projection in miles is accurate enough for short-deviation DP.
    mean_lat = sum(p.lat for p in points) / n
    cos_lat = max(0.1, math.cos(math.radians(mean_lat)))
    xs = [p.lng * _MILES_PER_DEGREE_LAT * cos_lat for p in points]
    ys = [p.lat * _MILES_PER_DEGREE_LAT for p in points]

    keep = [False] * n
    keep[0] = True
    keep[-1] = True
    stack: list[tuple[int, int]] = [(0, n - 1)]

    while stack:
        start, end = stack.pop()
        ax, ay = xs[start], ys[start]
        dx = xs[end] - ax
        dy = ys[end] - ay
        seg_len_sq = dx * dx + dy * dy

        max_dist = 0.0
        split_idx = start
        for idx in range(start + 1, end):
            px, py = xs[idx], ys[idx]
            if seg_len_sq == 0.0:
                dist = math.hypot(px - ax, py - ay)
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len_sq))
                dist = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if dist > max_dist:
                max_dist = dist
                split_idx = idx

        if max_dist > tolerance_miles:
            keep[split_idx] = True
            stack.append((start, split_idx))
            stack.append((split_idx, end))

    return tuple(points[idx] for idx in range(n) if keep[idx])


def city_radius_miles(land_area_sqmi: float | None, max_radius_miles: float) -> float:
    if land_area_sqmi is None or land_area_sqmi <= 0:
        return 0.0
    return min(math.sqrt(land_area_sqmi / math.pi), max_radius_miles)


@dataclass(frozen=True, slots=True)
class _Polygon:
    min_lng: float
    min_lat: float
    max_lng: float
    max_lat: float
    ring: tuple[tuple[float, float], ...]


@lru_cache(maxsize=4)
def _load_boundary_polygons(path: Path) -> tuple[_Polygon, ...]:
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    polygons: list[_Polygon] = []
    for entry in raw["polygons"]:
        min_lng, min_lat, max_lng, max_lat = entry["bbox"]
        ring = tuple((float(pt[0]), float(pt[1])) for pt in entry["ring"])
        polygons.append(
            _Polygon(
                min_lng=float(min_lng),
                min_lat=float(min_lat),
                max_lng=float(max_lng),
                max_lat=float(max_lat),
                ring=ring,
            )
        )
    return tuple(polygons)


def _point_in_ring(lng: float, lat: float, ring: tuple[tuple[float, float], ...]) -> bool:
    inside = False
    j = len(ring) - 1
    for i, (xi, yi) in enumerate(ring):
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def is_in_contiguous_us(point: Coordinate, boundary_path: Path | None = None) -> bool:
    polygons = _load_boundary_polygons(boundary_path or _DEFAULT_BOUNDARY_PATH)
    lng, lat = point.lng, point.lat
    for poly in polygons:
        if (
            poly.min_lng <= lng <= poly.max_lng
            and poly.min_lat <= lat <= poly.max_lat
            and _point_in_ring(lng, lat, poly.ring)
        ):
            return True
    return False
