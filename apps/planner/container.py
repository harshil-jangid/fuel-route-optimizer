import threading
from pathlib import Path

from django.conf import settings
from django.core.cache import cache

from apps.planner.service import PlannerSettings, RoutePlanService
from apps.routing.cached import CachedGeocoder, CachedRouter
from apps.routing.chain import ChainGeocoder
from apps.routing.gazetteer import CoordinateParserGeocoder, GazetteerGeocoder
from apps.routing.ors import OrsGeocoder, OrsRouter
from apps.stations.index import StationIndex
from apps.stations.repository import StationRepository

_lock = threading.RLock()
_station_index: StationIndex | None = None
_gazetteer: GazetteerGeocoder | None = None
_service: RoutePlanService | None = None


def get_station_index() -> StationIndex:
    global _station_index
    if _station_index is not None:
        return _station_index
    with _lock:
        if _station_index is None:
            repo = StationRepository(max_city_radius_miles=float(settings.MAX_CITY_RADIUS_MILES))
            _station_index = StationIndex(repo.load_geocoded())
        return _station_index


def _get_gazetteer() -> GazetteerGeocoder:
    global _gazetteer
    if _gazetteer is not None:
        return _gazetteer
    with _lock:
        if _gazetteer is None:
            data_dir = Path(settings.DATA_DIR)
            _gazetteer = GazetteerGeocoder(
                places_path=data_dir / "us_places.csv",
                zcta_path=data_dir / "us_zcta.csv",
            )
        return _gazetteer


def get_route_plan_service() -> RoutePlanService:
    global _service
    if _service is not None:
        return _service
    with _lock:
        if _service is None:
            ors_router = OrsRouter(
                api_key=str(settings.ORS_API_KEY),
                profile=str(settings.ROUTING_PROFILE),
                timeout_seconds=float(settings.ROUTING_TIMEOUT_SECONDS),
                snap_radius_meters=float(settings.ORS_SNAP_RADIUS_METERS),
            )
            cached_router = CachedRouter(
                ors_router,
                cache,
                profile=str(settings.ROUTING_PROFILE),
                ttl_seconds=int(settings.ROUTE_CACHE_TTL_SECONDS),
            )
            ors_geocoder = CachedGeocoder(
                OrsGeocoder(
                    api_key=str(settings.ORS_API_KEY),
                    timeout_seconds=float(settings.ROUTING_TIMEOUT_SECONDS),
                ),
                cache,
            )
            resolver = ChainGeocoder(
                [CoordinateParserGeocoder(), _get_gazetteer(), ors_geocoder],
                boundary_path=Path(settings.DATA_DIR) / "us_contiguous_boundary.json",
            )
            planner_settings = PlannerSettings(
                routing_profile=str(settings.ROUTING_PROFILE),
                corridor_miles=float(settings.CORRIDOR_MILES),
                max_city_radius_miles=float(settings.MAX_CITY_RADIUS_MILES),
                densify_step_miles=float(settings.DENSIFY_STEP_MILES),
                geometry_simplify_tolerance_miles=float(settings.GEOMETRY_SIMPLIFY_TOLERANCE_MILES),
                start_fill_window_miles=float(settings.START_FILL_WINDOW_MILES),
                plan_cache_ttl_seconds=int(settings.PLAN_CACHE_TTL_SECONDS),
            )
            _service = RoutePlanService(
                router=cached_router,
                resolver=resolver,
                station_index=get_station_index(),
                cache=cache,
                settings=planner_settings,
            )
        return _service


def reset_container() -> None:
    global _station_index, _gazetteer, _service
    with _lock:
        _station_index = None
        _gazetteer = None
        _service = None
