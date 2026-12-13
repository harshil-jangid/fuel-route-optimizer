from apps.core.geo import Coordinate, city_radius_miles
from apps.planner.domain import Station
from apps.stations.models import TruckStop


class StationRepository:
    def __init__(self, max_city_radius_miles: float = 10.0) -> None:
        self._max_city_radius_miles = max_city_radius_miles

    def load_geocoded(self) -> tuple[Station, ...]:
        queryset = (
            TruckStop.objects.select_related("city")
            .filter(lat__isnull=False, lng__isnull=False)
            .order_by("opis_id")
        )
        stations: list[Station] = []
        for stop in queryset:
            assert stop.lat is not None and stop.lng is not None
            uses_city_point = stop.lat == stop.city.lat and stop.lng == stop.city.lng
            radius = (
                city_radius_miles(stop.city.land_area_sqmi, self._max_city_radius_miles)
                if uses_city_point
                else 0.0
            )
            stations.append(
                Station(
                    id=stop.opis_id,
                    name=stop.name,
                    address=stop.address,
                    city=stop.city.name,
                    state=stop.city.state,
                    point=Coordinate(lat=stop.lat, lng=stop.lng),
                    price=stop.price,
                    city_radius_miles=radius,
                )
            )
        return tuple(stations)
