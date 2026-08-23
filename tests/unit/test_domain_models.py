from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from src.domain.enums import ActionType, DataFreshness, DecisionMode, RouteMode
from src.domain.models import (
    AgentDecision,
    Coordinate,
    RoutePlan,
    RouteSegment,
    ThermalCondition,
    TimeInterval,
)


def timestamp(hour: int) -> datetime:
    return datetime(2026, 8, 22, hour, tzinfo=UTC)


def segment() -> RouteSegment:
    return RouteSegment(
        id="segment_01",
        start=Coordinate(latitude=30.0, longitude=31.0),
        end=Coordinate(latitude=30.01, longitude=31.01),
        distance_km=1.0,
        duration_minutes=10.0,
        estimated_start=timestamp(8),
        estimated_end=timestamp(9),
    )


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [(91, 31), (30, 181), (float("nan"), 31)],
)
def test_coordinate_rejects_invalid_or_non_finite_values(latitude: float, longitude: float) -> None:
    with pytest.raises(ValidationError):
        Coordinate(latitude=latitude, longitude=longitude)


def test_time_interval_rejects_naive_or_reversed_timestamps() -> None:
    with pytest.raises(ValidationError, match="UTC offset"):
        TimeInterval(start=datetime(2026, 8, 22, 8), end=timestamp(9))
    with pytest.raises(ValidationError, match="end must be after start"):
        TimeInterval(start=timestamp(9), end=timestamp(8))


def test_thermal_condition_requires_a_supported_measure() -> None:
    with pytest.raises(ValidationError, match="thermal measure"):
        ThermalCondition(
            coordinate=Coordinate(latitude=30.0, longitude=31.0),
            timestamp=timestamp(8),
            source="MockThermalProvider",
            freshness=DataFreshness.SIMULATED,
            retrieved_at=timestamp(8),
        )


def test_route_plan_rejects_mismatched_declared_totals() -> None:
    with pytest.raises(ValidationError, match="declared total distance"):
        RoutePlan(
            id="route_01",
            mode=RouteMode.PEDESTRIAN,
            source="DemoRoutingProvider",
            freshness=DataFreshness.SIMULATED,
            segments=(segment(),),
            expected_total_distance_km=2.0,
        )


def test_agent_selection_action_requires_a_selected_option() -> None:
    with pytest.raises(ValidationError, match="selected_option_id"):
        AgentDecision(
            decision_id="decision_01",
            mode=DecisionMode.DELIVERY,
            action=ActionType.REPLAN_DELIVERIES,
            reason="A valid alternative reduces modeled thermal exposure.",
            alternatives_considered=("plan_01", "plan_02"),
            requires_replan=True,
            input_snapshot_id="snapshot_01",
        )


def test_no_action_decision_may_omit_a_selected_option() -> None:
    decision = AgentDecision(
        decision_id="decision_01",
        mode=DecisionMode.DELIVERY,
        action=ActionType.NO_ACTION,
        reason="No valid alternative provides material improvement.",
        requires_replan=False,
        input_snapshot_id="snapshot_01",
    )
    assert decision.selected_option_id is None


def test_domain_models_are_immutable() -> None:
    coordinate = Coordinate(latitude=30.0, longitude=31.0)
    with pytest.raises(ValidationError, match="frozen"):
        coordinate.latitude = 31.0  # type: ignore[misc]
