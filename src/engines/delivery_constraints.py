"""Deterministic delivery baseline timing and hard-constraint validation.

The module deliberately accepts already-loaded domain models and HF-05 exposure
results.  It does not fetch routes or thermal data, rank plans, make decisions,
or mutate application state.  Incomplete exposure is ineligible, but its scored
partial metrics and unscored segment IDs are retained for diagnostics.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from src.config import DeliveryPolicySettings
from src.domain.enums import DataFreshness, Priority, RouteMode
from src.domain.models import Coordinate, DeliveryPlan, DeliveryScenario
from src.engines.models import RouteExposureResult, ScoreStatus


class DeliveryConstraintCode(StrEnum):
    UNKNOWN_REFERENCE = "unknown_reference"
    STOP_SET_MISMATCH = "stop_set_mismatch"
    ROUTE_DISCONTINUITY = "route_discontinuity"
    ROUTE_STOP_MISMATCH = "route_stop_mismatch"
    ROUTE_MODE_MISMATCH = "route_mode_mismatch"
    ITINERARY_TIMING_INCONSISTENCY = "itinerary_timing_inconsistency"
    EARLY_WINDOW_WAIT = "early_window_wait"
    LATEST_WINDOW_BREACH = "latest_window_breach"
    CRITICAL_PRIORITY_BREACH = "critical_priority_breach"
    MAX_EXTRA_TRAVEL_BREACH = "max_extra_travel_breach"
    MAX_DETOUR_BREACH = "max_detour_breach"
    MISSING_EXPOSURE = "missing_exposure"
    EXPOSURE_ROUTE_MISMATCH = "exposure_route_mismatch"
    INCOMPLETE_EXPOSURE = "incomplete_exposure"
    SNAPSHOT_MISMATCH = "snapshot_mismatch"
    CONFIGURATION_MISMATCH = "configuration_mismatch"


class DeliveryConstraintSeverity(StrEnum):
    INFO = "info"
    ERROR = "error"


class DeliveryConstraintModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DeliveryConstraintReason(DeliveryConstraintModel):
    code: DeliveryConstraintCode
    severity: DeliveryConstraintSeverity
    stop_id: str | None = None
    segment_id: str | None = None
    detail: str


class DeliveryStopTiming(DeliveryConstraintModel):
    stop_id: str
    priority: Priority
    arrival_time: datetime
    service_start_time: datetime
    departure_time: datetime
    wait_minutes: float = Field(ge=0)
    lateness_minutes: float = Field(ge=0)
    within_time_window: bool


class DeliveryPlanValidation(DeliveryConstraintModel):
    plan_id: str
    stop_timings: tuple[DeliveryStopTiming, ...]
    total_distance_km: float = Field(ge=0)
    travel_duration_minutes: float = Field(ge=0)
    total_wait_minutes: float = Field(ge=0)
    total_service_minutes: float = Field(ge=0)
    final_departure_time: datetime | None = None
    extra_travel_minutes: float = 0
    detour_percent: float = 0
    exposure_snapshot_id: str | None = None
    exposure_source: str | None = None
    exposure_freshness: DataFreshness | None = None
    exposure_observation_time: datetime | None = None
    exposure_retrieved_at: datetime | None = None
    configuration_version: str | None = None
    total_exposure_risk_minutes: float | None = Field(default=None, ge=0)
    high_heat_minutes: float | None = Field(default=None, ge=0)
    scored_exposure_risk_minutes: float | None = Field(default=None, ge=0)
    scored_high_heat_minutes: float | None = Field(default=None, ge=0)
    unscored_segment_ids: tuple[str, ...] = ()
    priority_penalty: float = Field(ge=0)
    valid: bool
    eligible: bool
    reasons: tuple[DeliveryConstraintReason, ...]


class DeliveryValidationSet(DeliveryConstraintModel):
    baseline_plan_id: str
    input_snapshot_id: str | None = None
    configuration_version: str
    plans: tuple[DeliveryPlanValidation, ...]

    @property
    def baseline(self) -> DeliveryPlanValidation:
        return next(plan for plan in self.plans if plan.plan_id == self.baseline_plan_id)


class DeliveryConstraintValidator:
    """Evaluate stored delivery plans against the approved delivery policy."""

    def __init__(self, settings: DeliveryPolicySettings, configuration_version: str) -> None:
        self._settings = settings
        self._configuration_version = configuration_version

    def evaluate(
        self,
        scenario: DeliveryScenario,
        exposures_by_plan_id: Mapping[str, RouteExposureResult],
    ) -> DeliveryValidationSet:
        """Return deterministic validation results in fixture candidate order."""
        plans_by_id = {plan.id: plan for plan in scenario.candidate_plans}
        baseline = plans_by_id.get(scenario.baseline_plan_id)
        if baseline is None:  # Defensive: DeliveryScenario normally prevents this.
            raise ValueError("baseline_plan_id must refer to a candidate plan")

        baseline_distance = baseline.route.total_distance_km
        baseline_duration = baseline.route.total_duration_minutes
        baseline_exposure = exposures_by_plan_id.get(baseline.id)
        baseline_snapshot_id = baseline_exposure.snapshot_id if baseline_exposure else None

        results = tuple(
            self._validate_plan(
                scenario=scenario,
                plan=plan,
                exposure=exposures_by_plan_id.get(plan.id),
                baseline_distance=baseline_distance,
                baseline_duration=baseline_duration,
                baseline_snapshot_id=baseline_snapshot_id,
            )
            for plan in scenario.candidate_plans
        )
        return DeliveryValidationSet(
            baseline_plan_id=scenario.baseline_plan_id,
            input_snapshot_id=baseline_snapshot_id,
            configuration_version=self._configuration_version,
            plans=results,
        )

    def _validate_plan(
        self,
        *,
        scenario: DeliveryScenario,
        plan: DeliveryPlan,
        exposure: RouteExposureResult | None,
        baseline_distance: float,
        baseline_duration: float,
        baseline_snapshot_id: str | None,
    ) -> DeliveryPlanValidation:
        reasons: list[DeliveryConstraintReason] = []
        stops_by_id = {stop.id: stop for stop in scenario.stops}
        expected_stop_ids = set(stops_by_id)
        if set(plan.ordered_stop_ids) != expected_stop_ids or len(plan.ordered_stop_ids) != len(
            expected_stop_ids
        ):
            reasons.append(self._error(DeliveryConstraintCode.STOP_SET_MISMATCH, plan.id))
            for missing_stop_id in sorted(expected_stop_ids - set(plan.ordered_stop_ids)):
                missing_stop = stops_by_id[missing_stop_id]
                if missing_stop.priority == Priority.CRITICAL:
                    reasons.append(
                        self._error(
                            DeliveryConstraintCode.CRITICAL_PRIORITY_BREACH,
                            missing_stop_id,
                        )
                    )
        if len(plan.route.segments) != len(plan.ordered_stop_ids):
            reasons.append(self._error(DeliveryConstraintCode.ROUTE_STOP_MISMATCH, plan.id))
        if plan.route.mode != RouteMode.DELIVERY:
            reasons.append(self._error(DeliveryConstraintCode.ROUTE_MODE_MISMATCH, plan.id))

        for previous, current in zip(plan.route.segments, plan.route.segments[1:], strict=False):
            if not self._same_position(previous.end, current.start):
                reasons.append(
                    self._error(
                        DeliveryConstraintCode.ROUTE_DISCONTINUITY,
                        segment_id=current.id,
                    )
                )

        timings: list[DeliveryStopTiming] = []
        previous_departure: datetime | None = None
        for segment, stop_id in zip(plan.route.segments, plan.ordered_stop_ids, strict=False):
            stop = stops_by_id.get(stop_id)
            if stop is None:
                reasons.append(
                    self._error(DeliveryConstraintCode.UNKNOWN_REFERENCE, stop_id, segment.id)
                )
                continue
            if not self._same_position(segment.end, stop.coordinate):
                reasons.append(
                    self._error(DeliveryConstraintCode.ROUTE_STOP_MISMATCH, stop_id, segment.id)
                )
            if previous_departure is not None and segment.estimated_start < previous_departure:
                reasons.append(
                    self._error(
                        DeliveryConstraintCode.ITINERARY_TIMING_INCONSISTENCY,
                        stop_id,
                        segment.id,
                    )
                )

            arrival = segment.estimated_end
            service_start = max(arrival, stop.earliest_time)
            departure = service_start + timedelta(minutes=stop.service_duration_minutes)
            wait_minutes = (service_start - arrival).total_seconds() / 60
            lateness_minutes = max(
                0.0, (service_start - stop.latest_time).total_seconds() / 60
            )
            within_time_window = lateness_minutes <= self._settings.max_delivery_delay_minutes
            timings.append(
                DeliveryStopTiming(
                    stop_id=stop.id,
                    priority=stop.priority,
                    arrival_time=arrival,
                    service_start_time=service_start,
                    departure_time=departure,
                    wait_minutes=wait_minutes,
                    lateness_minutes=lateness_minutes,
                    within_time_window=within_time_window,
                )
            )
            if wait_minutes > 0:
                reasons.append(
                    DeliveryConstraintReason(
                        code=DeliveryConstraintCode.EARLY_WINDOW_WAIT,
                        severity=DeliveryConstraintSeverity.INFO,
                        stop_id=stop.id,
                        segment_id=segment.id,
                        detail="Arrival precedes the approved service window.",
                    )
                )
            if not within_time_window:
                reasons.append(
                    self._error(DeliveryConstraintCode.LATEST_WINDOW_BREACH, stop.id, segment.id)
                )
                if stop.priority == Priority.CRITICAL:
                    reasons.append(
                        self._error(
                            DeliveryConstraintCode.CRITICAL_PRIORITY_BREACH, stop.id, segment.id
                        )
                    )
            previous_departure = departure

        if plan.route.segments and not self._same_position(
            plan.route.segments[0].start, scenario.depot
        ):
            reasons.append(self._error(DeliveryConstraintCode.ROUTE_STOP_MISMATCH, plan.id))

        extra_travel = plan.route.total_duration_minutes - baseline_duration
        detour_percent = (
            (plan.route.total_distance_km - baseline_distance) / baseline_distance
        ) * 100
        if extra_travel > self._settings.max_delivery_extra_travel_minutes:
            reasons.append(self._error(DeliveryConstraintCode.MAX_EXTRA_TRAVEL_BREACH, plan.id))
        if detour_percent > self._settings.max_delivery_detour_percent:
            reasons.append(self._error(DeliveryConstraintCode.MAX_DETOUR_BREACH, plan.id))

        self._validate_exposure(
            exposure=exposure,
            plan=plan,
            baseline_snapshot_id=baseline_snapshot_id,
            reasons=reasons,
        )
        errors = any(reason.severity == DeliveryConstraintSeverity.ERROR for reason in reasons)
        return DeliveryPlanValidation(
            plan_id=plan.id,
            stop_timings=tuple(timings),
            total_distance_km=plan.route.total_distance_km,
            travel_duration_minutes=plan.route.total_duration_minutes,
            total_wait_minutes=sum(timing.wait_minutes for timing in timings),
            total_service_minutes=sum(
                stop.service_duration_minutes
                for stop_id in plan.ordered_stop_ids
                if (stop := stops_by_id.get(stop_id)) is not None
            ),
            final_departure_time=timings[-1].departure_time if timings else None,
            extra_travel_minutes=extra_travel,
            detour_percent=detour_percent,
            exposure_snapshot_id=exposure.snapshot_id if exposure else None,
            exposure_source=exposure.source if exposure else None,
            exposure_freshness=exposure.freshness if exposure else None,
            exposure_observation_time=exposure.observation_time if exposure else None,
            exposure_retrieved_at=exposure.retrieved_at if exposure else None,
            configuration_version=exposure.configuration_version if exposure else None,
            total_exposure_risk_minutes=(
                exposure.total_exposure_risk_minutes if exposure else None
            ),
            high_heat_minutes=exposure.high_heat_minutes if exposure else None,
            scored_exposure_risk_minutes=(
                exposure.scored_exposure_risk_minutes if exposure else None
            ),
            scored_high_heat_minutes=exposure.scored_high_heat_minutes if exposure else None,
            unscored_segment_ids=exposure.unscored_segment_ids if exposure else (),
            priority_penalty=sum(
                timing.lateness_minutes * _PRIORITY_PENALTY_MULTIPLIERS[timing.priority]
                for timing in timings
            ),
            valid=not errors,
            eligible=not errors,
            reasons=tuple(reasons),
        )

    def _validate_exposure(
        self,
        *,
        exposure: RouteExposureResult | None,
        plan: DeliveryPlan,
        baseline_snapshot_id: str | None,
        reasons: list[DeliveryConstraintReason],
    ) -> None:
        if exposure is None:
            reasons.append(self._error(DeliveryConstraintCode.MISSING_EXPOSURE, plan.id))
            return
        if exposure.route_id != plan.route.id:
            reasons.append(self._error(DeliveryConstraintCode.EXPOSURE_ROUTE_MISMATCH, plan.id))
        if exposure.configuration_version != self._configuration_version:
            reasons.append(self._error(DeliveryConstraintCode.CONFIGURATION_MISMATCH, plan.id))
        if baseline_snapshot_id is not None and exposure.snapshot_id != baseline_snapshot_id:
            reasons.append(self._error(DeliveryConstraintCode.SNAPSHOT_MISMATCH, plan.id))
        if (
            exposure.status != ScoreStatus.SCORED
            or exposure.total_exposure_risk_minutes is None
            or exposure.high_heat_minutes is None
            or exposure.unscored_segment_ids
        ):
            reasons.append(self._error(DeliveryConstraintCode.INCOMPLETE_EXPOSURE, plan.id))

    @staticmethod
    def _error(
        code: DeliveryConstraintCode,
        stop_id: str | None = None,
        segment_id: str | None = None,
    ) -> DeliveryConstraintReason:
        return DeliveryConstraintReason(
            code=code,
            severity=DeliveryConstraintSeverity.ERROR,
            stop_id=stop_id,
            segment_id=segment_id,
            detail=code.value.replace("_", " "),
        )

    @staticmethod
    def _same_position(first: Coordinate, second: Coordinate) -> bool:
        """Compare route geometry to stops without requiring matching display metadata."""
        return first.latitude == second.latitude and first.longitude == second.longitude


# This is a deterministic metric for HF-07 to normalize across its candidate set;
# it is not a selection rule.  Critical lateness remains a hard constraint above.
_PRIORITY_PENALTY_MULTIPLIERS: dict[Priority, int] = {
    Priority.LOW: 1,
    Priority.NORMAL: 2,
    Priority.HIGH: 3,
    Priority.CRITICAL: 4,
}
