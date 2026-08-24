"""Fixture-backed deterministic thermal provider."""

# ruff: noqa: E501

from __future__ import annotations

from datetime import UTC, datetime
from time import monotonic

from src.domain.enums import DataFreshness
from src.domain.models import Coordinate, ThermalSnapshot, TimeInterval
from src.domain.scenario_repository import ScenarioRepository
from src.providers.status import (
    ProviderError,
    ProviderOutcome,
    ProviderResource,
    ProviderResult,
    ProviderStatus,
)
from src.providers.thermal.base import GeoArea


class MockThermalProvider:
    def __init__(self, repository: ScenarioRepository, snapshot_id: str | None = None) -> None:
        self._repository = repository
        self._snapshot_id = snapshot_id

    async def get_conditions(
        self, coordinates: list[Coordinate], interval: TimeInterval
    ) -> ProviderResult[ThermalSnapshot]:
        if not coordinates:
            raise ValueError("at least one coordinate is required")
        try:
            snapshot = self._select_snapshot(coordinates, interval)
        except Exception as exc:
            raise ProviderError("simulated_snapshot_unavailable") from exc
        return self._result(snapshot)

    async def get_heatmap(self, area: GeoArea, at: datetime) -> ProviderResult[ThermalSnapshot]:
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError("heatmap time must include a UTC offset")
        instant = at.astimezone(UTC)
        snapshots = self._repository.load_thermal_snapshots()
        candidates = [
            snapshot
            for snapshot in snapshots
            if any(_within_area(condition.coordinate, area) for condition in snapshot.conditions)
            and any(
                abs((condition.timestamp - instant).total_seconds()) <= 30 * 60
                for condition in snapshot.conditions
            )
        ]
        if not candidates:
            raise ProviderError("simulated_heatmap_unavailable")
        return self._result(candidates[0])

    async def get_snapshot(self, snapshot_id: str) -> ProviderResult[ThermalSnapshot]:
        """Explicit deterministic selector used by the hotspot-change demonstration."""
        return self._result(self._repository.load_thermal_snapshot(snapshot_id))

    def _select_snapshot(
        self, coordinates: list[Coordinate], interval: TimeInterval
    ) -> ThermalSnapshot:
        if self._snapshot_id:
            snapshot = self._repository.load_thermal_snapshot(self._snapshot_id)
        else:
            snapshots = self._repository.load_thermal_snapshots()
            matching = [
                item
                for item in snapshots
                if any(
                    _same_position(point, condition.coordinate)
                    for point in coordinates
                    for condition in item.conditions
                )
                and any(
                    interval.start <= condition.timestamp <= interval.end
                    for condition in item.conditions
                )
            ]
            if not matching:
                raise ValueError("no compatible simulated thermal snapshot is available")
            snapshot = matching[0]
        return snapshot

    @staticmethod
    def _result(snapshot: ThermalSnapshot) -> ProviderResult[ThermalSnapshot]:
        started = monotonic()
        outcome = (
            ProviderOutcome.FALLBACK_CACHED
            if snapshot.freshness == DataFreshness.CACHED
            else ProviderOutcome.FALLBACK_SIMULATED
        )
        summary = (
            "Cached thermal data"
            if outcome == ProviderOutcome.FALLBACK_CACHED
            else "Simulated thermal data"
        )
        return ProviderResult(
            value=snapshot,
            status=ProviderStatus(
                "mock_thermal",
                ProviderResource.THERMAL,
                outcome,
                summary,
                1,
                int((monotonic() - started) * 1000),
                "demo_mode",
            ),
        )


def _same_position(first: Coordinate, second: Coordinate) -> bool:
    tolerance = 0.0001
    return (
        abs(first.latitude - second.latitude) <= tolerance
        and abs(first.longitude - second.longitude) <= tolerance
    )


def _within_area(coordinate: Coordinate, area: GeoArea) -> bool:
    return (
        area.south_west.latitude <= coordinate.latitude <= area.north_east.latitude
        and area.south_west.longitude <= coordinate.longitude <= area.north_east.longitude
    )
