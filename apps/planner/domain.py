from dataclasses import dataclass
from decimal import Decimal

from apps.core.geo import Coordinate


@dataclass(frozen=True, slots=True)
class Vehicle:
    mpg: float = 10.0
    range_miles: float = 500.0

    @property
    def tank_gallons(self) -> float:
        return self.range_miles / self.mpg


@dataclass(frozen=True, slots=True)
class Station:
    id: int
    name: str
    address: str
    city: str
    state: str
    point: Coordinate
    price: Decimal
    city_radius_miles: float = 0.0


@dataclass(frozen=True, slots=True)
class StationOnRoute:
    station: Station
    mile: float
    off_route_miles: float


@dataclass(frozen=True, slots=True)
class FuelStop:
    stop: StationOnRoute
    gallons: Decimal
    cost: Decimal


@dataclass(frozen=True, slots=True)
class FuelPlan:
    stops: tuple[FuelStop, ...]
    gallons_bought: Decimal
    gallons_used: Decimal
    total_cost: Decimal
