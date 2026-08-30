"""Deterministic HF-08 delivery orchestration, state, and replan detection.

This module deliberately stops at an immutable decision context. HF-12 owns
agent/policy validation and HF-13 may apply an accepted decision to state.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from time import monotonic

from pydantic import BaseModel, ConfigDict, Field

from src.config import ThermalRiskSettings
from src.domain.enums import ActionType, DataFreshness, RouteMode
from src.domain.models import (
    Coordinate,
    DeliveryPlan,
    DeliveryScenario,
    RoutePlan,
    ThermalSnapshot,
    TimeInterval,
)
from src.engines.delivery_optimizer import DeliveryCandidateComparison, DeliveryOptimizationResult
from src.engines.models import RouteExposureResult, ScoreStatus
from src.engines.route_exposure import RouteExposureEngine
from src.observability import log_audit_event
from src.providers.routing.base import RoutingProvider
from src.providers.status import (
    ProviderError,
    ProviderOutcome,
    ProviderResource,
    ProviderResult,
    ProviderStatus,
)
from src.providers.thermal.base import ThermalProvider
from src.services.delivery_optimization_service import DeliveryOptimizationService


class DeliveryWorkflowError(ValueError):
    """Safe error raised when a delivery workflow context is inconsistent."""


@dataclass(frozen=True, slots=True)
class _ProviderCacheEntry:
    result: object
    expires_at: float | None = None


class DeliveryWorkflowSession:
    """Caller-owned bounded cache for exactly one browser/session workflow."""

    def __init__(self, max_cache_entries: int = 32) -> None:
        if max_cache_entries < 1:
            raise ValueError("max_cache_entries must be positive")
        self._max_cache_entries = max_cache_entries
        self._scores: OrderedDict[tuple[str, str, str, str, str], RouteExposureResult] = (
            OrderedDict()
        )
        self._provider_results: OrderedDict[tuple[object, ...], _ProviderCacheEntry] = OrderedDict()

    def get(self, key: tuple[str, str, str, str, str]) -> RouteExposureResult | None:
        result = self._scores.get(key)
        if result is not None:
            self._scores.move_to_end(key)
        return result

    def put(self, key: tuple[str, str, str, str, str], result: RouteExposureResult) -> None:
        self._scores[key] = result
        self._scores.move_to_end(key)
        while len(self._scores) > self._max_cache_entries:
            self._scores.popitem(last=False)

    def get_provider(self, key: tuple[object, ...]) -> object | None:
        entry = self._provider_results.get(key)
        if entry is None:
            return None
        if entry.expires_at is not None and monotonic() >= entry.expires_at:
            del self._provider_results[key]
            return None
        self._provider_results.move_to_end(key)
        return entry.result

    def put_provider(
        self, key: tuple[object, ...], result: object, ttl_seconds: int | None = None
    ) -> None:
        self._provider_results[key] = _ProviderCacheEntry(
            result=result,
            expires_at=monotonic() + ttl_seconds if ttl_seconds is not None else None,
        )
        self._provider_results.move_to_end(key)
        while len(self._provider_results) > self._max_cache_entries:
            self._provider_results.popitem(last=False)


class ReplanStatus(StrEnum):
    INITIAL_EVALUATION = "initial_evaluation"
    NO_REPLAN_REQUIRED = "no_replan_required"
    PENDING_REPLAN_DECISION = "pending_replan_decision"
    INSUFFICIENT_THERMAL_DATA = "insufficient_thermal_data"


class ComparisonDataStatus(StrEnum):
    """Whether active comparison metrics were scored for the active snapshot."""

    SCORED = "scored"
    CARRIED_FORWARD = "carried_forward"


class OperationalEvent(BaseModel):
    """Safe, high-level event suitable for later UI/audit presentation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    timestamp: datetime
    correlation_id: str
    scenario_id: str
    snapshot_id: str
    stage: str
    status: str
    summary: str


class ProviderStatusRecord(BaseModel):
    """Serializable, redacted provider status retained with a workflow result."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    resource: str
    outcome: str
    summary: str
    attempts: int = Field(ge=1)
    elapsed_ms: int = Field(ge=0)
    fallback_reason: str | None = None

    @classmethod
    def from_status(cls, status: ProviderStatus) -> ProviderStatusRecord:
        return cls(
            provider=status.provider,
            resource=status.resource.value,
            outcome=status.outcome.value,
            summary=status.summary,
            attempts=status.attempts,
            elapsed_ms=status.elapsed_ms,
            fallback_reason=status.fallback_reason,
        )


class MaterialThermalChange(BaseModel):
    """Deterministic maximum segment-risk delta across the bounded candidate set."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    previous_snapshot_id: str
    current_snapshot_id: str
    active_plan_id: str
    threshold: float = Field(gt=0, le=1)
    maximum_absolute_risk_delta: float | None = Field(default=None, ge=0, le=1)
    affected_segment_ids: tuple[str, ...] = ()
    status: ReplanStatus

    @property
    def requires_replan(self) -> bool:
        return self.status is ReplanStatus.PENDING_REPLAN_DECISION


class DeliveryWorkflowState(BaseModel):
    """Session-local state; no workflow data is persisted outside the caller."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    scenario_id: str
    active_plan_id: str
    active_snapshot: ThermalSnapshot
    configuration_version: str
    candidate_context_id: str
    active_comparisons: tuple[DeliveryCandidateComparison, ...] = ()
    previous_comparisons: tuple[DeliveryCandidateComparison, ...] = ()
    comparison_data_status: ComparisonDataStatus = ComparisonDataStatus.SCORED
    applied_decision_ids: tuple[str, ...] = ()


class AuthorizedPlanApplication(BaseModel):
    """Minimal HF-12/HF-13 authorization handoff; policy owns how it is created."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    decision_id: str
    accepted: bool
    action: ActionType
    input_snapshot_id: str
    candidate_context_id: str
    selected_plan_id: str | None = None


class PlanApplicationResult(BaseModel):
    """Result of applying a current, accepted policy decision to session state."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: DeliveryWorkflowState
    applied: bool
    events: tuple[OperationalEvent, ...] = ()


class DeliveryDecisionContext(BaseModel):
    """Validated optimizer output safe to hand to a later agent/policy adapter."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    input_snapshot_id: str | None
    configuration_version: str
    baseline_plan_id: str
    reference_plan_id: str
    recommended_plan_id: str | None
    keep_current: bool
    eligible_comparisons: tuple[DeliveryCandidateComparison, ...]
    comparisons: tuple[DeliveryCandidateComparison, ...] = ()
    candidate_context_id: str | None = None


class DeliveryWorkflowResult(BaseModel):
    """Immutable HF-08 result before any agent decision or plan application."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: DeliveryWorkflowState
    decision_context: DeliveryDecisionContext | None = None
    replan_status: ReplanStatus
    material_change: MaterialThermalChange | None = None
    provider_statuses: tuple[ProviderStatusRecord, ...] = ()
    # Retain the exact validated geometry that was used for scoring.  Provider
    # orchestration may replace fixture routes before this immutable result is
    # produced, so consumers must not reload the fixture to render the route.
    delivery_scenario: DeliveryScenario | None = None
    events: tuple[OperationalEvent, ...]


class DeliveryService:
    """Coordinate HF-05–HF-07 without importing UI, CrewAI, or policy code."""

    def __init__(
        self,
        optimization_service: DeliveryOptimizationService,
        exposure_engine: RouteExposureEngine | None = None,
        thermal_settings: ThermalRiskSettings | None = None,
        thermal_provider: ThermalProvider | None = None,
        routing_provider: RoutingProvider | None = None,
        session_cache_size: int = 32,
        live_provider_cache_ttl_seconds: int = 300,
    ) -> None:
        self._optimization_service = optimization_service
        self._exposure_engine = exposure_engine
        self._thermal_settings = thermal_settings
        self._thermal_provider = thermal_provider
        self._routing_provider = routing_provider
        self._session_cache_size = session_cache_size
        if live_provider_cache_ttl_seconds < 1:
            raise ValueError("live_provider_cache_ttl_seconds must be positive")
        self._live_provider_cache_ttl_seconds = live_provider_cache_ttl_seconds

    def new_session(self) -> DeliveryWorkflowSession:
        """Create a caller-owned cache that must not be shared between browser sessions."""
        return DeliveryWorkflowSession(self._session_cache_size)

    def plan(
        self,
        exposures_by_plan_id: Mapping[str, RouteExposureResult],
        active_plan_id: str | None = None,
    ) -> DeliveryDecisionContext:
        """Maintain the original HF-07 handoff for precomputed exposure callers."""
        _, optimization = self._optimization_service.optimize(exposures_by_plan_id, active_plan_id)
        return self._decision_context(optimization)

    def run_initial(
        self, snapshot: ThermalSnapshot, session: DeliveryWorkflowSession | None = None
    ) -> DeliveryWorkflowResult:
        """Score a supplied, already-normalized snapshot for deterministic callers."""
        return self._run_initial(snapshot, (), session or self.new_session())

    async def run_initial_from_providers(
        self, session: DeliveryWorkflowSession | None = None
    ) -> DeliveryWorkflowResult:
        """Retrieve thermal/route data through ports and retain their safe statuses."""
        if self._thermal_provider is None or self._routing_provider is None:
            raise DeliveryWorkflowError("delivery_provider_orchestration_not_configured")
        workflow_session = session or self.new_session()
        scenario = self._optimization_service.load_scenario()
        coordinates, interval = self._thermal_request_inputs(scenario.candidate_plans)
        thermal_result = await self._get_thermal_with_fallback(
            coordinates,
            interval,
            "delivery_thermal_initial",
            scenario.scenario_id,
            workflow_session,
        )
        snapshot = self._for_delivery_scenario(thermal_result.value, scenario.scenario_id)
        route_results = await self._get_routes_with_fallback(scenario, workflow_session)
        routed_scenario = self._with_provider_routes(scenario, route_results)
        return self._run_initial(
            snapshot,
            (ProviderStatusRecord.from_status(thermal_result.status),)
            + tuple(ProviderStatusRecord.from_status(result.status) for result in route_results),
            workflow_session,
            routed_scenario,
        )

    def _run_initial(
        self,
        snapshot: ThermalSnapshot,
        provider_statuses: tuple[ProviderStatusRecord, ...],
        session: DeliveryWorkflowSession,
        scenario=None,
    ) -> DeliveryWorkflowResult:
        """Score the approved fixture and create a pending initial decision context."""
        scenario = scenario or self._optimization_service.load_scenario()
        self._validate_snapshot_scenario(snapshot, scenario.scenario_id)
        exposures = self._score_scenario(snapshot, session, scenario=scenario)
        _, optimization = self._optimization_service.optimize_scenario(
            scenario, exposures, scenario.baseline_plan_id
        )
        context_id = self._context_id(
            scenario.scenario_id, snapshot.id, optimization.configuration_version
        )
        state = DeliveryWorkflowState(
            scenario_id=scenario.scenario_id,
            active_plan_id=scenario.baseline_plan_id,
            active_snapshot=snapshot,
            configuration_version=optimization.configuration_version,
            candidate_context_id=context_id,
            active_comparisons=optimization.comparisons,
        )
        events = tuple(
            self._provider_event(snapshot, scenario.scenario_id, context_id, status)
            for status in provider_statuses
        ) + (
            self._event(
                snapshot,
                scenario.scenario_id,
                context_id,
                "scenario",
                "validated",
                "Delivery scenario validated.",
            ),
            self._event(
                snapshot,
                scenario.scenario_id,
                context_id,
                "scoring",
                "completed",
                "Delivery candidates scored against the thermal snapshot.",
            ),
            self._event(
                snapshot,
                scenario.scenario_id,
                context_id,
                "optimization",
                "pending_decision",
                self._optimization_summary(optimization),
            ),
        )
        self._audit_workflow(
            provider_statuses,
            scenario.scenario_id,
            snapshot.id,
            context_id,
            optimization,
        )
        return DeliveryWorkflowResult(
            state=state,
            decision_context=self._decision_context(optimization, context_id),
            replan_status=ReplanStatus.INITIAL_EVALUATION,
            provider_statuses=provider_statuses,
            delivery_scenario=scenario,
            events=events,
        )

    def evaluate_thermal_change(
        self,
        state: DeliveryWorkflowState,
        snapshot: ThermalSnapshot,
        session: DeliveryWorkflowSession | None = None,
        scenario=None,
    ) -> DeliveryWorkflowResult:
        """Detect a material change, then re-score only when the threshold is crossed."""
        workflow_session = session or self.new_session()
        scenario = scenario or self._optimization_service.load_scenario()
        if state.scenario_id != scenario.scenario_id:
            raise DeliveryWorkflowError("unknown_or_mismatched_delivery_scenario")
        self._validate_snapshot_scenario(snapshot, state.scenario_id)
        if state.configuration_version != self._configuration_version:
            raise DeliveryWorkflowError("stale_configuration_context")
        active_plan = next(
            (plan for plan in scenario.candidate_plans if plan.id == state.active_plan_id), None
        )
        if active_plan is None:
            raise DeliveryWorkflowError("unknown_active_delivery_plan")
        relevant_plan_ids = (
            tuple(plan.id for plan in scenario.candidate_plans)
            if snapshot.freshness is DataFreshness.LIVE and not snapshot.affected_candidate_ids
            else tuple(sorted({state.active_plan_id, *snapshot.affected_candidate_ids}))
        )
        previous_exposures = self._score_scenario(
            state.active_snapshot, workflow_session, relevant_plan_ids, scenario
        )
        current_exposures = self._score_scenario(
            snapshot, workflow_session, relevant_plan_ids, scenario
        )
        change = self._material_change(previous_exposures, current_exposures, state.active_plan_id)
        base_events = (
            self._event(
                snapshot,
                state.scenario_id,
                state.candidate_context_id,
                "thermal_change",
                change.status.value,
                self._change_summary(change),
            ),
        )
        if change.status is ReplanStatus.INSUFFICIENT_THERMAL_DATA:
            return DeliveryWorkflowResult(
                state=state,
                replan_status=change.status,
                material_change=change,
                delivery_scenario=scenario,
                events=base_events,
            )
        if not change.requires_replan:
            current_context_id = self._context_id(
                state.scenario_id, snapshot.id, state.configuration_version
            )
            current_state = state.model_copy(
                update={
                    "active_snapshot": snapshot,
                    "candidate_context_id": current_context_id,
                    "previous_comparisons": state.active_comparisons,
                    # Do not relabel prior metrics as newly scored. The status
                    # lets presentation distinguish them from the new snapshot.
                    "active_comparisons": state.active_comparisons,
                    "comparison_data_status": ComparisonDataStatus.CARRIED_FORWARD,
                }
            )
            return DeliveryWorkflowResult(
                state=current_state,
                replan_status=ReplanStatus.NO_REPLAN_REQUIRED,
                material_change=change,
                delivery_scenario=scenario,
                events=base_events,
            )

        current_exposures = self._score_scenario(snapshot, workflow_session, scenario=scenario)
        _, optimization = self._optimization_service.optimize_scenario(
            scenario, current_exposures, state.active_plan_id
        )
        context_id = self._context_id(
            state.scenario_id, snapshot.id, optimization.configuration_version
        )
        new_state = state.model_copy(
            update={
                "active_snapshot": snapshot,
                "candidate_context_id": context_id,
                "configuration_version": optimization.configuration_version,
                "previous_comparisons": state.active_comparisons,
                "active_comparisons": optimization.comparisons,
                "comparison_data_status": ComparisonDataStatus.SCORED,
            }
        )
        events = base_events + (
            self._event(
                snapshot,
                state.scenario_id,
                context_id,
                "scoring",
                "completed",
                "Delivery candidates re-scored after a material thermal change.",
            ),
            self._event(
                snapshot,
                state.scenario_id,
                context_id,
                "optimization",
                "pending_decision",
                self._optimization_summary(optimization),
            ),
        )
        return DeliveryWorkflowResult(
            state=new_state,
            decision_context=self._decision_context(optimization, context_id),
            replan_status=ReplanStatus.PENDING_REPLAN_DECISION,
            material_change=change,
            delivery_scenario=scenario,
            events=events,
        )

    def apply_authorized_plan(
        self,
        state: DeliveryWorkflowState,
        context: DeliveryDecisionContext,
        authorization: AuthorizedPlanApplication,
    ) -> PlanApplicationResult:
        """Apply only a current accepted selection; duplicate decisions are no-ops."""
        if not authorization.accepted:
            raise DeliveryWorkflowError("delivery_plan_application_not_authorized")
        if (
            authorization.input_snapshot_id != state.active_snapshot.id
            or authorization.candidate_context_id != state.candidate_context_id
            or context.input_snapshot_id != state.active_snapshot.id
            or context.candidate_context_id != state.candidate_context_id
        ):
            raise DeliveryWorkflowError("stale_delivery_decision_context")
        if authorization.decision_id in state.applied_decision_ids:
            return PlanApplicationResult(state=state, applied=False)
        if authorization.action not in {
            ActionType.REPLAN_DELIVERIES,
            ActionType.KEEP_CURRENT_PLAN,
            ActionType.NO_ACTION,
        }:
            raise DeliveryWorkflowError("unsupported_delivery_application_action")
        selected_plan_id = authorization.selected_plan_id or state.active_plan_id
        selectable_ids = {comparison.plan_id for comparison in context.eligible_comparisons}
        if authorization.action is ActionType.REPLAN_DELIVERIES and (
            authorization.selected_plan_id is None or selected_plan_id not in selectable_ids
        ):
            raise DeliveryWorkflowError("unauthorized_or_ineligible_delivery_plan")
        if authorization.action in {ActionType.KEEP_CURRENT_PLAN, ActionType.NO_ACTION} and (
            authorization.selected_plan_id not in {None, state.active_plan_id}
        ):
            raise DeliveryWorkflowError("delivery_no_action_must_keep_active_plan")
        if selected_plan_id not in selectable_ids:
            raise DeliveryWorkflowError("active_delivery_plan_is_not_eligible")
        applied_state = state.model_copy(
            update={
                "active_plan_id": selected_plan_id,
                "applied_decision_ids": (*state.applied_decision_ids, authorization.decision_id),
            }
        )
        event = self._event(
            state.active_snapshot,
            state.scenario_id,
            state.candidate_context_id,
            "plan_application",
            "applied" if authorization.action is ActionType.REPLAN_DELIVERIES else "no_action",
            (
                f"Authorized delivery plan applied: {selected_plan_id}."
                if authorization.action is ActionType.REPLAN_DELIVERIES
                else "Authorized decision kept the current delivery plan."
            ),
        )
        return PlanApplicationResult(state=applied_state, applied=True, events=(event,))

    async def evaluate_thermal_change_from_providers(
        self,
        state: DeliveryWorkflowState,
        fallback_snapshot_id: str = "delivery_thermal_changed",
        session: DeliveryWorkflowSession | None = None,
    ) -> DeliveryWorkflowResult:
        """Retrieve a new thermal observation and re-evaluate through provider ports."""
        if self._thermal_provider is None or self._routing_provider is None:
            raise DeliveryWorkflowError("delivery_provider_orchestration_not_configured")
        workflow_session = session or self.new_session()
        scenario = self._optimization_service.load_scenario()
        if state.scenario_id != scenario.scenario_id:
            raise DeliveryWorkflowError("unknown_or_mismatched_delivery_scenario")
        coordinates, interval = self._thermal_request_inputs(scenario.candidate_plans)
        thermal_result = await self._get_thermal_with_fallback(
            coordinates,
            interval,
            fallback_snapshot_id,
            scenario.scenario_id,
            workflow_session,
        )
        snapshot = self._for_delivery_scenario(thermal_result.value, scenario.scenario_id)
        route_results = await self._get_routes_with_fallback(scenario, workflow_session)
        routed_scenario = self._with_provider_routes(scenario, route_results)
        result = self.evaluate_thermal_change(
            state, snapshot, workflow_session, scenario=routed_scenario
        )
        statuses = (ProviderStatusRecord.from_status(thermal_result.status),) + tuple(
            ProviderStatusRecord.from_status(item.status) for item in route_results
        )
        provider_events = tuple(
            self._provider_event(
                snapshot, state.scenario_id, result.state.candidate_context_id, item
            )
            for item in statuses
        )
        return result.model_copy(
            update={"provider_statuses": statuses, "events": provider_events + result.events}
        )

    @property
    def _configuration_version(self) -> str:
        if self._thermal_settings is None:
            raise DeliveryWorkflowError("thermal_change_detector_not_configured")
        return self._optimization_service.configuration_version

    def _score_scenario(
        self,
        snapshot: ThermalSnapshot,
        session: DeliveryWorkflowSession,
        plan_ids: tuple[str, ...] | None = None,
        scenario=None,
    ) -> dict[str, RouteExposureResult]:
        scenario = scenario or self._optimization_service.load_scenario()
        requested = set(plan_ids) if plan_ids is not None else None
        return {
            plan.id: self._score_route(plan.route, snapshot, session, scenario.scenario_id)
            for plan in scenario.candidate_plans
            if requested is None or plan.id in requested
        }

    def _score_route(
        self,
        route: RoutePlan,
        snapshot: ThermalSnapshot,
        session: DeliveryWorkflowSession,
        scenario_id: str,
    ) -> RouteExposureResult:
        if self._exposure_engine is None:
            raise DeliveryWorkflowError("route_exposure_engine_not_configured")
        key = (scenario_id, route.id, snapshot.id, snapshot.source, self._configuration_version)
        cached = session.get(key)
        if cached is not None:
            return cached
        result = self._exposure_engine.score_route(route, snapshot)
        session.put(key, result)
        return result

    def _material_change(
        self,
        previous_by_plan_id: Mapping[str, RouteExposureResult],
        current_by_plan_id: Mapping[str, RouteExposureResult],
        active_plan_id: str,
    ) -> MaterialThermalChange:
        if self._thermal_settings is None:
            raise DeliveryWorkflowError("thermal_change_detector_not_configured")
        previous = previous_by_plan_id.get(active_plan_id)
        current = current_by_plan_id.get(active_plan_id)
        if previous is None or current is None:
            raise DeliveryWorkflowError("active_plan_exposure_missing")
        if set(previous_by_plan_id) != set(current_by_plan_id):
            return self._insufficient_change(previous, current, active_plan_id)
        all_pairs = tuple(
            (plan_id, previous_by_plan_id[plan_id], current_by_plan_id[plan_id])
            for plan_id in sorted(set(previous_by_plan_id) & set(current_by_plan_id))
        )
        if any(
            old.status is not ScoreStatus.SCORED or new.status is not ScoreStatus.SCORED
            for _, old, new in all_pairs
        ):
            return self._insufficient_change(previous, current, active_plan_id)
        if any(len(old.segments) != len(new.segments) for _, old, new in all_pairs):
            return self._insufficient_change(previous, current, active_plan_id)
        deltas = tuple(
            (
                f"{plan_id}:{old.segment_id}",
                abs(old.risk.normalized_risk - new.risk.normalized_risk),
            )
            for plan_id, old_result, new_result in all_pairs
            for old, new in zip(old_result.segments, new_result.segments, strict=True)
            if old.risk is not None and new.risk is not None and old.segment_id == new.segment_id
        )
        expected_segments = sum(len(result.segments) for _, result, _ in all_pairs)
        if len(deltas) != expected_segments:
            return self._insufficient_change(previous, current, active_plan_id)
        maximum = max(delta for _, delta in deltas)
        threshold = self._thermal_settings.thermal_change_threshold
        affected = tuple(segment_id for segment_id, delta in deltas if delta >= threshold)
        return MaterialThermalChange(
            previous_snapshot_id=previous.snapshot_id,
            current_snapshot_id=current.snapshot_id,
            active_plan_id=active_plan_id,
            threshold=threshold,
            maximum_absolute_risk_delta=maximum,
            affected_segment_ids=affected,
            status=ReplanStatus.PENDING_REPLAN_DECISION
            if affected
            else ReplanStatus.NO_REPLAN_REQUIRED,
        )

    def _insufficient_change(
        self,
        previous: RouteExposureResult,
        current: RouteExposureResult,
        active_plan_id: str,
    ) -> MaterialThermalChange:
        assert self._thermal_settings is not None
        return MaterialThermalChange(
            previous_snapshot_id=previous.snapshot_id,
            current_snapshot_id=current.snapshot_id,
            active_plan_id=active_plan_id,
            threshold=self._thermal_settings.thermal_change_threshold,
            status=ReplanStatus.INSUFFICIENT_THERMAL_DATA,
        )

    async def _get_thermal_with_fallback(
        self,
        coordinates: list[Coordinate],
        interval: TimeInterval,
        fallback_snapshot_id: str,
        scenario_id: str,
        session: DeliveryWorkflowSession,
    ) -> ProviderResult[ThermalSnapshot]:
        assert self._thermal_provider is not None
        key = (
            "thermal",
            self._provider_identity(self._thermal_provider),
            scenario_id,
            tuple((point.latitude, point.longitude) for point in coordinates),
            self._time_bucket(interval),
            interval.start.isoformat(),
            interval.end.isoformat(),
            fallback_snapshot_id,
            self._configuration_version,
        )
        cached = session.get_provider(key)
        if isinstance(cached, ProviderResult):
            return self._cached_provider_result(cached)
        try:
            selector = getattr(self._thermal_provider, "get_snapshot", None)
            result = (
                await selector(fallback_snapshot_id)
                if callable(selector) and fallback_snapshot_id != "delivery_thermal_initial"
                else await self._thermal_provider.get_conditions(coordinates, interval)
            )
            if not isinstance(result, ProviderResult) or not isinstance(
                result.value, ThermalSnapshot
            ):
                raise DeliveryWorkflowError("thermal_provider_returned_invalid_snapshot")
            if result.status.resource is not ProviderResource.THERMAL:
                raise DeliveryWorkflowError("thermal_provider_returned_wrong_resource")
        except Exception as exc:
            try:
                snapshot = self._optimization_service.load_thermal_snapshot(fallback_snapshot_id)
            except Exception as fallback_exc:
                raise DeliveryWorkflowError(
                    "thermal_provider_and_fixture_fallback_unavailable"
                ) from fallback_exc
            result = ProviderResult(
                snapshot,
                self._fallback_status(ProviderResource.THERMAL, exc),
            )
        session.put_provider(
            key,
            result,
            self._live_provider_cache_ttl_seconds
            if result.status.outcome is ProviderOutcome.LIVE
            else None,
        )
        return result

    async def _get_routes_with_fallback(
        self, scenario, session: DeliveryWorkflowSession
    ) -> tuple[ProviderResult[list[RoutePlan]], ...]:
        assert self._routing_provider is not None
        results: list[ProviderResult[list[RoutePlan]]] = []
        _, interval = self._thermal_request_inputs(scenario.candidate_plans)
        for plan in scenario.candidate_plans:
            key = (
                "routing",
                self._provider_identity(self._routing_provider),
                scenario.scenario_id,
                plan.id,
                tuple(
                    (
                        segment.start.latitude,
                        segment.start.longitude,
                        segment.end.latitude,
                        segment.end.longitude,
                    )
                    for segment in plan.route.segments
                ),
                tuple(
                    (segment.end.latitude, segment.end.longitude)
                    for segment in plan.route.segments[:-1]
                ),
                self._time_bucket(interval),
                self._configuration_version,
            )
            cached = session.get_provider(key)
            if isinstance(cached, ProviderResult):
                results.append(self._cached_provider_result(cached))
                continue
            try:
                result = await self._routing_provider.get_routes(
                    plan.route.segments[0].start,
                    plan.route.segments[-1].end,
                    RouteMode.DELIVERY,
                    1,
                    [segment.end for segment in plan.route.segments[:-1]],
                )
                if not result.value:
                    raise DeliveryWorkflowError("routing_provider_returned_no_delivery_route")
                self._validate_provider_route(plan, result.value[0])
            except Exception as exc:
                result = ProviderResult(
                    [plan.route], self._fallback_status(ProviderResource.ROUTING, exc)
                )
            session.put_provider(key, result)
            results.append(result)
        return tuple(results)

    @staticmethod
    def _for_delivery_scenario(snapshot: ThermalSnapshot, scenario_id: str) -> ThermalSnapshot:
        """Provider snapshots are operational observations, not fixture identities."""
        if not isinstance(snapshot, ThermalSnapshot):
            raise DeliveryWorkflowError("thermal_provider_returned_invalid_snapshot")
        return snapshot.model_copy(update={"scenario_id": scenario_id})

    @staticmethod
    def _provider_identity(provider: object) -> str:
        """Session-local, non-secret cache namespace for a provider instance."""
        declared_name = getattr(provider, "provider_name", None)
        instance_id = f"{id(provider):x}"
        if isinstance(declared_name, str) and declared_name.strip():
            return f"{declared_name}:{instance_id}"
        provider_type = type(provider)
        return f"{provider_type.__module__}.{provider_type.__qualname__}:{instance_id}"

    @staticmethod
    def _time_bucket(interval: TimeInterval) -> str:
        return interval.start.replace(minute=0, second=0, microsecond=0).isoformat()

    @staticmethod
    def _cached_provider_result(result: ProviderResult[object]) -> ProviderResult[object]:
        resource_summary = (
            "Cached thermal data"
            if result.status.resource is ProviderResource.THERMAL
            else "Cached route geometry"
        )
        return ProviderResult(
            result.value,
            ProviderStatus(
                provider=result.status.provider,
                resource=result.status.resource,
                outcome=ProviderOutcome.CACHED,
                summary=resource_summary,
                attempts=result.status.attempts,
                elapsed_ms=result.status.elapsed_ms,
            ),
        )

    @staticmethod
    def _with_provider_routes(scenario, route_results: tuple[ProviderResult[list[RoutePlan]], ...]):
        if len(route_results) != len(scenario.candidate_plans):
            raise DeliveryWorkflowError("routing_provider_candidate_count_mismatch")
        candidate_plans = tuple(
            plan.model_copy(update={"route": result.value[0].model_copy(update={"id": plan.id})})
            for plan, result in zip(scenario.candidate_plans, route_results, strict=True)
        )
        return scenario.model_copy(update={"candidate_plans": candidate_plans})

    @staticmethod
    def _validate_provider_route(plan: DeliveryPlan, route: RoutePlan) -> None:
        """Ensure provider geometry still represents this fixture plan's stop order."""
        if route.mode is not RouteMode.DELIVERY:
            raise DeliveryWorkflowError("routing_provider_returned_wrong_mode")
        if len(route.segments) != len(plan.ordered_stop_ids):
            raise DeliveryWorkflowError("routing_provider_stop_count_mismatch")
        expected_endpoints = tuple(stop_id for stop_id in plan.ordered_stop_ids)
        # HF-06 validates the named stop relationships. This boundary additionally
        # requires every provider segment to preserve the requested geometry order.
        if route.segments[0].start != plan.route.segments[0].start:
            raise DeliveryWorkflowError("routing_provider_depot_mismatch")
        if any(
            provider_segment.end != fixture_segment.end
            for provider_segment, fixture_segment in zip(
                route.segments, plan.route.segments, strict=True
            )
        ):
            raise DeliveryWorkflowError(
                f"routing_provider_stop_order_mismatch:{'_'.join(expected_endpoints)}"
            )

    @staticmethod
    def _fallback_status(resource: ProviderResource, exc: Exception) -> ProviderStatus:
        reason = exc.reason if isinstance(exc, ProviderError) else "provider_unexpected_error"
        return ProviderStatus(
            provider=f"fixture_{resource.value}_fallback",
            resource=resource,
            outcome=ProviderOutcome.FALLBACK_SIMULATED,
            summary=(
                "Simulated thermal data"
                if resource is ProviderResource.THERMAL
                else "Demo route geometry"
            ),
            attempts=1,
            elapsed_ms=0,
            fallback_reason=reason,
        )

    @staticmethod
    def _thermal_request_inputs(
        plans: tuple[DeliveryPlan, ...],
    ) -> tuple[list[Coordinate], TimeInterval]:
        segments = tuple(segment for plan in plans for segment in plan.route.segments)
        coordinates = list(
            {
                (point.latitude, point.longitude): point
                for segment in segments
                for point in (segment.start, segment.end)
            }.values()
        )
        return coordinates, TimeInterval(
            start=min(segment.estimated_start for segment in segments),
            end=max(segment.estimated_end for segment in segments),
        )

    @staticmethod
    def _decision_context(
        optimization: DeliveryOptimizationResult, context_id: str | None = None
    ) -> DeliveryDecisionContext:
        return DeliveryDecisionContext(
            input_snapshot_id=optimization.input_snapshot_id,
            configuration_version=optimization.configuration_version,
            baseline_plan_id=optimization.baseline_plan_id,
            reference_plan_id=optimization.reference_plan_id,
            recommended_plan_id=optimization.recommended_plan_id,
            keep_current=optimization.keep_current,
            eligible_comparisons=tuple(item for item in optimization.comparisons if item.eligible),
            comparisons=optimization.comparisons,
            candidate_context_id=context_id,
        )

    @staticmethod
    def _validate_snapshot_scenario(snapshot: ThermalSnapshot, scenario_id: str) -> None:
        if snapshot.scenario_id != scenario_id:
            raise DeliveryWorkflowError("thermal_snapshot_not_declared_for_delivery_scenario")

    @staticmethod
    def _context_id(scenario_id: str, snapshot_id: str, configuration_version: str) -> str:
        return f"{scenario_id}_{snapshot_id}_{configuration_version.replace('.', '_')}"

    @staticmethod
    def _event(
        snapshot: ThermalSnapshot,
        scenario_id: str,
        correlation_id: str,
        stage: str,
        status: str,
        summary: str,
    ) -> OperationalEvent:
        return OperationalEvent(
            timestamp=snapshot.retrieved_at,
            correlation_id=correlation_id,
            scenario_id=scenario_id,
            snapshot_id=snapshot.id,
            stage=stage,
            status=status,
            summary=summary,
        )

    @classmethod
    def _provider_event(
        cls,
        snapshot: ThermalSnapshot,
        scenario_id: str,
        correlation_id: str,
        provider_status: ProviderStatusRecord,
    ) -> OperationalEvent:
        summary = provider_status.summary
        if provider_status.fallback_reason:
            summary = f"{summary} (fallback: {provider_status.fallback_reason})."
        return cls._event(
            snapshot,
            scenario_id,
            correlation_id,
            f"{provider_status.resource}_provider",
            provider_status.outcome,
            summary,
        )

    @staticmethod
    def _optimization_summary(optimization: DeliveryOptimizationResult) -> str:
        eligible_count = sum(item.eligible for item in optimization.comparisons)
        return f"{len(optimization.comparisons)} candidates evaluated; {eligible_count} eligible."

    @staticmethod
    def _audit_workflow(
        provider_statuses: tuple[ProviderStatusRecord, ...],
        scenario_id: str,
        snapshot_id: str,
        correlation_id: str,
        optimization: DeliveryOptimizationResult,
    ) -> None:
        for status in provider_statuses:
            log_audit_event(
                "provider_result",
                correlation_id=correlation_id,
                scenario_id=scenario_id,
                snapshot_id=snapshot_id,
                resource=status.resource,
                outcome=status.outcome,
                attempts=status.attempts,
                elapsed_ms=status.elapsed_ms,
                fallback=status.fallback_reason is not None,
            )
        log_audit_event(
            "optimization",
            correlation_id=correlation_id,
            scenario_id=scenario_id,
            snapshot_id=snapshot_id,
            configuration_version=optimization.configuration_version,
            candidate_count=len(optimization.comparisons),
            eligible_count=sum(item.eligible for item in optimization.comparisons),
        )

    @staticmethod
    def _change_summary(change: MaterialThermalChange) -> str:
        if change.maximum_absolute_risk_delta is None:
            return "Thermal change could not be evaluated because a relevant segment is unscored."
        return (
            "Maximum route-relevant relative-risk change: "
            f"{change.maximum_absolute_risk_delta:.3f}; threshold: {change.threshold:.3f}."
        )
