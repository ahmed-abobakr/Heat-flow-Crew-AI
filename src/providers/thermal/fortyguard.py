"""Strict FortyGuard adapter with an injectable asynchronous transport."""

# ruff: noqa: E501

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import monotonic
from typing import Any, Protocol

import httpx
from pydantic import SecretStr

from src.domain.enums import DataFreshness
from src.domain.models import Coordinate, ThermalCondition, ThermalSnapshot, TimeInterval
from src.providers.status import (
    ProviderError,
    ProviderOutcome,
    ProviderResource,
    ProviderResult,
    ProviderStatus,
)
from src.providers.thermal.base import GeoArea


class HttpResponse(Protocol):
    status_code: int
    content: bytes

    def json(self) -> Any: ...


class AsyncHttpTransport(Protocol):
    async def get(
        self, url: str, *, params: Mapping[str, str], headers: Mapping[str, str], timeout: float
    ) -> HttpResponse: ...


class HttpxTransport:
    """Small production transport; tests inject a fake instead."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient()

    async def get(
        self, url: str, *, params: Mapping[str, str], headers: Mapping[str, str], timeout: float
    ) -> httpx.Response:
        return await self._client.get(url, params=params, headers=headers, timeout=timeout)

    async def aclose(self) -> None:
        await self._client.aclose()


class FortyGuardThermalProvider:
    """Map an approved FortyGuard endpoint response into HeatFlow domain data."""

    def __init__(
        self,
        *,
        endpoint: str,
        api_key: SecretStr,
        timeout_seconds: int,
        transport: AsyncHttpTransport | None = None,
        max_attempts: int = 2,
        max_response_bytes: int = 1_000_000,
    ) -> None:
        if not endpoint.startswith("https://"):
            raise ValueError("FortyGuard endpoint must use HTTPS")
        if not api_key.get_secret_value() or timeout_seconds < 1 or max_attempts < 1:
            raise ValueError("FortyGuard configuration is invalid")
        self._endpoint = endpoint
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds
        self._transport = transport or HttpxTransport()
        self._max_attempts = max_attempts
        self._max_response_bytes = max_response_bytes

    async def get_conditions(
        self, coordinates: list[Coordinate], interval: TimeInterval
    ) -> ProviderResult[ThermalSnapshot]:
        return await self._retrieve(coordinates, interval)

    async def get_heatmap(self, area: GeoArea, at: datetime) -> ProviderResult[ThermalSnapshot]:
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError("heatmap time must include a UTC offset")
        instant = at.astimezone(UTC)
        interval = TimeInterval(
            start=instant - timedelta(minutes=30), end=instant + timedelta(minutes=30)
        )
        return await self._retrieve([area.south_west, area.north_east], interval, area)

    async def _retrieve(
        self,
        coordinates: list[Coordinate],
        interval: TimeInterval,
        area: GeoArea | None = None,
    ) -> ProviderResult[ThermalSnapshot]:
        if not coordinates:
            raise ValueError("at least one coordinate is required")
        started = monotonic()
        last_reason = "thermal_request_failed"
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = await self._transport.get(
                    self._endpoint,
                    params=_request_params(coordinates, interval),
                    headers={"Authorization": f"Bearer {self._api_key.get_secret_value()}"},
                    timeout=self._timeout_seconds,
                )
                if len(response.content) > self._max_response_bytes:
                    raise ProviderError("thermal_response_too_large")
                if response.status_code >= 500:
                    last_reason = "thermal_server_error"
                    if attempt < self._max_attempts:
                        await asyncio.sleep(0)
                        continue
                    break
                if response.status_code >= 400:
                    raise ProviderError("thermal_response_rejected")
                snapshot = self._map_response(response.json(), coordinates, interval, area)
                return ProviderResult(
                    snapshot,
                    ProviderStatus(
                        "fortyguard",
                        ProviderResource.THERMAL,
                        ProviderOutcome.LIVE,
                        "Live thermal data",
                        attempt,
                        int((monotonic() - started) * 1000),
                    ),
                )
            except (httpx.TimeoutException, TimeoutError, httpx.NetworkError):
                last_reason = (
                    "thermal_timeout"
                    if attempt == self._max_attempts
                    else "thermal_connection_error"
                )
            except ProviderError:
                raise
            except (TypeError, ValueError, KeyError):
                raise ProviderError("thermal_invalid_response") from None
            if attempt < self._max_attempts:
                await asyncio.sleep(0)
        raise ProviderError(last_reason)

    @staticmethod
    def _map_response(
        payload: Any,
        requested: list[Coordinate],
        interval: TimeInterval,
        area: GeoArea | None = None,
    ) -> ThermalSnapshot:
        if not isinstance(payload, Mapping):
            raise ProviderError("thermal_invalid_response")
        raw_conditions = payload.get("conditions", payload.get("data"))
        if not isinstance(raw_conditions, list) or not raw_conditions:
            raise ProviderError("thermal_invalid_response")
        retrieved_at = datetime.now(UTC)
        conditions: list[ThermalCondition] = []
        for item in raw_conditions:
            if not isinstance(item, Mapping):
                raise ProviderError("thermal_invalid_response")
            coordinate = Coordinate(
                latitude=float(item["latitude"]), longitude=float(item["longitude"])
            )
            if area is not None and not _within_area(coordinate, area):
                raise ProviderError("thermal_coordinate_mismatch")
            if area is None and not any(_same_position(coordinate, point) for point in requested):
                raise ProviderError("thermal_coordinate_mismatch")
            timestamp = _parse_timestamp(item.get("timestamp") or item.get("observed_at"))
            if not interval.start <= timestamp <= interval.end:
                raise ProviderError("thermal_timestamp_mismatch")
            conditions.append(
                ThermalCondition(
                    coordinate=coordinate,
                    timestamp=timestamp,
                    source="fortyguard",
                    freshness=DataFreshness.LIVE,
                    retrieved_at=retrieved_at,
                    temperature_c=_optional_number(item, "temperature_c", "temperature"),
                    apparent_temperature_c=_optional_number(
                        item, "apparent_temperature_c", "apparent_temperature"
                    ),
                    heat_index_c=_optional_number(item, "heat_index_c", "heat_index"),
                    wet_bulb_temperature_c=_optional_number(
                        item, "wet_bulb_temperature_c", "wet_bulb_temperature"
                    ),
                )
            )
        if len(
            {
                (item.coordinate.latitude, item.coordinate.longitude, item.timestamp)
                for item in conditions
            }
        ) != len(conditions):
            raise ProviderError("thermal_duplicate_points")
        snapshot_id = _snapshot_id(payload, conditions)
        scenario_id = str(payload.get("scenario_id") or "live_thermal")
        return ThermalSnapshot(
            id=snapshot_id,
            scenario_id=scenario_id,
            source="fortyguard",
            freshness=DataFreshness.LIVE,
            observation_time=min(item.timestamp for item in conditions),
            retrieved_at=retrieved_at,
            affected_candidate_ids=tuple(
                str(value) for value in payload.get("affected_candidate_ids", ())
            ),
            conditions=tuple(conditions),
        )


def _request_params(coordinates: list[Coordinate], interval: TimeInterval) -> dict[str, str]:
    return {
        "coordinates": ";".join(f"{item.latitude},{item.longitude}" for item in coordinates),
        "start": interval.start.isoformat(),
        "end": interval.end.isoformat(),
    }


def _parse_timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ProviderError("thermal_invalid_response")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _optional_number(item: Mapping[str, Any], *keys: str) -> float | None:
    for key in keys:
        if item.get(key) is not None:
            return float(item[key])
    return None


def _same_position(first: Coordinate, second: Coordinate) -> bool:
    tolerance = 0.0001  # roughly 11 m at the equator; sufficient for provider coordinate rounding
    return (
        abs(first.latitude - second.latitude) <= tolerance
        and abs(first.longitude - second.longitude) <= tolerance
    )


def _within_area(coordinate: Coordinate, area: GeoArea) -> bool:
    return (
        area.south_west.latitude <= coordinate.latitude <= area.north_east.latitude
        and area.south_west.longitude <= coordinate.longitude <= area.north_east.longitude
    )


def _snapshot_id(payload: Mapping[str, Any], conditions: list[ThermalCondition]) -> str:
    """Return a deterministic, valid domain ID even when a vendor ID is absent."""
    canonical = {
        "scenario_id": payload.get("scenario_id", "live_thermal"),
        "conditions": [
            {
                "latitude": item.coordinate.latitude,
                "longitude": item.coordinate.longitude,
                "timestamp": item.timestamp.isoformat(),
                "temperature_c": item.temperature_c,
                "apparent_temperature_c": item.apparent_temperature_c,
                "heat_index_c": item.heat_index_c,
                "wet_bulb_temperature_c": item.wet_bulb_temperature_c,
            }
            for item in conditions
        ],
    }
    digest = sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return f"fortyguard_{digest[:20]}"
