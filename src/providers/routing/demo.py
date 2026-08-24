"""Validated, scenario-backed route provider used offline and as a fallback."""

# ruff: noqa: E501

from __future__ import annotations

from time import monotonic

from src.domain.enums import RouteMode
from src.domain.models import Coordinate, RoutePlan
from src.domain.scenario_repository import ScenarioRepository
from src.providers.status import (
    ProviderError,
    ProviderOutcome,
    ProviderResource,
    ProviderResult,
    ProviderStatus,
)


class DemoRoutingProvider:
    def __init__(self, repository: ScenarioRepository, max_alternatives: int = 3) -> None:
        self._repository = repository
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
        started = monotonic()
        routes = self._matching_routes(origin, destination, mode, waypoints)
        if not routes:
            raise ProviderError("demo_route_not_found")
        return ProviderResult(
            value=routes[:alternatives],
            status=ProviderStatus(
                "demo_routing",
                ProviderResource.ROUTING,
                ProviderOutcome.DEMO,
                "Demo route geometry",
                1,
                int((monotonic() - started) * 1000),
            ),
        )

    def _matching_routes(
        self,
        origin: Coordinate,
        destination: Coordinate,
        mode: RouteMode,
        waypoints: list[Coordinate] | None,
    ) -> list[RoutePlan]:
        if mode == RouteMode.PEDESTRIAN:
            journey = self._repository.load_pedestrian_journey()
            routes = list(journey.candidate_routes)
        elif mode == RouteMode.DELIVERY:
            scenario = self._repository.load_delivery_scenario()
            routes = [plan.route for plan in scenario.candidate_plans]
        else:
            raise ProviderError("unsupported_route_mode")
        result = [
            route
            for route in routes
            if _same_position(route.segments[0].start, origin)
            and _same_position(route.segments[-1].end, destination)
        ]
        if waypoints:
            result = [route for route in result if _matches_waypoints(route, waypoints)]
        return result


def _same_position(first: Coordinate, second: Coordinate) -> bool:
    return first.latitude == second.latitude and first.longitude == second.longitude


def _matches_waypoints(route: RoutePlan, waypoints: list[Coordinate]) -> bool:
    endpoints = [segment.end for segment in route.segments[:-1]]
    return len(endpoints) == len(waypoints) and all(
        _same_position(a, b) for a, b in zip(endpoints, waypoints, strict=True)
    )
