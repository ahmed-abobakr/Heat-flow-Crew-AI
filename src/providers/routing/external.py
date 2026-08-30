"""External-routing seam; no vendor is approved for the MVP yet."""

from __future__ import annotations

import asyncio
from time import monotonic
from typing import Protocol

import httpx

from src.domain.enums import RouteMode
from src.domain.models import Coordinate, RoutePlan
from src.providers.status import (
    ProviderError,
    ProviderOutcome,
    ProviderResource,
    ProviderResult,
    ProviderStatus,
)


class AsyncRoutingTransport(Protocol):
    """Injectable normalized transport for an approved external routing adapter."""

    async def get_routes(
        self,
        origin: Coordinate,
        destination: Coordinate,
        mode: RouteMode,
        alternatives: int,
        waypoints: list[Coordinate] | None = None,
    ) -> list[RoutePlan]: ...


class ExternalRoutingProvider:
    def __init__(
        self,
        transport: AsyncRoutingTransport | None = None,
        max_alternatives: int = 3,
        timeout_seconds: float = 8,
        max_attempts: int = 2,
    ) -> None:
        if max_alternatives < 1 or timeout_seconds <= 0 or max_attempts < 1:
            raise ValueError("routing configuration is invalid")
        self._transport = transport
        self._max_alternatives = max_alternatives
        self._timeout_seconds = timeout_seconds
        self._max_attempts = max_attempts

    async def get_routes(
        self,
        origin: Coordinate,
        destination: Coordinate,
        mode: RouteMode,
        alternatives: int,
        waypoints: list[Coordinate] | None = None,
    ) -> ProviderResult[list[RoutePlan]]:
        if alternatives < 1 or alternatives > self._max_alternatives:
            raise ProviderError("invalid_route_alternative_count")
        if self._transport is None:
            raise ProviderError("routing_provider_unavailable")
        started_at = monotonic()
        failure_reason = "routing_timeout"
        for attempt in range(1, self._max_attempts + 1):
            try:
                routes = await asyncio.wait_for(
                    self._transport.get_routes(origin, destination, mode, alternatives, waypoints),
                    timeout=self._timeout_seconds,
                )
                break
            except TimeoutError:
                failure_reason = "routing_timeout"
                if attempt == self._max_attempts:
                    raise ProviderError(failure_reason) from None
            except (OSError, httpx.NetworkError):
                failure_reason = "routing_connection_error"
                if attempt == self._max_attempts:
                    raise ProviderError(failure_reason) from None
        else:  # pragma: no cover - loop always exits by break or raise
            raise ProviderError(failure_reason)
        if not routes or len(routes) > alternatives:
            raise ProviderError("routing_invalid_response")
        for route in routes:
            if route.mode != mode or not _matches_request(route, origin, destination):
                raise ProviderError("routing_invalid_response")
        return ProviderResult(
            routes,
            ProviderStatus(
                "external_routing",
                ProviderResource.ROUTING,
                ProviderOutcome.LIVE,
                "Live route geometry",
                attempt,
                int((monotonic() - started_at) * 1000),
            ),
        )


def _matches_request(route: RoutePlan, origin: Coordinate, destination: Coordinate) -> bool:
    return (
        route.segments[0].start.latitude == origin.latitude
        and route.segments[0].start.longitude == origin.longitude
        and route.segments[-1].end.latitude == destination.latitude
        and route.segments[-1].end.longitude == destination.longitude
    )
