from typing import Literal

InfeasibleReason = Literal["range_gap", "no_station_near_start"]


class DomainError(Exception):
    pass


class UnknownStrategyError(DomainError):
    def __init__(self, strategy: str, valid_strategies: tuple[str, ...]) -> None:
        self.strategy = strategy
        self.valid_strategies = valid_strategies
        super().__init__(
            f"Unknown strategy '{strategy}'. Valid strategies: {', '.join(valid_strategies)}"
        )


class NoFeasiblePlanError(DomainError):
    def __init__(
        self,
        gap_start_mile: float,
        gap_end_mile: float,
        reason: InfeasibleReason = "range_gap",
    ) -> None:
        self.gap_start_mile = round(gap_start_mile, 2)
        self.gap_end_mile = round(gap_end_mile, 2)
        self.reason = reason
        if reason == "no_station_near_start":
            msg = f"No fuel station found within start fill window before mile {self.gap_end_mile}."
        else:
            msg = (
                f"Infeasible fuel gap between mile {self.gap_start_mile} "
                f"and mile {self.gap_end_mile}."
            )
        super().__init__(msg)


class LocationNotFoundError(DomainError):
    def __init__(self, query: str) -> None:
        self.query = query
        super().__init__(f"Could not resolve location: '{query}'.")


class OutsideServiceAreaError(DomainError):
    def __init__(self, query: str) -> None:
        self.query = query
        super().__init__(f"Location is outside the contiguous United States: '{query}'.")


class RouteNotFoundError(DomainError):
    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


class RoutingUnavailableError(DomainError):
    def __init__(self, detail: str, retry_after_seconds: int | None = None) -> None:
        self.detail = detail
        self.retry_after_seconds = retry_after_seconds
        super().__init__(detail)
