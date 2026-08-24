from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.config import Settings, _policy_defaults
from src.domain.enums import DataFreshness, RouteMode
from src.domain.models import Coordinate, RoutePlan, RouteSegment, ThermalCondition, ThermalSnapshot
from src.domain.scenario_repository import ScenarioRepository
from src.engines.models import MatchReason, ScoreStatus
from src.engines.route_exposure import RouteExposureEngine, _haversine_km


def _timestamp(hour: int = 8, minute: int = 0) -> datetime:
    return datetime(2026, 8, 22, hour, minute, tzinfo=UTC)


def _route(duration_minutes: float = 20.0) -> RoutePlan:
    segment = RouteSegment(
        id="segment_01",
        start=Coordinate(latitude=30.0, longitude=31.0),
        end=Coordinate(latitude=30.0, longitude=31.02),
        distance_km=2.0,
        duration_minutes=duration_minutes,
        estimated_start=_timestamp(8),
        estimated_end=_timestamp(8) + timedelta(minutes=duration_minutes),
    )
    return RoutePlan(
        id="route_01",
        mode=RouteMode.PEDESTRIAN,
        source="DemoRoutingProvider",
        freshness=DataFreshness.SIMULATED,
        segments=(segment,),
    )


def _snapshot(*conditions: ThermalCondition) -> ThermalSnapshot:
    return ThermalSnapshot(
        id="snapshot_01",
        scenario_id="scenario_01",
        source="MockThermalProvider",
        freshness=DataFreshness.SIMULATED,
        observation_time=_timestamp(),
        retrieved_at=_timestamp(),
        affected_candidate_ids=("route_01",),
        conditions=conditions,
    )


def _condition(
    latitude: float, timestamp: datetime, temperature_c: float | None = None
) -> ThermalCondition:
    if temperature_c is None:
        temperature_c = _settings().thermal_risk.reference_ranges["temperature_c"].upper
    return ThermalCondition(
        coordinate=Coordinate(latitude=latitude, longitude=31.01),
        timestamp=timestamp,
        source="MockThermalProvider",
        freshness=DataFreshness.SIMULATED,
        retrieved_at=_timestamp(),
        temperature_c=temperature_c,
    )


def _settings() -> Settings:
    return Settings(**_policy_defaults())


def _engine(settings: Settings | None = None) -> RouteExposureEngine:
    settings = settings or _settings()
    return RouteExposureEngine(settings.thermal_risk, settings.configuration_version)


def test_route_exposure_scores_midpoint_match_and_counts_high_heat() -> None:
    settings = _settings()
    route = _route()
    result = _engine(settings).score_route(route, _snapshot(_condition(30.0, _timestamp(8, 10))))

    segment = result.segments[0]
    assert result.status == ScoreStatus.SCORED
    assert segment.risk is not None
    assert segment.risk.normalized_risk == pytest.approx(1.0)
    assert segment.exposure_risk_minutes == pytest.approx(route.total_duration_minutes)
    assert result.scored_exposure_risk_minutes == pytest.approx(route.total_duration_minutes)
    assert result.total_exposure_risk_minutes == pytest.approx(route.total_duration_minutes)
    assert result.scored_high_heat_minutes == pytest.approx(route.total_duration_minutes)
    assert result.high_heat_minutes == pytest.approx(route.total_duration_minutes)
    assert result.configuration_version == settings.configuration_version


def test_high_heat_threshold_is_inclusive() -> None:
    settings = _settings()
    reference = settings.thermal_risk.reference_ranges["temperature_c"]
    span = reference.upper - reference.lower
    threshold_value = reference.lower + span * settings.thermal_risk.high_heat_risk_threshold
    at_threshold = _engine(settings).score_route(
        _route(), _snapshot(_condition(30.0, _timestamp(8, 10), temperature_c=threshold_value))
    )
    below_threshold = _engine(settings).score_route(
        _route(),
        _snapshot(
            _condition(
                30.0,
                _timestamp(8, 10),
                temperature_c=reference.lower
                + span * (settings.thermal_risk.high_heat_risk_threshold - 1e-9),
            )
        ),
    )

    assert at_threshold.segments[0].high_heat_minutes == _route().total_duration_minutes
    assert below_threshold.segments[0].high_heat_minutes == 0


def test_route_exposure_uses_deterministic_nearest_spatial_time_match() -> None:
    settings = _settings()
    reference = settings.thermal_risk.reference_ranges["temperature_c"]
    earlier = _condition(30.0, _timestamp(8, 5), temperature_c=reference.lower)
    later = _condition(30.0, _timestamp(8, 15), temperature_c=reference.upper)

    result = _engine(settings).score_route(_route(), _snapshot(later, earlier))

    assert result.segments[0].match.condition_timestamp == _timestamp(8, 5)
    assert result.segments[0].risk is not None
    assert result.segments[0].risk.normalized_risk == pytest.approx(0.0)


def test_route_exposure_is_incomplete_when_no_sample_matches() -> None:
    result = _engine().score_route(_route(), _snapshot(_condition(30.03, _timestamp(8, 10))))

    segment = result.segments[0]
    assert result.status == ScoreStatus.INCOMPLETE
    assert result.unscored_segment_ids == ("segment_01",)
    assert segment.status == ScoreStatus.NO_SPATIAL_TIME_MATCH
    assert segment.match.reason == MatchReason.NO_SPATIAL_TIME_MATCH
    assert segment.exposure_risk_minutes is None
    assert result.scored_exposure_risk_minutes == 0
    assert result.total_exposure_risk_minutes is None
    assert result.scored_high_heat_minutes == 0
    assert result.high_heat_minutes is None


def test_matching_includes_tolerance_boundaries_and_excludes_outside_samples() -> None:
    settings = _settings()
    route = _route()
    midpoint = route.segments[0].start
    boundary_time = _timestamp(8, 10) + timedelta(
        minutes=settings.thermal_risk.temporal_match_tolerance_minutes
    )
    boundary = _condition(midpoint.latitude, boundary_time)
    outside = _condition(
        midpoint.latitude,
        boundary_time + timedelta(microseconds=1),
    )

    boundary_result = _engine(settings).score_route(route, _snapshot(boundary))
    outside_result = _engine(settings).score_route(route, _snapshot(outside))

    assert boundary_result.status == ScoreStatus.SCORED
    assert outside_result.status == ScoreStatus.INCOMPLETE


def test_spatial_matching_includes_the_configured_boundary() -> None:
    route = _route()
    condition = _condition(30.01, _timestamp(8, 10))
    midpoint = Coordinate(latitude=30.0, longitude=31.01)
    defaults = _policy_defaults()
    defaults["thermal_risk"]["spatial_match_tolerance_km"] = _haversine_km(
        midpoint, condition.coordinate
    )
    settings = Settings(**defaults)

    result = _engine(settings).score_route(route, _snapshot(condition))

    assert result.status == ScoreStatus.SCORED


def test_matching_prefers_nearer_sample_and_preserves_original_index_for_exact_ties() -> None:
    settings = _settings()
    lower = settings.thermal_risk.reference_ranges["temperature_c"].lower
    upper = settings.thermal_risk.reference_ranges["temperature_c"].upper
    route = _route()
    midpoint_time = _timestamp(8, 10)
    farther = _condition(30.01, midpoint_time, temperature_c=upper)
    nearer = _condition(30.0, midpoint_time, temperature_c=lower)

    nearer_result = _engine(settings).score_route(route, _snapshot(farther, nearer))
    exact_tie_result = _engine(settings).score_route(
        route,
        _snapshot(
            _condition(30.0, midpoint_time, temperature_c=lower),
            _condition(30.0, midpoint_time, temperature_c=upper),
        ),
    )

    assert nearer_result.segments[0].risk is not None
    assert nearer_result.segments[0].risk.normalized_risk == 0
    assert exact_tie_result.segments[0].risk is not None
    assert exact_tie_result.segments[0].risk.normalized_risk == 0


def test_matching_prefers_smaller_temporal_distance_when_spatial_distance_is_equal() -> None:
    settings = _settings()
    reference = settings.thermal_risk.reference_ranges["temperature_c"]
    nearer_in_time = _condition(30.0, _timestamp(8, 9), temperature_c=reference.lower)
    farther_in_time = _condition(30.0, _timestamp(8, 15), temperature_c=reference.upper)

    result = _engine(settings).score_route(_route(), _snapshot(farther_in_time, nearer_in_time))

    assert result.segments[0].match.condition_timestamp == nearer_in_time.timestamp
    assert result.segments[0].match.reason == MatchReason.NEAREST_ELIGIBLE_SAMPLE
    assert result.segments[0].risk is not None
    assert result.segments[0].risk.normalized_risk == 0


def test_longer_identical_segment_increases_exposure_proportionally() -> None:
    settings = _settings()
    reference = settings.thermal_risk.reference_ranges["temperature_c"]
    temperature = (reference.lower + reference.upper) / 2
    short_route = _route(duration_minutes=10.0)
    long_route = _route(duration_minutes=20.0)
    short = _engine(settings).score_route(
        short_route, _snapshot(_condition(30.0, _timestamp(8, 5), temperature))
    )
    long = _engine(settings).score_route(
        long_route, _snapshot(_condition(30.0, _timestamp(8, 10), temperature))
    )

    assert long.scored_exposure_risk_minutes == pytest.approx(
        short.scored_exposure_risk_minutes * 2
    )


def test_committed_delivery_and_pedestrian_routes_score_deterministically() -> None:
    repository = ScenarioRepository(Path(__file__).resolve().parents[2] / "data")
    snapshots = {snapshot.id: snapshot for snapshot in repository.load_thermal_snapshots()}
    delivery = repository.load_delivery_scenario()
    pedestrian = repository.load_pedestrian_journey()
    engine = _engine()

    routes_and_snapshots = [
        (plan.route, snapshots[snapshot_id])
        for plan in delivery.candidate_plans
        for snapshot_id in ("delivery_thermal_initial", "delivery_thermal_changed")
    ] + [
        (route, snapshots[snapshot_id])
        for route in pedestrian.candidate_routes
        for snapshot_id in ("pedestrian_thermal_initial", "pedestrian_thermal_changed")
    ]

    for route, snapshot in routes_and_snapshots:
        first = engine.score_route(route, snapshot)
        second = engine.score_route(route, snapshot)
        assert first.status == ScoreStatus.SCORED
        assert first.model_dump() == second.model_dump()
        assert first.snapshot_id == snapshot.id
        assert first.source == snapshot.source
        assert first.freshness == snapshot.freshness
