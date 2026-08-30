"""Immutable Pydantic domain models for HeatFlow's offline MVP fixtures."""

from __future__ import annotations

from datetime import UTC, datetime
from math import isclose, isfinite
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    field_validator,
    model_validator,
)

from src.domain.enums import (
    ActionType,
    DataFreshness,
    DecisionMode,
    IndoorOutdoor,
    JourneyPreference,
    PolicyReasonCode,
    Priority,
    RouteMode,
)

StableId = Annotated[str, StringConstraints(min_length=1, pattern=r"^[a-z0-9_]+$")]
NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
KpiDirection = Literal["decrease", "increase within limit", "unchanged", "no action"]
DataKind = Literal["simulated", "cached", "live"]


def _utc_timestamp(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must include a UTC offset")
    return value.astimezone(UTC)


def _finite(value: float, label: str) -> float:
    if not isfinite(value):
        raise ValueError(f"{label} must be finite")
    return value


class DomainModel(BaseModel):
    """Strict, frozen base model so invalid fixture fields cannot be ignored."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Coordinate(DomainModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    id: StableId | None = None
    name: NonBlank | None = None

    @field_validator("latitude", "longitude")
    @classmethod
    def validate_finite(cls, value: float, info: object) -> float:
        return _finite(value, str(getattr(info, "field_name", "coordinate")))


class TimeInterval(DomainModel):
    start: datetime
    end: datetime

    @field_validator("start", "end")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        return _utc_timestamp(value)

    @model_validator(mode="after")
    def validate_order(self) -> TimeInterval:
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class ThermalCondition(DomainModel):
    coordinate: Coordinate
    timestamp: datetime
    source: NonBlank
    freshness: DataFreshness
    retrieved_at: datetime
    temperature_c: float | None = None
    apparent_temperature_c: float | None = None
    heat_index_c: float | None = None
    wet_bulb_temperature_c: float | None = None

    @field_validator("timestamp", "retrieved_at")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        return _utc_timestamp(value)

    @model_validator(mode="after")
    def validate_measures(self) -> ThermalCondition:
        measures = (
            self.temperature_c,
            self.apparent_temperature_c,
            self.heat_index_c,
            self.wet_bulb_temperature_c,
        )
        if not any(value is not None for value in measures):
            raise ValueError("at least one thermal measure is required")
        for value in measures:
            if value is not None:
                _finite(value, "thermal measure")
        return self


class ThermalSnapshot(DomainModel):
    id: StableId
    scenario_id: StableId
    source: NonBlank
    freshness: DataFreshness
    observation_time: datetime
    retrieved_at: datetime
    affected_candidate_ids: tuple[StableId, ...]
    conditions: tuple[ThermalCondition, ...] = Field(min_length=1)

    @field_validator("observation_time", "retrieved_at")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        return _utc_timestamp(value)

    @field_validator("affected_candidate_ids")
    @classmethod
    def validate_candidate_ids(cls, value: tuple[StableId, ...]) -> tuple[StableId, ...]:
        if len(value) != len(set(value)):
            raise ValueError("affected_candidate_ids must not contain duplicates")
        return value

    @model_validator(mode="after")
    def validate_condition_provenance(self) -> ThermalSnapshot:
        for condition in self.conditions:
            if (
                condition.source != self.source
                or condition.freshness != self.freshness
                or condition.retrieved_at != self.retrieved_at
            ):
                raise ValueError("condition provenance must match its thermal snapshot")
        return self


class RouteSegment(DomainModel):
    id: StableId
    start: Coordinate
    end: Coordinate
    distance_km: float = Field(gt=0)
    duration_minutes: float = Field(gt=0)
    estimated_start: datetime
    estimated_end: datetime

    @field_validator("distance_km", "duration_minutes")
    @classmethod
    def validate_finite(cls, value: float, info: object) -> float:
        return _finite(value, str(getattr(info, "field_name", "route metric")))

    @field_validator("estimated_start", "estimated_end")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        return _utc_timestamp(value)

    @model_validator(mode="after")
    def validate_interval(self) -> RouteSegment:
        if self.estimated_end <= self.estimated_start:
            raise ValueError("estimated_end must be after estimated_start")
        return self


class RoutePlan(DomainModel):
    id: StableId
    mode: RouteMode
    source: NonBlank
    freshness: DataFreshness
    segments: tuple[RouteSegment, ...] = Field(min_length=1)
    label: NonBlank | None = None
    expected_total_distance_km: float | None = Field(default=None, gt=0)
    expected_total_duration_minutes: float | None = Field(default=None, gt=0)

    @field_validator("expected_total_distance_km", "expected_total_duration_minutes")
    @classmethod
    def validate_optional_total(cls, value: float | None, info: object) -> float | None:
        if value is None:
            return value
        return _finite(value, str(getattr(info, "field_name", "route total")))

    @computed_field
    @property
    def total_distance_km(self) -> float:
        return sum(segment.distance_km for segment in self.segments)

    @computed_field
    @property
    def total_duration_minutes(self) -> float:
        return sum(segment.duration_minutes for segment in self.segments)

    @model_validator(mode="after")
    def validate_segments_and_totals(self) -> RoutePlan:
        segment_ids = [segment.id for segment in self.segments]
        if len(segment_ids) != len(set(segment_ids)):
            raise ValueError("route segment IDs must be unique")
        for previous, current in zip(self.segments, self.segments[1:], strict=False):
            if previous.end != current.start:
                raise ValueError("route segments must be contiguous")
        if self.expected_total_distance_km is not None and not isclose(
            self.total_distance_km, self.expected_total_distance_km, abs_tol=1e-6
        ):
            raise ValueError("declared total distance does not match segment total")
        if self.expected_total_duration_minutes is not None and not isclose(
            self.total_duration_minutes, self.expected_total_duration_minutes, abs_tol=1e-6
        ):
            raise ValueError("declared total duration does not match segment total")
        return self


class DeliveryStop(DomainModel):
    id: StableId
    name: NonBlank
    coordinate: Coordinate
    priority: Priority
    service_duration_minutes: int = Field(ge=0)
    earliest_time: datetime
    latest_time: datetime

    @field_validator("earliest_time", "latest_time")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        return _utc_timestamp(value)

    @model_validator(mode="after")
    def validate_time_window(self) -> DeliveryStop:
        if self.latest_time < self.earliest_time:
            raise ValueError("latest_time must not be before earliest_time")
        return self


class DeliveryPlan(DomainModel):
    id: StableId
    ordered_stop_ids: tuple[StableId, ...] = Field(min_length=1)
    route: RoutePlan

    @field_validator("ordered_stop_ids")
    @classmethod
    def validate_ordered_stops(cls, value: tuple[StableId, ...]) -> tuple[StableId, ...]:
        if len(value) != len(set(value)):
            raise ValueError("ordered_stop_ids must not contain duplicates")
        return value


class PedestrianJourney(DomainModel):
    scenario_id: StableId
    origin: Coordinate
    destination: Coordinate
    preference: JourneyPreference
    candidate_routes: tuple[RoutePlan, ...] = Field(min_length=1)
    selected_route_id: StableId | None = None

    @model_validator(mode="after")
    def validate_candidates(self) -> PedestrianJourney:
        route_ids = [route.id for route in self.candidate_routes]
        if len(route_ids) != len(set(route_ids)):
            raise ValueError("candidate route IDs must be unique")
        if self.selected_route_id is not None and self.selected_route_id not in route_ids:
            raise ValueError("selected_route_id must refer to a candidate route")
        return self


class ConstructionTask(DomainModel):
    id: StableId
    name: NonBlank
    task_type: NonBlank
    indoor_outdoor: IndoorOutdoor
    planned_start: datetime
    duration_minutes: int = Field(ge=0)
    priority: Priority

    @field_validator("planned_start")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        return _utc_timestamp(value)


class ConstructionScheduleEntry(DomainModel):
    task_id: StableId
    planned_start: datetime

    @field_validator("planned_start")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        return _utc_timestamp(value)


_SELECTION_ACTIONS = frozenset(
    {
        ActionType.SELECT_ALTERNATIVE_ROUTE,
        ActionType.REORDER_DELIVERIES,
        ActionType.REPLAN_DELIVERIES,
        ActionType.REPLAN_PEDESTRIAN_ROUTE,
        ActionType.RESCHEDULE_CONSTRUCTION_DEMO,
    }
)

_EXPECTED_ACTIONS_BY_MODE = {
    DecisionMode.DELIVERY: frozenset({ActionType.REPLAN_DELIVERIES, ActionType.KEEP_CURRENT_PLAN}),
    DecisionMode.PEDESTRIAN: frozenset(
        {
            ActionType.SELECT_ALTERNATIVE_ROUTE,
            ActionType.REPLAN_PEDESTRIAN_ROUTE,
            ActionType.KEEP_CURRENT_PLAN,
        }
    ),
    DecisionMode.CONSTRUCTION_DEMO: frozenset({ActionType.RESCHEDULE_CONSTRUCTION_DEMO}),
}


class AgentDecision(DomainModel):
    decision_id: StableId
    mode: DecisionMode
    action: ActionType
    reason: NonBlank
    alternatives_considered: tuple[StableId, ...] = ()
    requires_replan: bool
    input_snapshot_id: StableId
    selected_option_id: StableId | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)

    @field_validator("confidence")
    @classmethod
    def validate_confidence(cls, value: float | None) -> float | None:
        if value is None:
            return value
        return _finite(value, "confidence")

    @model_validator(mode="after")
    def validate_selection(self) -> AgentDecision:
        if len(self.alternatives_considered) != len(set(self.alternatives_considered)):
            raise ValueError("alternatives_considered must not contain duplicates")
        if self.action in _SELECTION_ACTIONS and self.selected_option_id is None:
            raise ValueError("selected_option_id is required for a selection action")
        return self


class PolicyResult(DomainModel):
    """Immutable authorization outcome; only an accepted result may be applied.

    Carries the snapshot and candidate-set it was validated against so that
    HF-13 may reject stale application attempts without reconstructing the
    context.
    """

    decision: AgentDecision
    accepted: bool
    reason_codes: tuple[PolicyReasonCode, ...] = ()
    current_snapshot_id: StableId
    candidate_context_id: StableId

    @model_validator(mode="after")
    def validate_reason_codes(self) -> PolicyResult:
        if self.accepted and self.reason_codes:
            raise ValueError("an accepted decision must have no rejection reason codes")
        if not self.accepted and not self.reason_codes:
            raise ValueError("a rejected decision must have at least one reason code")
        return self


class GeographicBounds(DomainModel):
    min_latitude: float = Field(ge=-90, le=90)
    max_latitude: float = Field(ge=-90, le=90)
    min_longitude: float = Field(ge=-180, le=180)
    max_longitude: float = Field(ge=-180, le=180)

    @model_validator(mode="after")
    def validate_bounds(self) -> GeographicBounds:
        if self.min_latitude >= self.max_latitude or self.min_longitude >= self.max_longitude:
            raise ValueError("minimum bounds must be less than maximum bounds")
        return self


class ExpectedOutcome(DomainModel):
    outcome_id: StableId
    mode: DecisionMode
    policy_config_version: NonBlank
    snapshot_id: StableId
    allowed_option_ids: tuple[StableId, ...] = Field(min_length=1)
    expected_selected_option_id: StableId
    expected_action: ActionType
    constraint_expectation: NonBlank
    expected_kpi_directions: dict[NonBlank, KpiDirection] = Field(min_length=1)
    active_option_id: StableId | None = None
    preference: JourneyPreference | None = None

    @model_validator(mode="after")
    def validate_options(self) -> ExpectedOutcome:
        if len(self.allowed_option_ids) != len(set(self.allowed_option_ids)):
            raise ValueError("allowed_option_ids must not contain duplicates")
        if self.expected_selected_option_id not in self.allowed_option_ids:
            raise ValueError("expected_selected_option_id must be allowed")
        if (
            self.active_option_id is not None
            and self.active_option_id not in self.allowed_option_ids
        ):
            raise ValueError("active_option_id must be allowed")
        return self


class ScenarioMetadata(DomainModel):
    scenario_id: StableId
    mode: DecisionMode
    data_kind: DataKind
    thermal_snapshot_ids: tuple[StableId, ...] = Field(min_length=1)
    expected_outcomes: tuple[ExpectedOutcome, ...] = Field(min_length=1)

    @field_validator("thermal_snapshot_ids")
    @classmethod
    def validate_snapshot_ids(cls, value: tuple[StableId, ...]) -> tuple[StableId, ...]:
        if len(value) != len(set(value)):
            raise ValueError("thermal_snapshot_ids must not contain duplicates")
        return value


class ScenarioManifest(DomainModel):
    schema_version: NonBlank
    policy_config_version: NonBlank
    geographic_bounds: GeographicBounds
    scenario_files: dict[NonBlank, NonBlank] = Field(min_length=1)
    scenarios: tuple[ScenarioMetadata, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_manifest_identity(self) -> ScenarioManifest:
        fixture_paths = list(self.scenario_files.values())
        if len(fixture_paths) != len(set(fixture_paths)):
            raise ValueError("scenario fixture paths must be unique")
        scenario_ids = [scenario.scenario_id for scenario in self.scenarios]
        if len(scenario_ids) != len(set(scenario_ids)):
            raise ValueError("scenario IDs must be unique")
        outcome_ids = [
            outcome.outcome_id
            for scenario in self.scenarios
            for outcome in scenario.expected_outcomes
        ]
        if len(outcome_ids) != len(set(outcome_ids)):
            raise ValueError("expected outcome IDs must be unique")
        for scenario in self.scenarios:
            for outcome in scenario.expected_outcomes:
                if outcome.mode != scenario.mode:
                    raise ValueError(
                        f"outcome {outcome.outcome_id} must use its parent scenario mode"
                    )
                if outcome.policy_config_version != self.policy_config_version:
                    raise ValueError(
                        f"outcome {outcome.outcome_id} must use the manifest policy version"
                    )
                if outcome.expected_action not in _EXPECTED_ACTIONS_BY_MODE[outcome.mode]:
                    raise ValueError(
                        f"outcome {outcome.outcome_id} has an action invalid for "
                        f"{outcome.mode} mode"
                    )
        return self


class Driver(DomainModel):
    id: StableId
    name: NonBlank


class DeliveryScenario(DomainModel):
    scenario_id: StableId
    data_kind: DataKind
    timezone: NonBlank
    driver: Driver
    depot: Coordinate
    planned_start: datetime
    stops: tuple[DeliveryStop, ...] = Field(min_length=1)
    baseline_plan_id: StableId
    candidate_plans: tuple[DeliveryPlan, ...] = Field(min_length=1)

    @field_validator("planned_start")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        return _utc_timestamp(value)

    @model_validator(mode="after")
    def validate_ids(self) -> DeliveryScenario:
        stop_ids = [stop.id for stop in self.stops]
        plan_ids = [plan.id for plan in self.candidate_plans]
        if len(stop_ids) != len(set(stop_ids)):
            raise ValueError("delivery stop IDs must be unique")
        if len(plan_ids) != len(set(plan_ids)):
            raise ValueError("delivery plan IDs must be unique")
        if self.baseline_plan_id not in plan_ids:
            raise ValueError("baseline_plan_id must refer to a candidate plan")
        return self


class PedestrianScenario(DomainModel):
    scenario_id: StableId
    data_kind: DataKind
    timezone: NonBlank
    origin: Coordinate
    destination: Coordinate
    candidate_routes: tuple[RoutePlan, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_routes(self) -> PedestrianScenario:
        route_ids = [route.id for route in self.candidate_routes]
        if len(route_ids) != len(set(route_ids)):
            raise ValueError("pedestrian route IDs must be unique")
        return self


class ConstructionScenario(DomainModel):
    scenario_id: StableId
    data_kind: DataKind
    timezone: NonBlank
    original_schedule_id: StableId
    optimized_schedule_id: StableId
    tasks: tuple[ConstructionTask, ...] = Field(min_length=1)
    expected_conflict_task_ids: tuple[StableId, ...]
    optimized_schedule: tuple[ConstructionScheduleEntry, ...]

    @model_validator(mode="after")
    def validate_tasks(self) -> ConstructionScenario:
        task_ids = [task.id for task in self.tasks]
        schedule_ids = [entry.task_id for entry in self.optimized_schedule]
        if len(task_ids) != len(set(task_ids)):
            raise ValueError("construction task IDs must be unique")
        if len(schedule_ids) != len(set(schedule_ids)):
            raise ValueError("optimized schedule task IDs must be unique")
        return self
