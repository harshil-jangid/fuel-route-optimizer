import hashlib

from apps.core.geo import Coordinate
from apps.core.text import collapse_whitespace
from apps.routing.ports import (
    CacheBackend,
    Geocoder,
    GeocodeResult,
    Place,
    Route,
    RoutePreference,
    Router,
    RouteResult,
)

_MISS_SENTINEL = object()


class CachedRouter:
    def __init__(
        self,
        inner: Router,
        cache: CacheBackend,
        *,
        profile: str = "driving-hgv",
        ttl_seconds: int = 86400,
    ) -> None:
        self._inner = inner
        self._cache = cache
        self._profile = profile
        self._ttl = ttl_seconds
        self.provider_name = inner.provider_name

    def route(
        self,
        start: Coordinate,
        finish: Coordinate,
        preference: RoutePreference,
    ) -> RouteResult:
        key = self._key(start, finish, preference)
        cached = self._cache.get(key)
        if isinstance(cached, Route):
            return RouteResult(route=cached, external_calls=0)
        result = self._inner.route(start, finish, preference)
        self._cache.set(key, result.route, self._ttl)
        return result

    def _key(self, start: Coordinate, finish: Coordinate, preference: RoutePreference) -> str:
        raw = (
            f"{self.provider_name}|{self._profile}|{preference.value}|"
            f"{start.lat:.5f},{start.lng:.5f}|{finish.lat:.5f},{finish.lng:.5f}"
        )
        return "route:" + hashlib.sha256(raw.encode("ascii")).hexdigest()[:24]


class CachedGeocoder:
    def __init__(
        self,
        inner: Geocoder,
        cache: CacheBackend,
        *,
        ttl_seconds: int = 604800,
    ) -> None:
        self._inner = inner
        self._cache = cache
        self._ttl = ttl_seconds

    def geocode(self, query: str) -> GeocodeResult | None:
        key = self._key(query)
        cached = self._cache.get(key, _MISS_SENTINEL)
        if cached is not _MISS_SENTINEL:
            if cached is None:
                return None
            if isinstance(cached, Place):
                return GeocodeResult(place=cached, external_calls=0)

        result = self._inner.geocode(query)
        self._cache.set(key, result.place if result is not None else None, self._ttl)
        return result

    def _key(self, query: str) -> str:
        normalized = collapse_whitespace(query).lower()
        return "geo:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]
