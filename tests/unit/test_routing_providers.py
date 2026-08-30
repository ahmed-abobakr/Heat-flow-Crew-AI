from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from src.config import Settings, _policy_defaults
from src.domain.enums import RouteMode
from src.domain.models import Coordinate, RoutePlan
from src.domain.scenario_repository import ScenarioRepository
from src.providers.factory import RoutingFallbackProvider, build_providers
from src.providers.routing.demo import DemoRoutingProvider
from src.providers.routing.external import ExternalRoutingProvider
from src.providers.status import ProviderError, ProviderOutcome

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


def settings_with(**overrides: object) -> Settings:
    defaults = _policy_defaults()
    defaults.update(overrides)
    return Settings(**defaults)


def test_demo_routing_returns_valid_pedestrian_fixture_routes() -> None:
    journey = ScenarioRepository(DATA).load_pedestrian_journey()
    provider = DemoRoutingProvider(ScenarioRepository(DATA))

    result = asyncio.run(
        provider.get_routes(journey.origin, journey.destination, RouteMode.PEDESTRIAN, 3)
    )

    assert [route.id for route in result.value] == [
        "walk_route_fastest",
        "walk_route_balanced",
        "walk_route_coolest",
    ]
    assert result.status.summary == "Demo route geometry"
    assert all(route.mode is RouteMode.PEDESTRIAN for route in result.value)


def test_demo_routing_rejects_unmatched_or_excessive_requests() -> None:
    provider = DemoRoutingProvider(ScenarioRepository(DATA), max_alternatives=3)
    origin = Coordinate(latitude=0, longitude=0)
    destination = Coordinate(latitude=1, longitude=1)

    with pytest.raises(ProviderError, match="demo_route_not_found"):
        asyncio.run(provider.get_routes(origin, destination, RouteMode.PEDESTRIAN, 1))
    with pytest.raises(ProviderError, match="invalid_route_alternative_count"):
        asyncio.run(provider.get_routes(origin, destination, RouteMode.PEDESTRIAN, 4))


def test_routing_timeout_uses_demo_geometry_with_safe_reason() -> None:
    class TimeoutRoutingProvider:
        async def get_routes(self, *_: object, **__: object) -> object:
            raise TimeoutError()

    journey = ScenarioRepository(DATA).load_pedestrian_journey()
    provider = RoutingFallbackProvider(
        TimeoutRoutingProvider(), DemoRoutingProvider(ScenarioRepository(DATA))
    )

    result = asyncio.run(
        provider.get_routes(journey.origin, journey.destination, RouteMode.PEDESTRIAN, 2)
    )

    assert result.status.outcome is ProviderOutcome.DEMO
    assert result.status.fallback_reason == "provider_timeout"
    assert result.status.summary == "Demo route geometry"


def test_failed_routing_fallback_returns_safe_failed_status() -> None:
    class TimeoutRoutingProvider:
        async def get_routes(self, *_: object, **__: object) -> object:
            raise TimeoutError()

    provider = RoutingFallbackProvider(
        TimeoutRoutingProvider(), DemoRoutingProvider(ScenarioRepository(DATA))
    )
    origin = Coordinate(latitude=0, longitude=0)
    destination = Coordinate(latitude=1, longitude=1)

    with pytest.raises(ProviderError, match="routing_fallback_unavailable") as captured:
        asyncio.run(provider.get_routes(origin, destination, RouteMode.PEDESTRIAN, 1))

    assert captured.value.status is not None
    assert captured.value.status.outcome is ProviderOutcome.FAILED


def test_factory_replaces_demo_routing_with_external_fallback_seam() -> None:
    journey = ScenarioRepository(DATA).load_pedestrian_journey()
    providers = build_providers(
        settings_with(routing_provider="external", routing_api_key="configured-key"),
        ScenarioRepository(DATA),
    )

    result = asyncio.run(
        providers.routing.get_routes(journey.origin, journey.destination, RouteMode.PEDESTRIAN, 2)
    )

    assert isinstance(providers.routing, RoutingFallbackProvider)
    assert result.status.outcome is ProviderOutcome.DEMO
    assert result.status.fallback_reason == "routing_provider_unavailable"


def test_external_routing_provider_uses_injected_normalized_transport() -> None:
    journey = ScenarioRepository(DATA).load_pedestrian_journey()

    class LiveTransport:
        async def get_routes(
            self,
            origin: Coordinate,
            destination: Coordinate,
            mode: RouteMode,
            alternatives: int,
            waypoints: list[Coordinate] | None = None,
        ) -> list[RoutePlan]:
            assert origin == journey.origin
            assert destination == journey.destination
            assert mode is RouteMode.PEDESTRIAN
            assert alternatives == 2
            assert waypoints is None
            return list(journey.candidate_routes[:2])

    provider = ExternalRoutingProvider(LiveTransport())

    result = asyncio.run(
        provider.get_routes(journey.origin, journey.destination, RouteMode.PEDESTRIAN, 2)
    )

    assert result.status.outcome is ProviderOutcome.LIVE
    assert [route.id for route in result.value] == ["walk_route_fastest", "walk_route_balanced"]


def test_external_routing_provider_bounds_hanging_transport() -> None:
    class HangingTransport:
        async def get_routes(self, *_: object, **__: object) -> list[RoutePlan]:
            await asyncio.sleep(1)
            return []

    journey = ScenarioRepository(DATA).load_pedestrian_journey()
    provider = ExternalRoutingProvider(HangingTransport(), timeout_seconds=0.01)

    with pytest.raises(ProviderError, match="routing_timeout"):
        asyncio.run(
            provider.get_routes(journey.origin, journey.destination, RouteMode.PEDESTRIAN, 2)
        )


def test_external_routing_provider_retries_after_a_timeout() -> None:
    journey = ScenarioRepository(DATA).load_pedestrian_journey()

    class FlakyTransport:
        def __init__(self) -> None:
            self.calls = 0

        async def get_routes(self, *_: object, **__: object) -> list[RoutePlan]:
            self.calls += 1
            if self.calls == 1:
                raise TimeoutError()
            return list(journey.candidate_routes[:2])

    transport = FlakyTransport()
    provider = ExternalRoutingProvider(transport, max_attempts=2)

    result = asyncio.run(
        provider.get_routes(journey.origin, journey.destination, RouteMode.PEDESTRIAN, 2)
    )

    assert transport.calls == 2
    assert result.status.attempts == 2


def test_external_routing_provider_retries_after_a_connection_error() -> None:
    journey = ScenarioRepository(DATA).load_pedestrian_journey()

    class FlakyTransport:
        def __init__(self) -> None:
            self.calls = 0

        async def get_routes(self, *_: object, **__: object) -> list[RoutePlan]:
            self.calls += 1
            if self.calls == 1:
                raise OSError("transport temporarily unavailable")
            return list(journey.candidate_routes[:2])

    transport = FlakyTransport()
    provider = ExternalRoutingProvider(transport, max_attempts=2)

    result = asyncio.run(
        provider.get_routes(journey.origin, journey.destination, RouteMode.PEDESTRIAN, 2)
    )

    assert transport.calls == 2
    assert result.status.attempts == 2


def test_external_routing_provider_rejects_requests_above_its_configured_limit() -> None:
    provider = ExternalRoutingProvider(max_alternatives=2)
    origin = Coordinate(latitude=30.0444, longitude=31.2357)
    destination = Coordinate(latitude=30.0422, longitude=31.2248)

    with pytest.raises(ProviderError, match="invalid_route_alternative_count"):
        asyncio.run(provider.get_routes(origin, destination, RouteMode.PEDESTRIAN, 3))
