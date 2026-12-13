# 07 · API

One GET endpoint returns the whole plan, a second serves the map from the cached plan, and a health check reports the index. The contract is [openapi.yaml](openapi.yaml), which wins over this page if they ever disagree.

## Endpoints

| Method and path | Purpose | Main responses |
| --- | --- | --- |
| `GET /api/v1/route-plan` | Route, stops, gallons, cost, GeoJSON, map link | 200, 400, 422, 429, 503 |
| `GET /api/v1/route-plan/map` | Leaflet map of the same plan | 200 HTML, 400, 422, 429, 503 |
| `GET /healthz` | Database up, stations indexed, data checksum | 200, 503 |

## Query parameters

Both route-plan endpoints take the same parameters, so `map_url` carries them all and the map reads the same cache entry.

| Name | Required | Default | Values |
| --- | --- | --- | --- |
| `start` | yes | | "City, ST", 5-digit US ZIP, a US street address, or "lat,lng" |
| `finish` | yes | | same |
| `strategy` | no | `cheapest` | `cheapest`, `cheapest-exact`, `fewest-stops` |
| `route` | no | `recommended` | `recommended`, `fastest`, `shortest` |
| `stop_penalty` | no | 0 | dollars per stop; `cheapest-exact` only |
| `start_fuel_gallons` | no | 0 | 0 to 50 |

## Design notes

- GET with query params makes the plan cacheable, bookmarkable and easy to test in Postman.
- Money and gallons are strings with fixed decimals, so no client sees float noise such as 131.89999. Every stop reconciles `round_cents(gallons * price_per_gallon) == cost`, and `total_fuel_cost` is the sum of stop costs.
- Geometry is GeoJSON in `[lng, lat]` order: `route.geometry` holds the simplified `LineString` (~100 m tolerance), and `geojson` holds a complete `FeatureCollection` (route line + start, finish and stop points) ready to paste into `geojson.io` or feed into Leaflet.
- `meta.routing_calls`, `meta.geocoding_calls`, `meta.cache` and the `X-Cache` header make external API usage transparent.
- `meta.strategy` and `meta.route_preference` name what produced the plan.
- Errors follow RFC 9457 `application/problem+json`, with extra fields such as `gap_start_mile`, `gap_end_mile`, `reason` or `valid_strategies` where helpful.

## Example

```http
GET /api/v1/route-plan?start=Chicago,%20IL&finish=Dallas,%20TX
```

```json
{
  "start": {"query": "Chicago, IL", "label": "Chicago, IL", "point": {"lat": 41.8781, "lng": -87.6298}},
  "finish": {"query": "Dallas, TX", "label": "Dallas, TX", "point": {"lat": 32.7767, "lng": -96.797}},
  "route": {"distance_miles": 967.4, "duration_hours": 14.6, "geometry": {"type": "LineString", "coordinates": [[-87.6298, 41.8781], [-93.0, 37.0], [-96.797, 32.7767]]}},
  "geojson": {
    "type": "FeatureCollection",
    "features": [
      {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[-87.6298, 41.8781], [-93.0, 37.0], [-96.797, 32.7767]]}, "properties": {"kind": "route", "distance_miles": 967.4}},
      {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-87.6298, 41.8781]}, "properties": {"kind": "start", "label": "Chicago, IL"}},
      {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-87.85, 41.72]}, "properties": {"kind": "fuel_stop", "sequence": 1, "name": "START CORRIDOR TRAVEL CENTER", "price_per_gallon": "3.159", "gallons": "48.050", "cost": "151.79"}},
      {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-93.0, 37.0]}, "properties": {"kind": "fuel_stop", "sequence": 2, "name": "MIDWAY TRAVEL CENTER", "price_per_gallon": "3.059", "gallons": "48.690", "cost": "148.94"}},
      {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-96.797, 32.7767]}, "properties": {"kind": "finish", "label": "Dallas, TX"}}
    ]
  },
  "fuel_stops": [
    {
      "sequence": 1, "truck_stop_id": 10001, "name": "START CORRIDOR TRAVEL CENTER",
      "address": "I-55, EXIT 274", "city": "Bolingbrook", "state": "IL",
      "point": {"lat": 41.72, "lng": -87.85}, "mile_marker": 14.2, "off_route_miles": 0.8,
      "price_per_gallon": "3.159", "gallons": "48.050", "cost": "151.79"
    },
    {
      "sequence": 2, "truck_stop_id": 12345, "name": "MIDWAY TRAVEL CENTER",
      "address": "I-44, EXIT 100", "city": "Marshfield", "state": "MO",
      "point": {"lat": 37.0, "lng": -93.0}, "mile_marker": 480.5, "off_route_miles": 1.4,
      "price_per_gallon": "3.059", "gallons": "48.690", "cost": "148.94"
    }
  ],
  "summary": {"total_fuel_cost": "300.73", "gallons_bought": "96.740", "gallons_used": "96.740", "stops_count": 2, "mpg": 10, "range_miles": 500, "start_fuel_gallons": 0},
  "map_url": "http://localhost:8000/api/v1/route-plan/map?start=Chicago%2C%20IL&finish=Dallas%2C%20TX",
  "meta": {"cache": "miss", "routing_calls": 1, "geocoding_calls": 0, "routing_provider": "openrouteservice", "strategy": "cheapest", "route_preference": "recommended", "data_checksum": "3f9a2c1e", "took_ms": 640}
}
```

Shape only: the numbers are internally consistent placeholders, not live ORS results.

## Errors

| Status | Problem type | When |
| --- | --- | --- |
| 400 | `invalid-request` | Missing or malformed parameters |
| 400 | `unknown-strategy` | `strategy` not registered; body lists `valid_strategies` |
| 422 | `location-not-found` | A place cannot be resolved |
| 422 | `outside-service-area` | A place is outside the contiguous US lower-48 polygon |
| 422 | `route-not-found` | The provider finds no road route (or route exceeds 6,000 km limit) |
| 422 | `no-feasible-plan` | A gap exceeds range or no station near empty start; body has `gap_start_mile`, `gap_end_mile`, `reason` |
| 429 | `throttled` | More than 60 requests a minute (`Retry-After` header set) |
| 503 | `routing-unavailable` | Provider down or rate-limited; `Retry-After` when known |
