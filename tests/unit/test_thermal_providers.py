from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from src.config import Settings, _policy_defaults
from src.domain.enums import DataFreshness
from src.domain.models import Coordinate, TimeInterval
from src.domain.scenario_repository import ScenarioRepository
from src.providers.factory import ThermalFallbackProvider, build_providers
from src.providers.status import ProviderError, ProviderOutcome
from src.providers.thermal.base import GeoArea
from src.providers.thermal.fortyguard import FortyGuardThermalProvider
from src.providers.thermal.mock import MockThermalProvider

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


class FakeResponse:
    def __init__(
        self, status_code: int, payload: dict[str, Any], content: bytes = b"fixture"
    ) -> None:
        self.status_code = status_code
        self._payload = payload
        self.content = content

    def json(self) -> dict[str, Any]:
        return self._payload


class FakeTransport:
    def __init__(self, responses: list[FakeResponse | Exception]) -> None:
        self.responses = responses
        self.calls = 0
        self.headers: list[object] = []

    async def get(self, _: str, **kwargs: object) -> FakeResponse:
        self.calls += 1
        self.headers.append(kwargs.get("headers"))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def settings_with(**overrides: object) -> Settings:
    defaults = _policy_defaults()
    defaults.update(overrides)
    return Settings(**defaults)


def delivery_request() -> tuple[list[Coordinate], TimeInterval]:
    coordinate = Coordinate(latitude=30.038, longitude=31.231)
    return [coordinate], TimeInterval(
        start=datetime(2026, 8, 22, 8, 0, tzinfo=UTC),
        end=datetime(2026, 8, 22, 8, 30, tzinfo=UTC),
    )


def test_fortyguard_maps_valid_response_to_live_snapshot() -> None:
    coordinates, interval = delivery_request()
    transport = FakeTransport(
        [
            FakeResponse(
                200,
                {
                    "id": "live_snapshot",
                    "scenario_id": "live_thermal",
                    "conditions": [
                        {
                            "latitude": 30.038,
                            "longitude": 31.231,
                            "timestamp": "2026-08-22T08:07:00Z",
                            "temperature_c": 38.0,
                        }
                    ],
                },
            )
        ]
    )
    provider = FortyGuardThermalProvider(
        endpoint="https://example.test/thermal",
        api_key=SecretStr("test-key"),
        timeout_seconds=1,
        transport=transport,
    )

    result = asyncio.run(provider.get_conditions(coordinates, interval))

    assert result.value.freshness is DataFreshness.LIVE
    assert result.value.conditions[0].temperature_c == 38.0
    assert result.status.outcome is ProviderOutcome.LIVE
    assert result.status.summary == "Live thermal data"
    assert transport.headers == [{"Authorization": "Bearer test-key"}]
    assert "test-key" not in repr(provider)


def test_live_snapshot_id_is_stable_and_coordinate_rounding_is_accepted() -> None:
    coordinates, interval = delivery_request()
    payload = {
        "conditions": [
            {
                "latitude": 30.03805,
                "longitude": 31.23105,
                "timestamp": "2026-08-22T08:07:00Z",
                "temperature_c": 38.0,
            }
        ]
    }
    first = FortyGuardThermalProvider._map_response(payload, coordinates, interval)
    second = FortyGuardThermalProvider._map_response(payload, coordinates, interval)

    assert first.id == second.id


@pytest.mark.parametrize(
    "response",
    [
        FakeResponse(401, {}),
        FakeResponse(200, {}, content=b"x" * 64),
        FakeResponse(
            200,
            {
                "conditions": [
                    {
                        "latitude": 30.038,
                        "longitude": 31.231,
                        "timestamp": "2026-08-22T08:07:00Z",
                    }
                ]
            },
        ),
    ],
)
def test_invalid_live_responses_fall_back_without_exposing_the_secret(
    response: FakeResponse,
) -> None:
    coordinates, interval = delivery_request()
    primary = FortyGuardThermalProvider(
        endpoint="https://example.test/thermal",
        api_key=SecretStr("must-not-leak"),
        timeout_seconds=1,
        transport=FakeTransport([response]),
        max_response_bytes=32,
    )
    fallback = MockThermalProvider(ScenarioRepository(DATA), "delivery_thermal_initial")

    result = asyncio.run(
        ThermalFallbackProvider(primary, fallback).get_conditions(coordinates, interval)
    )

    assert result.status.outcome is ProviderOutcome.FALLBACK_SIMULATED
    assert "must-not-leak" not in result.status.fallback_reason


def test_fortyguard_heatmap_maps_conditions_inside_the_requested_area() -> None:
    transport = FakeTransport(
        [
            FakeResponse(
                200,
                {
                    "conditions": [
                        {
                            "latitude": 30.04,
                            "longitude": 31.23,
                            "timestamp": "2026-08-22T08:00:00Z",
                            "temperature_c": 38.0,
                        }
                    ]
                },
            )
        ]
    )
    provider = FortyGuardThermalProvider(
        endpoint="https://example.test/thermal",
        api_key=SecretStr("test-key"),
        timeout_seconds=1,
        transport=transport,
    )
    area = GeoArea(
        south_west=Coordinate(latitude=30.03, longitude=31.22),
        north_east=Coordinate(latitude=30.05, longitude=31.24),
    )

    result = asyncio.run(provider.get_heatmap(area, datetime(2026, 8, 22, 8, tzinfo=UTC)))

    assert result.status.outcome is ProviderOutcome.LIVE
    assert result.value.conditions[0].coordinate.latitude == 30.04


def test_failed_live_thermal_request_uses_simulated_snapshot_with_new_provenance() -> None:
    coordinates, interval = delivery_request()
    primary = FortyGuardThermalProvider(
        endpoint="https://example.test/thermal",
        api_key=SecretStr("test-key"),
        timeout_seconds=1,
        transport=FakeTransport([TimeoutError(), TimeoutError()]),
    )
    fallback = MockThermalProvider(ScenarioRepository(DATA), "delivery_thermal_initial")

    result = asyncio.run(
        ThermalFallbackProvider(primary, fallback).get_conditions(coordinates, interval)
    )

    assert result.status.outcome is ProviderOutcome.FALLBACK_SIMULATED
    assert result.status.fallback_reason == "thermal_timeout"
    assert result.value.id.endswith("_simulated_fallback")
    assert result.value.freshness is DataFreshness.SIMULATED
    assert all(
        condition.retrieved_at == result.value.retrieved_at for condition in result.value.conditions
    )


def test_mock_provider_selects_named_hotspot_change_and_rejects_unknown_snapshot() -> None:
    provider = MockThermalProvider(ScenarioRepository(DATA))

    result = asyncio.run(provider.get_snapshot("delivery_thermal_changed"))

    assert result.value.id == "delivery_thermal_changed"
    assert result.status.summary == "Simulated thermal data"
    with pytest.raises(Exception, match="unknown snapshot"):
        asyncio.run(provider.get_snapshot("unknown_snapshot"))


def test_factory_wires_live_settings_to_fortyguard_adapter() -> None:
    coordinates, interval = delivery_request()
    transport = FakeTransport(
        [
            FakeResponse(
                200,
                {
                    "conditions": [
                        {
                            "latitude": 30.038,
                            "longitude": 31.231,
                            "timestamp": "2026-08-22T08:07:00Z",
                            "temperature_c": 38.0,
                        }
                    ]
                },
            )
        ]
    )
    providers = build_providers(
        settings_with(
            demo_mode=False,
            thermal_data_mode="live",
            fortyguard_api_key=SecretStr("test-key"),
            fortyguard_base_url="https://example.test/thermal",
            fortyguard_integration_enabled=True,
        ),
        ScenarioRepository(DATA),
        thermal_transport=transport,
    )

    result = asyncio.run(providers.thermal.get_conditions(coordinates, interval))

    assert isinstance(providers.thermal, ThermalFallbackProvider)
    assert result.status.outcome is ProviderOutcome.LIVE
    assert transport.calls == 1


def test_factory_uses_mock_thermal_provider_in_offline_mode() -> None:
    providers = build_providers(settings_with(), ScenarioRepository(DATA))

    assert isinstance(providers.thermal, MockThermalProvider)


def test_exhausted_fallback_has_safe_failed_status(tmp_path: Path) -> None:
    coordinates, interval = delivery_request()
    primary = FortyGuardThermalProvider(
        endpoint="https://example.test/thermal",
        api_key=SecretStr("test-key"),
        timeout_seconds=1,
        transport=FakeTransport([TimeoutError(), TimeoutError()]),
    )
    fallback = MockThermalProvider(ScenarioRepository(tmp_path))

    with pytest.raises(ProviderError, match="thermal_fallback_unavailable") as captured:
        asyncio.run(
            ThermalFallbackProvider(primary, fallback).get_conditions(coordinates, interval)
        )

    assert captured.value.status is not None
    assert captured.value.status.outcome is ProviderOutcome.FAILED
    assert captured.value.status.fallback_reason
