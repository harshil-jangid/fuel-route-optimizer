from collections.abc import Sequence
from pathlib import Path

from apps.core.geo import is_in_contiguous_us
from apps.routing.exceptions import LocationNotFoundError, OutsideServiceAreaError
from apps.routing.ports import Geocoder, GeocodeResult


class ChainGeocoder:
    def __init__(
        self,
        geocoders: Sequence[Geocoder],
        *,
        boundary_path: Path | None = None,
    ) -> None:
        self._geocoders = tuple(geocoders)
        self._boundary_path = boundary_path

    def resolve(self, query: str) -> GeocodeResult:
        for geocoder in self._geocoders:
            result = geocoder.geocode(query)
            if result is not None:
                if not result.place.from_local and not is_in_contiguous_us(
                    result.place.point, self._boundary_path
                ):
                    raise OutsideServiceAreaError(query)
                return result
        raise LocationNotFoundError(query)
