from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from apps.core.geo import Coordinate


class RoutePreference(StrEnum):
    RECOMMENDED = "recommended"
    FASTEST = "fastest"
    SHORTEST = "shortest"


@dataclass(frozen=True, slots=True)
class Place:
    label: str
    point: Coordinate
    from_local: bool = True


@dataclass(frozen=True, slots=True)
class GeocodeResult:
    place: Place
    external_calls: int = 0


@dataclass(frozen=True, slots=True)
class Route:
    points: tuple[Coordinate, ...]
    distance_miles: float
    duration_seconds: float


@dataclass(frozen=True, slots=True)
class RouteResult:
    route: Route
    external_calls: int = 0


class CacheBackend(Protocol):
    def get(self, key: str, default: Any = None) -> Any: ...

    def set(self, key: str, value: Any, timeout: int | None = None) -> None: ...


class Router(Protocol):
    provider_name: str

    def route(
        self,
        start: Coordinate,
        finish: Coordinate,
        preference: RoutePreference,
    ) -> RouteResult: ...


class Geocoder(Protocol):
    def geocode(self, query: str) -> GeocodeResult | None: ...
