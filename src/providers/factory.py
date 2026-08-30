"""Provider composition and deterministic live-to-demo fallback wrappers."""

# ruff: noqa: E501

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic

from src.config import Settings
from src.domain.enums import DataFreshness, RouteMode
from src.domain.models import Coordinate, RoutePlan, ThermalSnapshot, TimeInterval
from src.domain.scenario_repository import ScenarioRepository
from src.providers.routing.demo import DemoRoutingProvider
from src.providers.routing.external import AsyncRoutingTransport, ExternalRoutingProvider
from src.providers.status import (
    ProviderError,
    ProviderOutcome,
    ProviderResource,
    ProviderResult,
    ProviderStatus,
)
from src.providers.thermal.base import GeoArea, ThermalProvider
from src.providers.thermal.fortyguard import AsyncHttpTransport, FortyGuardThermalProvider
from src.providers.thermal.mock import MockThermalProvider


class ThermalFallbackProvider:
    def __init__(self, primary: ThermalProvider, fallback: MockThermalProvider) -> None:
        self._primary, self._fallback = primary, fallback

    async def get_conditions(
        self, coordinates: list[Coordinate], interval: TimeInterval
    ) -> ProviderResult[ThermalSnapshot]:
        started = monotonic()
        try:
            return await self._primary.get_conditions(coordinates, interval)
        except Exception as exc:
            return await self._recover_conditions(coordinates, interval, exc, started)

    async def get_heatmap(self, area: GeoArea, at: datetime) -> ProviderResult[ThermalSnapshot]:
        started = monotonic()
        try:
            return await self._primary.get_heatmap(area, at)
        except Exception as exc:
            try:
                fallback = await self._fallback.get_heatmap(area, at)
            except Exception as fallback_exc:
                raise _failed_provider_error(
                    "thermal", _reason(exc), _reason(fallback_exc)
                ) from None
            return self._fallback_result(fallback, _reason(exc), started)

    async def _recover_conditions(
        self,
        coordinates: list[Coordinate],
        interval: TimeInterval,
        exc: Exception,
        started: float,
    ) -> ProviderResult[ThermalSnapshot]:
        try:
            fallback = await self._fallback.get_conditions(coordinates, interval)
        except Exception as fallback_exc:
            raise _failed_provider_error("thermal", _reason(exc), _reason(fallback_exc)) from None
        return self._fallback_result(fallback, _reason(exc), started)

    @staticmethod
    def _fallback_result(
        result: ProviderResult[ThermalSnapshot], reason: str, started: float
    ) -> ProviderResult[ThermalSnapshot]:
        freshness = (
            DataFreshness.CACHED
            if result.value.freshness == DataFreshness.CACHED
            else DataFreshness.SIMULATED
        )
        retrieved_at = datetime.now(UTC)
        snapshot = _with_provenance(
            result.value, freshness, retrieved_at, f"{result.value.id}_{freshness.value}_fallback"
        )
        outcome = (
            ProviderOutcome.FALLBACK_CACHED
            if freshness == DataFreshness.CACHED
            else ProviderOutcome.FALLBACK_SIMULATED
        )
        return ProviderResult(
            snapshot,
            ProviderStatus(
                "fortyguard",
                ProviderResource.THERMAL,
                outcome,
                "Cached thermal data"
                if freshness == DataFreshness.CACHED
                else "Simulated thermal data",
                result.status.attempts + 1,
                int((monotonic() - started) * 1000),
                reason,
            ),
        )


class RoutingFallbackProvider:
    def __init__(self, primary: object, fallback: DemoRoutingProvider) -> None:
        self._primary, self._fallback = primary, fallback

    async def get_routes(
        self,
        origin: Coordinate,
        destination: Coordinate,
        mode: RouteMode,
        alternatives: int,
        waypoints: list[Coordinate] | None = None,
    ) -> ProviderResult[list[RoutePlan]]:
        try:
            return await self._primary.get_routes(
                origin, destination, mode, alternatives, waypoints
            )  # type: ignore[attr-defined,no-any-return]
        except Exception as exc:
            try:
                fallback = await self._fallback.get_routes(
                    origin, destination, mode, alternatives, waypoints
                )
            except Exception as fallback_exc:
                raise _failed_provider_error(
                    "routing", _reason(exc), _reason(fallback_exc)
                ) from None
            return ProviderResult(
                fallback.value,
                ProviderStatus(
                    fallback.status.provider,
                    ProviderResource.ROUTING,
                    ProviderOutcome.DEMO,
                    "Demo route geometry",
                    fallback.status.attempts + 1,
                    fallback.status.elapsed_ms,
                    _reason(exc),
                ),
            )


@dataclass(frozen=True, slots=True)
class Providers:
    thermal: ThermalProvider
    routing: RoutingFallbackProvider | DemoRoutingProvider


def build_providers(
    settings: Settings,
    repository: ScenarioRepository,
    *,
    thermal_transport: AsyncHttpTransport | None = None,
    routing_transport: AsyncRoutingTransport | None = None,
) -> Providers:
    """Construct offline-safe provider façades without reading environment variables directly."""
    thermal_fallback = MockThermalProvider(repository)
    if settings.resolved_thermal_data_mode == "demo":
        thermal: ThermalProvider = thermal_fallback
    else:
        if settings.fortyguard_api_key is None or settings.fortyguard_base_url is None:
            raise ValueError(
                "resolved live thermal mode requires validated FortyGuard configuration"
            )
        thermal = ThermalFallbackProvider(
            FortyGuardThermalProvider(
                endpoint=settings.fortyguard_base_url,
                api_key=settings.fortyguard_api_key,
                timeout_seconds=settings.providers.thermal_timeout_seconds,
                transport=thermal_transport,
            ),
            thermal_fallback,
        )
    demo_routing = DemoRoutingProvider(repository, settings.route_alternative_count)
    routing: RoutingFallbackProvider | DemoRoutingProvider = (
        demo_routing
        if settings.routing_provider == "demo"
        else RoutingFallbackProvider(
            ExternalRoutingProvider(
                routing_transport,
                settings.route_alternative_count,
                settings.providers.routing_timeout_seconds,
            ),
            demo_routing,
        )
    )
    return Providers(thermal=thermal, routing=routing)


def _with_provenance(
    snapshot: ThermalSnapshot, freshness: DataFreshness, retrieved_at: datetime, snapshot_id: str
) -> ThermalSnapshot:
    conditions = tuple(
        condition.model_copy(update={"freshness": freshness, "retrieved_at": retrieved_at})
        for condition in snapshot.conditions
    )
    return snapshot.model_copy(
        update={
            "id": snapshot_id,
            "freshness": freshness,
            "retrieved_at": retrieved_at,
            "conditions": conditions,
        }
    )


def _reason(exc: Exception) -> str:
    if isinstance(exc, ProviderError):
        return exc.reason
    if isinstance(exc, TimeoutError):
        return "provider_timeout"
    return "provider_unexpected_error"


def _failed_provider_error(
    resource: str, primary_reason: str, fallback_reason: str
) -> ProviderError:
    status = ProviderStatus(
        provider=f"{resource}_provider",
        resource=ProviderResource(resource),
        outcome=ProviderOutcome.FAILED,
        summary=f"{resource.title()} data unavailable",
        attempts=1,
        elapsed_ms=0,
        fallback_reason=f"{primary_reason}:{fallback_reason}",
    )
    return ProviderError(f"{resource}_fallback_unavailable", status=status)
