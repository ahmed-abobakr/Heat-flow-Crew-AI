"""Typed tool adapter for route/geometry summaries.

Thin, deterministic adapter over routing/provider-provenance data for the
Operations Optimization Agent role (ADR-008). It repackages route identifiers,
mode, and provenance into typed output. It never invents route geometry,
retrieves routes from a provider, or mutates state.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from src.engines.pedestrian_optimizer import (
    PedestrianOptimizationResult,
    PedestrianRouteComparison,
)
from src.services.delivery_service import (
    DeliveryCandidateComparison,
    DeliveryDecisionContext,
)


class RouteSummary(BaseModel):
    """High-level route identity and scoring provenance."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    route_id: str
    eligible: bool = True
    snapshot_id: str | None = None
    configuration_version: str | None = None
    exposure_source: str | None = None
    exposure_freshness: str | None = None


class RoutesSummary(BaseModel):
    """Typed route context handed to the decision layer."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: str
    baseline_route_id: str | None = None
    reference_route_id: str | None = None
    recommended_route_id: str | None = None
    routes: tuple[RouteSummary, ...]


def _delivery_route(item: DeliveryCandidateComparison) -> RouteSummary:
    return RouteSummary(
        route_id=item.plan_id,
        eligible=item.eligible,
        snapshot_id=item.input_snapshot_id,
        configuration_version=item.configuration_version,
        exposure_source=item.exposure_source,
        exposure_freshness=item.exposure_freshness.value if item.exposure_freshness else None,
    )


def _from_delivery(context: DeliveryDecisionContext) -> RoutesSummary:
    return RoutesSummary(
        mode="DELIVERY",
        baseline_route_id=context.baseline_plan_id,
        reference_route_id=context.reference_plan_id,
        recommended_route_id=context.recommended_plan_id,
        routes=tuple(_delivery_route(item) for item in context.comparisons),
    )


def _pedestrian_route(item: PedestrianRouteComparison) -> RouteSummary:
    return RouteSummary(
        route_id=item.route_id,
        eligible=item.eligible,
        snapshot_id=item.input_snapshot_id,
        configuration_version=item.configuration_version,
        exposure_source=item.exposure_source,
        exposure_freshness=item.exposure_freshness.value if item.exposure_freshness else None,
    )


def _from_pedestrian(result: PedestrianOptimizationResult) -> RoutesSummary:
    return RoutesSummary(
        mode="PEDESTRIAN",
        reference_route_id=result.reference_route_id,
        recommended_route_id=result.recommended_route_id,
        routes=tuple(_pedestrian_route(item) for item in result.comparisons),
    )


class RouteSummaryTool:
    """Repackage route identity and provenance into typed output."""

    def run_delivery(self, context: DeliveryDecisionContext) -> RoutesSummary:
        return _from_delivery(context)

    def run_pedestrian(self, result: PedestrianOptimizationResult) -> RoutesSummary:
        return _from_pedestrian(result)
