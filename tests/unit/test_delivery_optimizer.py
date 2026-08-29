from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from src.config import Settings, _policy_defaults
from src.domain.enums import DataFreshness, RouteMode
from src.domain.models import Coordinate, DeliveryPlan, RoutePlan, RouteSegment
from src.domain.scenario_repository import ScenarioRepository
from src.engines.delivery_candidate_generation import RoutedDeliveryCandidateGenerator
from src.engines.delivery_constraints import (
    DeliveryConstraintCode,
    DeliveryConstraintReason,
    DeliveryConstraintSeverity,
    DeliveryConstraintValidator,
)
from src.engines.delivery_optimizer import (
    DeliveryExclusionSource,
    DeliveryOptimizationReasonCode,
    DeliveryOptimizer,
)
from src.engines.route_exposure import RouteExposureEngine
from src.services.delivery_baseline_service import DeliveryBaselineService
from src.services.delivery_optimization_service import DeliveryOptimizationService
from src.services.delivery_service import DeliveryService


def _settings() -> Settings:
    return Settings(**_policy_defaults())


def _validation(snapshot_id: str):
    settings = _settings()
    repository = ScenarioRepository(Path("data"))
    scenario = repository.load_delivery_scenario()
    snapshot = repository.load_thermal_snapshot(snapshot_id)
    exposure_engine = RouteExposureEngine(settings.thermal_risk, settings.configuration_version)
    exposures = {
        plan.id: exposure_engine.score_route(plan.route, snapshot)
        for plan in scenario.candidate_plans
    }
    validation = DeliveryConstraintValidator(
        settings.delivery, settings.configuration_version
    ).evaluate(scenario, exposures)
    return settings, validation


def _optimizer(settings: Settings) -> DeliveryOptimizer:
    return DeliveryOptimizer(settings.delivery, settings.configuration_version)


def test_initial_fixture_ranks_and_recommends_the_cooler_plan_deterministically() -> None:
    settings, validation = _validation("delivery_thermal_initial")
    first = _optimizer(settings).optimize(validation)
    second = _optimizer(settings).optimize(validation)
    comparisons = {comparison.plan_id: comparison for comparison in first.comparisons}

    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.recommended_plan_id == "delivery_plan_cooler"
    assert first.material_improvement_met and not first.keep_current
    assert comparisons["delivery_plan_cooler"].rank == 1
    assert comparisons["delivery_plan_cooler"].weighted_cost is not None
    assert comparisons["delivery_plan_cooler"].material_improvement_percent >= 8
    assert comparisons["delivery_plan_cooler"].baseline_deltas["thermal_exposure"] < 0
    eligibility_delta = comparisons["delivery_plan_cooler"].baseline_constraint_eligibility_delta
    assert eligibility_delta.baseline_hf06_eligible
    assert eligibility_delta.candidate_hf06_eligible
    assert not eligibility_delta.hf06_eligibility_changed
    assert not eligibility_delta.added_constraint_reasons
    assert not eligibility_delta.resolved_constraint_reasons
    assert first.candidate_plan_ids == (
        "delivery_plan_baseline",
        "delivery_plan_cooler",
        "delivery_plan_replanned",
    )
    assert comparisons["delivery_plan_cooler"].exposure_source is not None
    assert comparisons["delivery_plan_cooler"].exposure_freshness is not None
    assert comparisons["delivery_plan_cooler"].exposure_observation_time is not None
    assert comparisons["delivery_plan_cooler"].exposure_retrieved_at is not None


def test_active_plan_reference_supports_changed_and_minor_snapshot_outcomes() -> None:
    settings, changed_validation = _validation("delivery_thermal_changed")
    changed = _optimizer(settings).optimize(
        changed_validation, active_plan_id="delivery_plan_cooler"
    )
    settings, minor_validation = _validation("delivery_thermal_minor_change")
    minor = _optimizer(settings).optimize(
        minor_validation, active_plan_id="delivery_plan_replanned"
    )

    assert changed.reference_plan_id == "delivery_plan_cooler"
    assert changed.recommended_plan_id == "delivery_plan_replanned"
    assert changed.material_improvement_met
    changed_replanned = next(
        comparison
        for comparison in changed.comparisons
        if comparison.plan_id == "delivery_plan_replanned"
    )
    assert changed_replanned.baseline_deltas["thermal_exposure"] is not None
    assert changed_replanned.reference_deltas["thermal_exposure"] < 0
    assert minor.reference_plan_id == "delivery_plan_replanned"
    assert minor.recommended_plan_id == "delivery_plan_replanned"
    assert minor.keep_current
    assert DeliveryOptimizationReasonCode.ZERO_BASELINE_COST in minor.reason_codes


def test_ineligible_candidate_is_visible_but_unranked() -> None:
    settings, validation = _validation("delivery_thermal_initial")
    cooler = next(plan for plan in validation.plans if plan.plan_id == "delivery_plan_cooler")
    invalid_cooler = cooler.model_copy(
        update={
            "eligible": False,
            "valid": False,
            "total_exposure_risk_minutes": None,
            "high_heat_minutes": None,
            "reasons": (
                *cooler.reasons,
                DeliveryConstraintReason(
                    code=DeliveryConstraintCode.INCOMPLETE_EXPOSURE,
                    severity=DeliveryConstraintSeverity.ERROR,
                    detail="incomplete exposure",
                ),
            ),
        }
    )
    changed_validation = validation.model_copy(
        update={
            "plans": tuple(
                invalid_cooler if plan.plan_id == invalid_cooler.plan_id else plan
                for plan in validation.plans
            )
        }
    )

    result = _optimizer(settings).optimize(changed_validation)
    comparison = next(item for item in result.comparisons if item.plan_id == invalid_cooler.plan_id)

    assert not comparison.eligible
    assert comparison.weighted_cost is None
    assert comparison.rank is None
    assert comparison.raw_metrics.scored_thermal_exposure is not None
    assert DeliveryOptimizationReasonCode.CONSTRAINTS_INELIGIBLE in (
        comparison.optimizer_reason_codes
    )
    assert DeliveryOptimizationReasonCode.INCOMPLETE_METRICS in comparison.optimizer_reason_codes
    constraint_delta = comparison.baseline_constraint_eligibility_delta
    assert constraint_delta.hf06_eligibility_changed
    assert constraint_delta.added_constraint_reasons[-1].code == (
        DeliveryConstraintCode.INCOMPLETE_EXPOSURE
    )
    assert any(
        reason.source == DeliveryExclusionSource.OPTIMIZER
        and reason.code == DeliveryOptimizationReasonCode.CONSTRAINTS_INELIGIBLE
        for reason in comparison.exclusion_reasons
    )


def test_equal_values_normalize_to_zero_and_rank_by_plan_id() -> None:
    settings, validation = _validation("delivery_thermal_initial")
    equal_plans = tuple(
        plan.model_copy(
            update={
                "total_distance_km": 1.0,
                "travel_duration_minutes": 1.0,
                "total_exposure_risk_minutes": 1.0,
                "high_heat_minutes": 1.0,
                "priority_penalty": 0.0,
            }
        )
        for plan in reversed(validation.plans)
    )
    equal_validation = validation.model_copy(update={"plans": equal_plans})

    result = _optimizer(settings).optimize(equal_validation)
    ranks = {comparison.plan_id: comparison.rank for comparison in result.comparisons}

    assert all(
        comparison.normalized_terms == {
            "travel_time": 0.0,
            "thermal_exposure": 0.0,
            "delivery_delay": 0.0,
            "distance": 0.0,
            "priority_penalty": 0.0,
        }
        for comparison in result.comparisons
    )
    assert ranks == {
        "delivery_plan_baseline": 1,
        "delivery_plan_cooler": 2,
        "delivery_plan_replanned": 3,
    }
    assert result.recommended_plan_id == "delivery_plan_baseline"
    assert DeliveryOptimizationReasonCode.ZERO_BASELINE_COST in result.reason_codes


def test_snapshot_mismatch_is_excluded_and_weight_map_must_match_contract() -> None:
    settings, validation = _validation("delivery_thermal_initial")
    cooler = next(plan for plan in validation.plans if plan.plan_id == "delivery_plan_cooler")
    stale_cooler = cooler.model_copy(update={"exposure_snapshot_id": "stale_snapshot"})
    stale_validation = validation.model_copy(
        update={
            "plans": tuple(
                stale_cooler if plan.plan_id == stale_cooler.plan_id else plan
                for plan in validation.plans
            )
        }
    )

    stale_result = _optimizer(settings).optimize(stale_validation)
    stale_comparison = next(
        item for item in stale_result.comparisons if item.plan_id == stale_cooler.plan_id
    )
    assert DeliveryOptimizationReasonCode.CONTEXT_MISMATCH in (
        stale_comparison.optimizer_reason_codes
    )
    assert stale_comparison.weighted_cost is None

    invalid_policy = settings.delivery.model_copy(update={"cost_weights": {"distance": 1.0}})
    with pytest.raises(ValueError, match="exactly"):
        DeliveryOptimizer(invalid_policy, settings.configuration_version)


def test_material_improvement_threshold_boundaries_are_not_rounded() -> None:
    settings = _settings()
    optimizer = _optimizer(settings)

    assert optimizer.material_improvement_percent(1.0, 0.921) == pytest.approx(7.9)
    assert not optimizer.meets_material_improvement(1.0, 0.921)
    assert optimizer.material_improvement_percent(1.0, 0.92) == pytest.approx(8.0)
    assert optimizer.meets_material_improvement(1.0, 0.92)
    assert optimizer.material_improvement_percent(1.0, 0.919) == pytest.approx(8.1)
    assert optimizer.meets_material_improvement(1.0, 0.919)
    assert optimizer.material_improvement_percent(0.0, 0.0) is None


def test_optimization_service_connects_hf06_validation_to_hf07_ranking() -> None:
    settings = _settings()
    repository = ScenarioRepository(Path("data"))
    scenario = repository.load_delivery_scenario()
    snapshot = repository.load_thermal_snapshot("delivery_thermal_initial")
    exposure_engine = RouteExposureEngine(settings.thermal_risk, settings.configuration_version)
    exposures = {
        plan.id: exposure_engine.score_route(plan.route, snapshot)
        for plan in scenario.candidate_plans
    }
    baseline_service = DeliveryBaselineService(
        repository,
        DeliveryConstraintValidator(settings.delivery, settings.configuration_version),
    )
    service = DeliveryOptimizationService(baseline_service, _optimizer(settings))

    validation, result = service.optimize(exposures, active_plan_id="delivery_plan_baseline")

    assert validation.baseline.plan_id == "delivery_plan_baseline"
    assert result.recommended_plan_id == "delivery_plan_cooler"


def test_bounded_candidate_set_excludes_extra_plans_from_scoring_and_ranking() -> None:
    settings, validation = _validation("delivery_thermal_initial")
    replanned = next(plan for plan in validation.plans if plan.plan_id == "delivery_plan_replanned")
    extra_plan = replanned.model_copy(update={"plan_id": "delivery_plan_extra"})
    extended_validation = validation.model_copy(update={"plans": validation.plans + (extra_plan,)})

    result = _optimizer(settings).optimize(extended_validation)
    excluded = next(
        comparison
        for comparison in result.comparisons
        if comparison.plan_id == "delivery_plan_replanned"
    )

    assert result.candidate_plan_ids == (
        "delivery_plan_baseline",
        "delivery_plan_cooler",
        "delivery_plan_extra",
    )
    assert excluded.weighted_cost is None
    assert excluded.rank is None
    assert DeliveryOptimizationReasonCode.OUTSIDE_BOUNDED_CANDIDATE_SET in (
        excluded.optimizer_reason_codes
    )


def test_ineligible_stored_baseline_blocks_active_plan_recommendation() -> None:
    settings, validation = _validation("delivery_thermal_initial")
    baseline = validation.baseline
    invalid_baseline = baseline.model_copy(update={"eligible": False, "valid": False})
    invalid_validation = validation.model_copy(
        update={
            "plans": tuple(
                invalid_baseline if plan.plan_id == baseline.plan_id else plan
                for plan in validation.plans
            )
        }
    )

    result = _optimizer(settings).optimize(
        invalid_validation, active_plan_id="delivery_plan_cooler"
    )

    assert result.recommended_plan_id is None
    assert not result.material_improvement_met
    assert DeliveryOptimizationReasonCode.STORED_BASELINE_NOT_ELIGIBLE in result.reason_codes
    assert all(comparison.weighted_cost is None for comparison in result.comparisons)
    assert all(not comparison.eligible for comparison in result.comparisons)


def test_delivery_service_forwards_only_eligible_comparisons_to_decision_context() -> None:
    settings = _settings()
    repository = ScenarioRepository(Path("data"))
    scenario = repository.load_delivery_scenario()
    snapshot = repository.load_thermal_snapshot("delivery_thermal_initial")
    exposure_engine = RouteExposureEngine(settings.thermal_risk, settings.configuration_version)
    exposures = {
        plan.id: exposure_engine.score_route(plan.route, snapshot)
        for plan in scenario.candidate_plans
    }
    baseline_service = DeliveryBaselineService(
        repository,
        DeliveryConstraintValidator(settings.delivery, settings.configuration_version),
    )
    delivery_service = DeliveryService(
        DeliveryOptimizationService(baseline_service, _optimizer(settings))
    )

    context = delivery_service.plan(exposures)

    assert context.recommended_plan_id == "delivery_plan_cooler"
    assert context.eligible_comparisons
    assert all(comparison.eligible for comparison in context.eligible_comparisons)


class _FixtureRouteProvider:
    """Test double proving generation consumes provider-owned route output."""

    def __init__(self) -> None:
        self.requests: list[tuple[tuple[str, ...], str]] = []

    def route_delivery_order(self, scenario, ordered_stop_ids, plan_id) -> DeliveryPlan:
        self.requests.append((ordered_stop_ids, plan_id))
        # It intentionally returns geometry for the wrong order. HF-06 must reject
        # it; the generator itself never derives replacement geometry.
        route = scenario.candidate_plans[0].route.model_copy(update={"id": plan_id})
        return DeliveryPlan(id=plan_id, ordered_stop_ids=ordered_stop_ids, route=route)


class _ValidFixtureRouteProvider:
    """Provider double that owns a route-backed alternative for the proposed order."""

    def route_delivery_order(self, scenario, ordered_stop_ids, plan_id) -> DeliveryPlan:
        stops = {stop.id: stop for stop in scenario.stops}
        current = Coordinate(
            latitude=scenario.depot.latitude,
            longitude=scenario.depot.longitude,
        )
        start = scenario.planned_start + timedelta(minutes=8)
        segments: list[RouteSegment] = []
        for index, stop_id in enumerate(ordered_stop_ids, start=1):
            stop = stops[stop_id]
            end = Coordinate(
                latitude=stop.coordinate.latitude,
                longitude=stop.coordinate.longitude,
            )
            duration = 7 if index == 1 else 10
            finish = start + timedelta(minutes=duration)
            segments.append(
                RouteSegment(
                    id=f"valid_generated_{index:02d}",
                    start=current,
                    end=end,
                    distance_km=1.5,
                    duration_minutes=duration,
                    estimated_start=start,
                    estimated_end=finish,
                )
            )
            start = max(finish, stop.earliest_time) + timedelta(
                minutes=stop.service_duration_minutes
            )
            current = end
        return DeliveryPlan(
            id=plan_id,
            ordered_stop_ids=ordered_stop_ids,
            route=RoutePlan(
                id=plan_id,
                mode=RouteMode.DELIVERY,
                source="valid_fixture_routing",
                freshness=DataFreshness.SIMULATED,
                segments=tuple(segments),
            ),
        )


def test_provider_routed_orders_must_pass_hf06_before_hf07_admission() -> None:
    settings = _settings()
    repository = ScenarioRepository(Path("data"))
    snapshot = repository.load_thermal_snapshot("delivery_thermal_initial")
    provider = _FixtureRouteProvider()
    generator = RoutedDeliveryCandidateGenerator(provider, max_candidates=2)
    service = DeliveryOptimizationService(
        DeliveryBaselineService(
            repository,
            DeliveryConstraintValidator(settings.delivery, settings.configuration_version),
        ),
        _optimizer(settings),
        candidate_generator=generator,
        exposure_engine=RouteExposureEngine(
            settings.thermal_risk, settings.configuration_version
        ),
    )

    validation, result = service.generate_and_optimize(snapshot)

    generated = [
        plan
        for plan in validation.plans
        if plan.plan_id.startswith("delivery_plan_generated")
    ]
    assert len(provider.requests) == 2
    assert len(generated) == 2
    assert all(not plan.eligible for plan in generated)
    assert result.candidate_plan_ids == (
        "delivery_plan_baseline",
        "delivery_plan_cooler",
        "delivery_plan_replanned",
    )
    assert all(plan.plan_id not in result.candidate_plan_ids for plan in generated)


def test_valid_provider_routed_order_is_admitted_and_ranked_by_hf07() -> None:
    settings = _settings()
    repository = ScenarioRepository(Path("data"))
    snapshot = repository.load_thermal_snapshot("delivery_thermal_initial")
    service = DeliveryOptimizationService(
        DeliveryBaselineService(
            repository,
            DeliveryConstraintValidator(settings.delivery, settings.configuration_version),
        ),
        _optimizer(settings),
        candidate_generator=RoutedDeliveryCandidateGenerator(
            _ValidFixtureRouteProvider(), max_candidates=1
        ),
        exposure_engine=RouteExposureEngine(
            settings.thermal_risk, settings.configuration_version
        ),
    )

    validation, result = service.generate_and_optimize(snapshot)
    generated_validation = next(
        plan for plan in validation.plans if plan.plan_id == "delivery_plan_generated_01"
    )
    generated_comparison = next(
        comparison
        for comparison in result.comparisons
        if comparison.plan_id == "delivery_plan_generated_01"
    )

    assert generated_validation.eligible
    assert result.candidate_plan_ids == (
        "delivery_plan_baseline",
        "delivery_plan_generated_01",
        "delivery_plan_cooler",
    )
    assert generated_comparison.eligible
    assert generated_comparison.weighted_cost is not None
    assert generated_comparison.rank is not None
