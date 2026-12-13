from collections.abc import Callable, Mapping

from apps.core.exceptions import UnknownStrategyError
from apps.planner.strategies.base import FuelStrategy, StrategyOptions
from apps.planner.strategies.exact import ExactCheapest
from apps.planner.strategies.fewest_stops import FewestStops
from apps.planner.strategies.greedy import GreedyCheapest

STRATEGIES: Mapping[str, Callable[[StrategyOptions], FuelStrategy]] = {
    GreedyCheapest.name: GreedyCheapest,
    ExactCheapest.name: ExactCheapest,
    FewestStops.name: FewestStops,
}


def build_strategy(name: str, options: StrategyOptions | None = None) -> FuelStrategy:
    opts = options or StrategyOptions()
    try:
        return STRATEGIES[name](opts)
    except KeyError:
        raise UnknownStrategyError(name, tuple(sorted(STRATEGIES))) from None
