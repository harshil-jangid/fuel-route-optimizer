import hashlib
import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray
from scipy.spatial import cKDTree

from apps.core.geo import (
    Coordinate,
    chord_to_miles_array,
    coords_to_unit_vectors,
    densify_route,
    miles_to_chord,
)
from apps.planner.domain import Station, StationOnRoute

_MILES_PER_DEGREE_LAT = 69.0
_SAME_MILE_EPS = 1e-6


def _compute_checksum(stations: Sequence[Station]) -> str:
    digest = hashlib.sha256()
    for station in sorted(stations, key=lambda s: s.id):
        line = (
            f"{station.id}|{station.price:.6f}|{station.point.lat:.6f}|"
            f"{station.point.lng:.6f}|{station.city_radius_miles:.3f}\n"
        )
        digest.update(line.encode("ascii"))
    return digest.hexdigest()[:12]


def _cheapest_per_coordinate(stations: Sequence[Station]) -> tuple[Station, ...]:
    best: dict[tuple[float, float], Station] = {}
    for station in stations:
        coord_key = (round(station.point.lat, 6), round(station.point.lng, 6))
        existing = best.get(coord_key)
        if existing is None or (station.price, station.id) < (existing.price, existing.id):
            best[coord_key] = station
    return tuple(sorted(best.values(), key=lambda s: s.id))


class StationIndex:
    def __init__(self, stations: Sequence[Station]) -> None:
        self.total_stations = len(stations)
        self.checksum = _compute_checksum(stations)
        self._stations = _cheapest_per_coordinate(stations)
        self.indexed_points = len(self._stations)

        if self._stations:
            self._lats: NDArray[np.float64] = np.array(
                [s.point.lat for s in self._stations], dtype=np.float64
            )
            self._lngs: NDArray[np.float64] = np.array(
                [s.point.lng for s in self._stations], dtype=np.float64
            )
            self._unit_vecs: NDArray[np.float64] = coords_to_unit_vectors(self._lats, self._lngs)
            self._radii_miles: NDArray[np.float64] = np.array(
                [s.city_radius_miles for s in self._stations], dtype=np.float64
            )
        else:
            self._lats = np.empty(0, dtype=np.float64)
            self._lngs = np.empty(0, dtype=np.float64)
            self._unit_vecs = np.empty((0, 3), dtype=np.float64)
            self._radii_miles = np.empty(0, dtype=np.float64)

    def along(
        self,
        points: Sequence[Coordinate],
        distance_miles: float,
        corridor_miles: float,
        *,
        densify_step_miles: float = 0.5,
        max_city_radius_miles: float = 10.0,
    ) -> tuple[StationOnRoute, ...]:
        if distance_miles <= 0 or len(points) < 2 or not self._stations:
            return ()

        r_lats, r_lngs, cum_miles = densify_route(points, densify_step_miles)
        haversine_total = float(cum_miles[-1])
        if haversine_total <= 0.0:
            return ()

        max_corridor = corridor_miles + max(0.0, max_city_radius_miles)
        min_lat = float(np.min(r_lats))
        max_lat = float(np.max(r_lats))
        min_lng = float(np.min(r_lngs))
        max_lng = float(np.max(r_lngs))

        lat_pad = max_corridor / _MILES_PER_DEGREE_LAT
        max_abs_lat = max(abs(min_lat), abs(max_lat))
        cos_lat = max(0.1, math.cos(math.radians(max_abs_lat)))
        lng_pad = max_corridor / (_MILES_PER_DEGREE_LAT * cos_lat)

        in_box = (
            (self._lats >= min_lat - lat_pad)
            & (self._lats <= max_lat + lat_pad)
            & (self._lngs >= min_lng - lng_pad)
            & (self._lngs <= max_lng + lng_pad)
        )
        candidate_indices = np.flatnonzero(in_box)
        if candidate_indices.size == 0:
            return ()

        route_vecs = coords_to_unit_vectors(r_lats, r_lngs)
        tree = cKDTree(route_vecs)
        max_chord = miles_to_chord(max_corridor)
        chords, route_idx = tree.query(
            self._unit_vecs[candidate_indices],
            distance_upper_bound=max_chord,
        )

        valid_mask = np.isfinite(chords) & (route_idx < route_vecs.shape[0])
        if not np.any(valid_mask):
            return ()

        matched_station_indices = candidate_indices[valid_mask]
        matched_route_indices = route_idx[valid_mask]
        off_route = chord_to_miles_array(chords[valid_mask])
        effective_corridor = corridor_miles + np.minimum(
            self._radii_miles[matched_station_indices],
            max(0.0, max_city_radius_miles),
        )
        within_corridor = off_route <= effective_corridor
        if not np.any(within_corridor):
            return ()

        scale = distance_miles / haversine_total
        raw_matches: list[StationOnRoute] = []
        for s_idx, r_idx, dist_mi in zip(
            matched_station_indices[within_corridor],
            matched_route_indices[within_corridor],
            off_route[within_corridor],
            strict=True,
        ):
            mile = float(cum_miles[int(r_idx)]) * scale
            raw_matches.append(
                StationOnRoute(
                    station=self._stations[int(s_idx)],
                    mile=mile,
                    off_route_miles=float(dist_mi),
                )
            )

        raw_matches.sort(key=lambda m: (m.mile, m.station.price, m.station.id))
        deduped: list[StationOnRoute] = []
        for match in raw_matches:
            if deduped and abs(match.mile - deduped[-1].mile) <= _SAME_MILE_EPS:
                continue
            deduped.append(match)
        return tuple(deduped)
