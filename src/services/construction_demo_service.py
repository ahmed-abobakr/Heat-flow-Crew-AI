"""HF-14 construction-demo orchestration over the fixed scenario (ADR-018).

Isolated, demo-only service: it loads the committed construction scenario and
thermal forecast, runs the deterministic scheduler, and returns an immutable
decision context plus session state. It never imports UI, CrewAI, or provider
code and changes nothing unless an authorized schedule application is applied.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from src.domain.enums import ActionType
from src.domain.models import ConstructionScenario, ThermalSnapshot
from src.domain.scenario_repository import ScenarioRepository
from src.engines.construction_scheduler_demo import (
    ConstructionScheduleComparison,
    ConstructionScheduler,
    ConstructionSchedulingResult,
)

_CONSTRUCTION_FORECAST_SNAPSHOT_ID = "construction_thermal_forecast"


class ConstructionOperationalEvent(BaseModel):
    """Safe, high-level lifecycle event suitable for UI/audit presentation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    timestamp: datetime
    correlation_id: str
    scenario_id: str
    snapshot_id: str
    stage: str
    status: str
    summary: str


class ConstructionWorkflowState(BaseModel):
    """Session-local state; no construction data is persisted outside the caller."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    scenario_id: str
    active_schedule_id: str
    active_snapshot_id: str
    active_snapshot_retrieved_at: datetime | None = None
    candidate_context_id: str
    active_comparisons: tuple[ConstructionScheduleComparison, ...] = ()
    applied_decision_ids: tuple[str, ...] = ()


class ConstructionDecisionContext(BaseModel):
    """Validated scheduler output safe to hand to the agent/policy adapter."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    input_snapshot_id: str | None
    configuration_version: str
    original_schedule_id: str
    alternative_schedule_id: str
    recommended_schedule_id: str | None
    keep_current: bool
    eligible_comparisons: tuple[ConstructionScheduleComparison, ...]
    comparisons: tuple[ConstructionScheduleComparison, ...] = ()
    candidate_context_id: str | None = None


class AuthorizedScheduleApplication(BaseModel):
    """Minimal decision-executor handoff; policy owns how it is created."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    decision_id: str
    accepted: bool
    action: ActionType
    input_snapshot_id: str
    candidate_context_id: str
    selected_schedule_id: str | None = None


class ScheduleApplicationResult(BaseModel):
    """Result of applying a current, accepted policy decision to session state."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: ConstructionWorkflowState
    applied: bool
    events: tuple[ConstructionOperationalEvent, ...] = ()


class ConstructionWorkflowResult(BaseModel):
    """Immutable demo result before any agent decision or schedule application."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: ConstructionWorkflowState
    scenario: ConstructionScenario
    thermal_snapshot: ThermalSnapshot
    schedule_result: ConstructionSchedulingResult
    decision_context: ConstructionDecisionContext | None = None
    events: tuple[ConstructionOperationalEvent, ...] = ()


class ConstructionDemoService:
    """Coordinate the demo-only construction workflow without importing UI/policy."""

    def __init__(
        self,
        repository: ScenarioRepository,
        scheduler: ConstructionScheduler,
    ) -> None:
        self._repository = repository
        self._scheduler = scheduler

    def run_initial(self) -> ConstructionWorkflowResult:
        """Load the fixed scenario and forecast, score, and build a pending context."""
        scenario = self._repository.load_construction_scenario()
        snapshot = self._repository.load_thermal_snapshot(_CONSTRUCTION_FORECAST_SNAPSHOT_ID)
        schedule_result = self._scheduler.schedule(scenario, snapshot)
        context_id = self._context_id(scenario.scenario_id, snapshot.id)
        state = ConstructionWorkflowState(
            scenario_id=scenario.scenario_id,
            active_schedule_id=scenario.original_schedule_id,
            active_snapshot_id=snapshot.id,
            active_snapshot_retrieved_at=snapshot.retrieved_at,
            candidate_context_id=context_id,
            active_comparisons=schedule_result.comparisons,
        )
        events = (
            self._snapshot_event(
                snapshot,
                scenario.scenario_id,
                context_id,
                "scenario",
                "validated",
                "Fixed construction scenario and thermal forecast validated.",
            ),
            self._snapshot_event(
                snapshot,
                scenario.scenario_id,
                context_id,
                "scoring",
                "completed",
                "Original and alternative construction schedules scored against the forecast.",
            ),
            self._snapshot_event(
                snapshot,
                scenario.scenario_id,
                context_id,
                "optimization",
                "pending_decision",
                self._optimization_summary(schedule_result),
            ),
        )
        return ConstructionWorkflowResult(
            state=state,
            scenario=scenario,
            thermal_snapshot=snapshot,
            schedule_result=schedule_result,
            decision_context=self._decision_context(schedule_result, context_id),
            events=events,
        )

    def apply_authorized_schedule(
        self,
        state: ConstructionWorkflowState,
        context: ConstructionDecisionContext,
        authorization: AuthorizedScheduleApplication,
    ) -> ScheduleApplicationResult:
        """Apply only a current accepted selection; duplicate decisions are no-ops."""
        if not authorization.accepted:
            raise ValueError("construction_schedule_application_not_authorized")
        if (
            authorization.input_snapshot_id != state.active_snapshot_id
            or authorization.candidate_context_id != state.candidate_context_id
            or context.input_snapshot_id != state.active_snapshot_id
            or context.candidate_context_id != state.candidate_context_id
        ):
            raise ValueError("stale_construction_decision_context")
        if authorization.decision_id in state.applied_decision_ids:
            return ScheduleApplicationResult(state=state, applied=False)
        if authorization.action not in {
            ActionType.RESCHEDULE_CONSTRUCTION_DEMO,
            ActionType.NO_ACTION,
        }:
            raise ValueError("unsupported_construction_application_action")
        eligible_ids = {item.schedule_id for item in context.eligible_comparisons}
        if authorization.action is ActionType.RESCHEDULE_CONSTRUCTION_DEMO:
            if (
                authorization.selected_schedule_id is None
                or authorization.selected_schedule_id not in eligible_ids
            ):
                raise ValueError("unauthorized_or_ineligible_construction_schedule")
        elif authorization.selected_schedule_id not in {None, state.active_schedule_id}:
            raise ValueError("construction_no_action_must_keep_active_schedule")
        selected = authorization.selected_schedule_id or state.active_schedule_id
        if selected not in eligible_ids:
            raise ValueError("active_construction_schedule_is_not_eligible")
        applied_state = state.model_copy(
            update={
                "active_schedule_id": selected,
                "applied_decision_ids": (*state.applied_decision_ids, authorization.decision_id),
            }
        )
        changed = authorization.action is ActionType.RESCHEDULE_CONSTRUCTION_DEMO
        event = self._state_event(
            state,
            "schedule_application",
            "applied" if changed else "no_action",
            (
                f"Authorized construction demo schedule applied: {selected}."
                if changed
                else "Authorized decision kept the original construction demo schedule."
            ),
        )
        return ScheduleApplicationResult(state=applied_state, applied=True, events=(event,))

    def _decision_context(
        self, result: ConstructionSchedulingResult, context_id: str
    ) -> ConstructionDecisionContext:
        return ConstructionDecisionContext(
            input_snapshot_id=result.input_snapshot_id,
            configuration_version=result.configuration_version,
            original_schedule_id=result.original_schedule_id,
            alternative_schedule_id=result.alternative_schedule_id,
            recommended_schedule_id=(
                result.recommended_schedule_id if result.material_improvement_met else None
            ),
            keep_current=not result.material_improvement_met,
            eligible_comparisons=tuple(item for item in result.comparisons if item.eligible),
            comparisons=result.comparisons,
            candidate_context_id=context_id,
        )

    @staticmethod
    def _context_id(scenario_id: str, snapshot_id: str) -> str:
        return f"{scenario_id}_{snapshot_id}_construction_demo"

    @staticmethod
    def _snapshot_event(
        snapshot: ThermalSnapshot,
        scenario_id: str,
        correlation_id: str,
        stage: str,
        status: str,
        summary: str,
    ) -> ConstructionOperationalEvent:
        return ConstructionOperationalEvent(
            timestamp=snapshot.retrieved_at,
            correlation_id=correlation_id,
            scenario_id=scenario_id,
            snapshot_id=snapshot.id,
            stage=stage,
            status=status,
            summary=summary,
        )

    @staticmethod
    def _state_event(
        state: ConstructionWorkflowState, stage: str, status: str, summary: str
    ) -> ConstructionOperationalEvent:
        return ConstructionOperationalEvent(
            timestamp=state.active_snapshot_retrieved_at or datetime.now(),
            correlation_id=state.candidate_context_id,
            scenario_id=state.scenario_id,
            snapshot_id=state.active_snapshot_id,
            stage=stage,
            status=status,
            summary=summary,
        )

    @staticmethod
    def _optimization_summary(result: ConstructionSchedulingResult) -> str:
        eligible_count = sum(item.eligible for item in result.comparisons)
        return (
            f"{len(result.comparisons)} schedules scored; {eligible_count} eligible. "
            f"Original high-risk conflicts: {len(result.conflict_task_ids)}."
        )
