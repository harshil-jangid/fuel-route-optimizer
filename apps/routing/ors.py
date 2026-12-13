from typing import Any

import httpx

from apps.core.geo import Coordinate
from apps.routing.exceptions import RouteNotFoundError, RoutingUnavailableError
from apps.routing.ports import GeocodeResult, Place, Route, RoutePreference, RouteResult

METERS_PER_MILE = 1609.344
DEFAULT_ORS_BASE_URL = "https://api.heigit.org/openrouteservice"
DEFAULT_PELIAS_URL = "https://api.heigit.org/pelias/v1/search"
_RETRYABLE_STATUS_CODES = frozenset({502, 503, 504})


def _parse_retry_after(header_value: str | None) -> int | None:
    if not header_value:
        return None
    try:
        return max(1, int(header_value.strip()))
    except ValueError:
        return None


def _extract_ors_error(response: httpx.Response) -> tuple[int | None, str]:
    try:
        body: dict[str, Any] = response.json()
    except ValueError:
        return None, f"Routing provider returned HTTP {response.status_code}."
    err = body.get("error")
    if isinstance(err, dict):
        code = err.get("code")
        message = str(err.get("message") or body)
        return (int(code) if isinstance(code, int) else None), message
    return None, str(err or f"Routing provider returned HTTP {response.status_code}.")


class OrsRouter:
    provider_name = "openrouteservice"

    def __init__(
        self,
        api_key: str,
        *,
        profile: str = "driving-hgv",
        timeout_seconds: float = 5.0,
        snap_radius_meters: float = 2000.0,
        base_url: str = DEFAULT_ORS_BASE_URL,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._profile = profile
        self._timeout = timeout_seconds
        self._snap_radius = snap_radius_meters
        self._base_url = base_url.rstrip("/")
        self._client = client

    def route(
        self,
        start: Coordinate,
        finish: Coordinate,
        preference: RoutePreference,
    ) -> RouteResult:
        if not self._api_key:
            raise RoutingUnavailableError("ORS_API_KEY is not configured.")

        url = f"{self._base_url}/v2/directions/{self._profile}/geojson"
        payload = {
            "coordinates": [[start.lng, start.lat], [finish.lng, finish.lat]],
            "preference": preference.value,
            "radiuses": [self._snap_radius, self._snap_radius],
        }
        headers = {
            "Authorization": self._api_key,
            "Content-Type": "application/json",
        }

        response = self._post_with_retry(url, headers=headers, json=payload)
        return self._parse_response(response)

    def _post_with_retry(
        self,
        url: str,
        *,
        headers: dict[str, str],
        json: dict[str, Any],
    ) -> httpx.Response:
        owned = self._client is None
        client = self._client or httpx.Client(timeout=self._timeout)
        try:
            last_exc: httpx.HTTPError | None = None
            for attempt in range(2):
                try:
                    response = client.post(url, headers=headers, json=json)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_exc = exc
                    if attempt == 0:
                        continue
                    raise RoutingUnavailableError(
                        "Routing provider timed out or was unreachable."
                    ) from exc

                if response.status_code in _RETRYABLE_STATUS_CODES and attempt == 0:
                    continue
                return response
            raise RoutingUnavailableError("Routing provider unavailable.") from last_exc
        finally:
            if owned:
                client.close()

    def _parse_response(self, response: httpx.Response) -> RouteResult:
        status = response.status_code
        if status == 429:
            retry_after = _parse_retry_after(response.headers.get("Retry-After"))
            raise RoutingUnavailableError(
                "Routing provider rate limit reached.",
                retry_after_seconds=retry_after,
            )
        if status in (401, 403):
            raise RoutingUnavailableError("Routing provider rejected the configured API key.")
        if status >= 500:
            raise RoutingUnavailableError(f"Routing provider error (HTTP {status}).")
        if status >= 400:
            code, message = _extract_ors_error(response)
            if code == 2004:
                raise RouteNotFoundError(
                    "Route exceeds OpenRouteService's 6,000 km single-request limit."
                )
            raise RouteNotFoundError(message)

        data: dict[str, Any] = response.json()
        features = data.get("features") or []
        if not features:
            raise RouteNotFoundError("Routing provider returned no route geometry.")

        feature = features[0]
        summary = feature["properties"]["summary"]
        coords = feature["geometry"]["coordinates"]
        points = tuple(Coordinate(lat=float(pt[1]), lng=float(pt[0])) for pt in coords)
        route = Route(
            points=points,
            distance_miles=float(summary["distance"]) / METERS_PER_MILE,
            duration_seconds=float(summary["duration"]),
        )
        return RouteResult(route=route, external_calls=1)


class OrsGeocoder:
    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float = 5.0,
        search_url: str = DEFAULT_PELIAS_URL,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._search_url = search_url
        self._client = client

    def geocode(self, query: str) -> GeocodeResult | None:
        if not self._api_key:
            return None

        owned = self._client is None
        client = self._client or httpx.Client(timeout=self._timeout)
        try:
            try:
                response = client.get(
                    self._search_url,
                    headers={"Authorization": self._api_key},
                    params={"text": query, "boundary.country": "US", "size": "1"},
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                raise RoutingUnavailableError("Geocoding provider timed out.") from exc
        finally:
            if owned:
                client.close()

        if response.status_code == 429:
            retry_after = _parse_retry_after(response.headers.get("Retry-After"))
            raise RoutingUnavailableError(
                "Geocoding provider rate limit reached.",
                retry_after_seconds=retry_after,
            )
        if response.status_code >= 500:
            raise RoutingUnavailableError(
                f"Geocoding provider error (HTTP {response.status_code})."
            )
        if response.status_code != 200:
            return None

        features = response.json().get("features") or []
        if not features:
            return None

        top = features[0]
        props = top.get("properties") or {}
        coords = top["geometry"]["coordinates"]
        label = str(props.get("label") or query)
        place = Place(
            label=label,
            point=Coordinate(lat=float(coords[1]), lng=float(coords[0])),
            from_local=False,
        )
        return GeocodeResult(place=place, external_calls=1)
