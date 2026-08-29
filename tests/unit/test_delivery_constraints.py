from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from src.config import Settings, _policy_defaults
from src.domain.enums import RouteMode
from src.domain.models import Coordinate
from src.domain.scenario_repository import ScenarioRepository
from src.engines.delivery_constraints import DeliveryConstraintCode, DeliveryConstraintValidator
from src.engines.models import ScoreStatus
from src.engines.route_exposure import RouteExposureEngine
from src.services.delivery_baseline_service import DeliveryBaselineService


def _settings() -> Settings:
    return Settings(**_policy_defaults())


def _scenario_and_exposures():
    settings = _settings()
    repository = ScenarioRepository(Path("data"))
    scenario = repository.load_delivery_scenario()
    snapshot = repository.load_thermal_snapshot("delivery_thermal_initial")
    exposure_engine = RouteExposureEngine(settings.thermal_risk, settings.configuration_version)
    exposures = {
        plan.id: exposure_engine.score_route(plan.route, snapshot)
        for plan in scenario.candidate_plans
    }
    return settings, scenario, exposures


def _result():
    settings, scenario, exposures = _scenario_and_exposures()
    return DeliveryConstraintValidator(settings.delivery, settings.configuration_version).evaluate(
        scenario, exposures
    )


def test_baseline_has_deterministic_stop_timing_and_complete_provenance() -> None:
    result = _result()
    baseline = result.baseline

    assert baseline.plan_id == "delivery_plan_baseline"
    assert baseline.valid and baseline.eligible
    assert len(baseline.stop_timings) == 5
    assert baseline.stop_timings[0].arrival_time.isoformat() == "2026-08-22T08:15:00+00:00"
    assert baseline.stop_timings[0].departure_time.isoformat() == "2026-08-22T08:23:00+00:00"
    assert baseline.total_wait_minutes == 0
    assert baseline.total_service_minutes == 39
    assert baseline.extra_travel_minutes == 0
    assert baseline.detour_percent == 0
    assert baseline.exposure_snapshot_id == "delivery_thermal_initial"
    assert baseline.total_exposure_risk_minutes is not None
    assert baseline.high_heat_minutes is not None
    assert baseline.priority_penalty == 0


def test_validation_output_is_deterministic_and_keeps_early_wait_as_information() -> None:
    settings, scenario, exposures = _scenario_and_exposures()
    stop_05 = next(stop for stop in scenario.stops if stop.id == "stop_05")
    waiting_stop = stop_05.model_copy(
        update={"earliest_time": stop_05.earliest_time + timedelta(minutes=20)}
    )
    waiting_scenario = scenario.model_copy(
        update={
            "stops": tuple(
                waiting_stop if stop.id == waiting_stop.id else stop for stop in scenario.stops
            )
        }
    )
    validator = DeliveryConstraintValidator(settings.delivery, settings.configuration_version)
    first = validator.evaluate(waiting_scenario, exposures)
    second = validator.evaluate(waiting_scenario, exposures)
    cooler = next(plan for plan in first.plans if plan.plan_id == "delivery_plan_cooler")

    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert DeliveryConstraintCode.EARLY_WINDOW_WAIT in {reason.code for reason in cooler.reasons}
    assert cooler.valid and cooler.eligible


def test_incomplete_exposure_is_ineligible_without_zeroing_partial_metrics() -> None:
    settings, scenario, exposures = _scenario_and_exposures()
    cooler = next(plan for plan in scenario.candidate_plans if plan.id == "delivery_plan_cooler")
    exposures[cooler.id] = exposures[cooler.id].model_copy(
        update={
            "status": ScoreStatus.INCOMPLETE,
            "total_exposure_risk_minutes": None,
            "high_heat_minutes": None,
            "unscored_segment_ids": ("cooler_01",),
        }
    )

    validator = DeliveryConstraintValidator(settings.delivery, settings.configuration_version)
    result = validator.evaluate(scenario, exposures)
    validation = next(plan for plan in result.plans if plan.plan_id == cooler.id)

    assert not validation.valid and not validation.eligible
    assert validation.total_exposure_risk_minutes is None
    assert validation.high_heat_minutes is None
    assert (
        validation.scored_exposure_risk_minutes
        == exposures[cooler.id].scored_exposure_risk_minutes
    )
    assert validation.scored_high_heat_minutes == exposures[cooler.id].scored_high_heat_minutes
    assert validation.unscored_segment_ids == ("cooler_01",)
    assert DeliveryConstraintCode.INCOMPLETE_EXPOSURE in {
        reason.code for reason in validation.reasons
    }


def test_late_critical_stop_gets_window_and_priority_reasons() -> None:
    settings, scenario, exposures = _scenario_and_exposures()
    baseline = next(
        plan for plan in scenario.candidate_plans if plan.id == scenario.baseline_plan_id
    )
    critical_stop = next(stop for stop in scenario.stops if stop.id == "stop_01")
    late_window = critical_stop.earliest_time - timedelta(minutes=1)
    late_stop = critical_stop.model_copy(
        update={"earliest_time": late_window, "latest_time": late_window}
    )
    late_scenario = scenario.model_copy(
        update={
            "stops": (late_stop,)
            + tuple(stop for stop in scenario.stops if stop != critical_stop)
        }
    )

    validator = DeliveryConstraintValidator(settings.delivery, settings.configuration_version)
    result = validator.evaluate(late_scenario, exposures)
    validation = next(plan for plan in result.plans if plan.plan_id == baseline.id)

    codes = {reason.code for reason in validation.reasons}
    assert DeliveryConstraintCode.LATEST_WINDOW_BREACH in codes
    assert DeliveryConstraintCode.CRITICAL_PRIORITY_BREACH in codes
    assert not validation.eligible
    assert validation.priority_penalty == 4


def test_service_loads_the_repository_scenario_before_validation() -> None:
    settings, _, exposures = _scenario_and_exposures()
    service = DeliveryBaselineService(
        ScenarioRepository(Path("data")),
        DeliveryConstraintValidator(settings.delivery, settings.configuration_version),
    )

    assert service.validate(exposures).baseline.plan_id == "delivery_plan_baseline"


def test_arrival_exactly_at_latest_time_is_valid() -> None:
    settings, scenario, exposures = _scenario_and_exposures()
    first_stop = next(stop for stop in scenario.stops if stop.id == "stop_01")
    exact_stop = first_stop.model_copy(
        update={"earliest_time": first_stop.earliest_time, "latest_time": first_stop.earliest_time}
    )
    exact_scenario = scenario.model_copy(
        update={
            "stops": tuple(
                exact_stop if stop.id == exact_stop.id else stop for stop in scenario.stops
            )
        }
    )

    validator = DeliveryConstraintValidator(settings.delivery, settings.configuration_version)
    result = validator.evaluate(exact_scenario, exposures)
    baseline_timing = result.baseline.stop_timings[0]

    assert baseline_timing.arrival_time == exact_stop.latest_time
    assert baseline_timing.within_time_window


def test_missing_critical_stop_has_stop_set_and_priority_reasons() -> None:
    settings, scenario, exposures = _scenario_and_exposures()
    cooler = next(plan for plan in scenario.candidate_plans if plan.id == "delivery_plan_cooler")
    missing_critical_plan = cooler.model_copy(
        update={
            "ordered_stop_ids": tuple(
                stop_id for stop_id in cooler.ordered_stop_ids if stop_id != "stop_01"
            ),
            "route": cooler.route.model_copy(update={"segments": cooler.route.segments[1:]}),
        }
    )
    changed_scenario = scenario.model_copy(
        update={
            "candidate_plans": tuple(
                missing_critical_plan if plan.id == cooler.id else plan
                for plan in scenario.candidate_plans
            )
        }
    )

    validator = DeliveryConstraintValidator(settings.delivery, settings.configuration_version)
    result = validator.evaluate(changed_scenario, exposures)
    validation = next(plan for plan in result.plans if plan.plan_id == cooler.id)
    codes = {reason.code for reason in validation.reasons}

    assert DeliveryConstraintCode.STOP_SET_MISMATCH in codes
    assert DeliveryConstraintCode.CRITICAL_PRIORITY_BREACH in codes
    assert not validation.eligible


def test_route_discontinuity_and_wrong_mode_are_rejected() -> None:
    settings, scenario, exposures = _scenario_and_exposures()
    cooler = next(plan for plan in scenario.candidate_plans if plan.id == "delivery_plan_cooler")
    second_segment = cooler.route.segments[1].model_copy(
        update={"start": Coordinate(latitude=30.0, longitude=31.0)}
    )
    invalid_route = cooler.route.model_copy(
        update={
            "mode": RouteMode.PEDESTRIAN,
            "segments": (cooler.route.segments[0], second_segment) + cooler.route.segments[2:],
        }
    )
    invalid_plan = cooler.model_copy(update={"route": invalid_route})
    changed_scenario = scenario.model_copy(
        update={
            "candidate_plans": tuple(
                invalid_plan if plan.id == cooler.id else plan for plan in scenario.candidate_plans
            )
        }
    )

    validator = DeliveryConstraintValidator(settings.delivery, settings.configuration_version)
    result = validator.evaluate(changed_scenario, exposures)
    validation = next(plan for plan in result.plans if plan.plan_id == cooler.id)
    codes = {reason.code for reason in validation.reasons}

    assert DeliveryConstraintCode.ROUTE_DISCONTINUITY in codes
    assert DeliveryConstraintCode.ROUTE_MODE_MISMATCH in codes
    assert not validation.eligible


def test_unknown_stop_and_itinerary_timing_inconsistency_are_rejected() -> None:
    settings, scenario, exposures = _scenario_and_exposures()
    cooler = next(plan for plan in scenario.candidate_plans if plan.id == "delivery_plan_cooler")
    delayed_service_overlap = cooler.route.segments[1].model_copy(
        update={"estimated_start": cooler.route.segments[0].estimated_end}
    )
    invalid_plan = cooler.model_copy(
        update={
            "ordered_stop_ids": cooler.ordered_stop_ids[:-1] + ("unknown_stop",),
            "route": cooler.route.model_copy(
                update={
                    "segments": (cooler.route.segments[0], delayed_service_overlap)
                    + cooler.route.segments[2:]
                }
            ),
        }
    )
    changed_scenario = scenario.model_copy(
        update={
            "candidate_plans": tuple(
                invalid_plan if plan.id == cooler.id else plan for plan in scenario.candidate_plans
            )
        }
    )

    validator = DeliveryConstraintValidator(settings.delivery, settings.configuration_version)
    result = validator.evaluate(changed_scenario, exposures)
    validation = next(plan for plan in result.plans if plan.plan_id == cooler.id)
    codes = {reason.code for reason in validation.reasons}

    assert DeliveryConstraintCode.UNKNOWN_REFERENCE in codes
    assert DeliveryConstraintCode.ITINERARY_TIMING_INCONSISTENCY in codes
    assert not validation.eligible


def test_missing_and_inconsistent_exposure_references_are_rejected() -> None:
    settings, scenario, exposures = _scenario_and_exposures()
    cooler = next(plan for plan in scenario.candidate_plans if plan.id == "delivery_plan_cooler")
    exposures.pop(cooler.id)

    validator = DeliveryConstraintValidator(settings.delivery, settings.configuration_version)
    missing_result = validator.evaluate(scenario, exposures)
    missing_validation = next(plan for plan in missing_result.plans if plan.plan_id == cooler.id)
    assert DeliveryConstraintCode.MISSING_EXPOSURE in {
        reason.code for reason in missing_validation.reasons
    }

    exposures[cooler.id] = next(
        plan_exposure
        for plan_id, plan_exposure in _scenario_and_exposures()[2].items()
        if plan_id == cooler.id
    ).model_copy(
        update={
            "route_id": "wrong_route",
            "snapshot_id": "wrong_snapshot",
            "configuration_version": "wrong_version",
        }
    )
    inconsistent_result = validator.evaluate(scenario, exposures)
    inconsistent_validation = next(
        plan for plan in inconsistent_result.plans if plan.plan_id == cooler.id
    )
    codes = {reason.code for reason in inconsistent_validation.reasons}

    assert DeliveryConstraintCode.EXPOSURE_ROUTE_MISMATCH in codes
    assert DeliveryConstraintCode.SNAPSHOT_MISMATCH in codes
    assert DeliveryConstraintCode.CONFIGURATION_MISMATCH in codes


def test_extra_travel_and_detour_boundaries_are_configuration_driven() -> None:
    settings, scenario, exposures = _scenario_and_exposures()
    cooler = next(plan for plan in scenario.candidate_plans if plan.id == "delivery_plan_cooler")
    longer_segment = cooler.route.segments[1].model_copy(update={"distance_km": 4.0})
    longer_route = cooler.route.model_copy(
        update={"segments": (cooler.route.segments[0], longer_segment) + cooler.route.segments[2:]}
    )
    longer_cooler = cooler.model_copy(update={"route": longer_route})
    changed_scenario = scenario.model_copy(
        update={
            "candidate_plans": tuple(
                longer_cooler if plan.id == cooler.id else plan for plan in scenario.candidate_plans
            )
        }
    )

    limited_policy = settings.delivery.model_copy(update={"max_delivery_extra_travel_minutes": 0})
    validator = DeliveryConstraintValidator(limited_policy, settings.configuration_version)
    result = validator.evaluate(changed_scenario, exposures)
    validation = next(plan for plan in result.plans if plan.plan_id == cooler.id)

    codes = {reason.code for reason in validation.reasons}
    assert DeliveryConstraintCode.MAX_EXTRA_TRAVEL_BREACH in codes
    assert DeliveryConstraintCode.MAX_DETOUR_BREACH in codes
