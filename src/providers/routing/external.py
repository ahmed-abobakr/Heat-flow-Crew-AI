"""External-routing seam; no vendor is approved for the MVP yet."""

from __future__ import annotations

from typing import Protocol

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
        self, transport: AsyncRoutingTransport | None = None, max_alternatives: int = 3
    ) -> None:
        if max_alternatives < 1:
            raise ValueError("max_alternatives must be positive")
        self._transport = transport
        self._max_alternatives = max_alternatives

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
        routes = await self._transport.get_routes(
            origin, destination, mode, alternatives, waypoints
        )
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
                1,
                0,
            ),
        )


def _matches_request(route: RoutePlan, origin: Coordinate, destination: Coordinate) -> bool:
    return (
        route.segments[0].start.latitude == origin.latitude
        and route.segments[0].start.longitude == origin.longitude
        and route.segments[-1].end.latitude == destination.latitude
        and route.segments[-1].end.longitude == destination.longitude
    )
