import math
from typing import Any

from rest_framework import status
from rest_framework.exceptions import APIException, Throttled, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

from apps.core.exceptions import (
    LocationNotFoundError,
    NoFeasiblePlanError,
    OutsideServiceAreaError,
    RouteNotFoundError,
    RoutingUnavailableError,
    UnknownStrategyError,
)

PROBLEM_CONTENT_TYPE = "application/problem+json"


def _problem_response(
    *,
    problem_type: str,
    title: str,
    status_code: int,
    detail: str,
    extra: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> Response:
    body: dict[str, Any] = {
        "type": f"/problems/{problem_type}",
        "title": title,
        "status": status_code,
        "detail": detail,
    }
    if extra:
        body.update(extra)
    return Response(
        body,
        status=status_code,
        headers=headers,
        content_type=PROBLEM_CONTENT_TYPE,
    )


def problem_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    if isinstance(exc, UnknownStrategyError):
        return _problem_response(
            problem_type="unknown-strategy",
            title="Unknown fuel strategy",
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
            extra={"valid_strategies": list(exc.valid_strategies)},
        )
    if isinstance(exc, LocationNotFoundError):
        return _problem_response(
            problem_type="location-not-found",
            title="Location not found",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    if isinstance(exc, OutsideServiceAreaError):
        return _problem_response(
            problem_type="outside-service-area",
            title="Location outside service area",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    if isinstance(exc, RouteNotFoundError):
        return _problem_response(
            problem_type="route-not-found",
            title="Route not found",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    if isinstance(exc, NoFeasiblePlanError):
        return _problem_response(
            problem_type="no-feasible-plan",
            title="No feasible fuel plan",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
            extra={
                "reason": exc.reason,
                "gap_start_mile": exc.gap_start_mile,
                "gap_end_mile": exc.gap_end_mile,
            },
        )
    if isinstance(exc, RoutingUnavailableError):
        extra: dict[str, Any] = {}
        headers: dict[str, str] = {}
        if exc.retry_after_seconds is not None:
            extra["retry_after_seconds"] = exc.retry_after_seconds
            headers["Retry-After"] = str(exc.retry_after_seconds)
        return _problem_response(
            problem_type="routing-unavailable",
            title="Routing provider unavailable",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
            extra=extra or None,
            headers=headers or None,
        )
    if isinstance(exc, ValidationError):
        return _problem_response(
            problem_type="invalid-request",
            title="Invalid request parameters",
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_flatten_validation_detail(exc.detail),
        )
    if isinstance(exc, Throttled):
        raw_wait = getattr(exc, "wait", None)
        wait = math.ceil(raw_wait) if isinstance(raw_wait, (int, float)) else None
        extra_t = {"retry_after_seconds": wait} if wait is not None else None
        headers_t = {"Retry-After": str(wait)} if wait is not None else None
        return _problem_response(
            problem_type="throttled",
            title="Request rate limit exceeded",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc.detail),
            extra=extra_t,
            headers=headers_t,
        )
    if isinstance(exc, APIException):
        return _problem_response(
            problem_type="api-error",
            title=exc.default_detail if isinstance(exc.default_detail, str) else "API error",
            status_code=exc.status_code,
            detail=str(exc.detail),
        )

    return exception_handler(exc, context)


def _flatten_validation_detail(detail: Any) -> str:
    if isinstance(detail, dict):
        parts = [f"{field}: {_flatten_validation_detail(err)}" for field, err in detail.items()]
        return "; ".join(parts)
    if isinstance(detail, list):
        return ", ".join(_flatten_validation_detail(item) for item in detail)
    return str(detail)
