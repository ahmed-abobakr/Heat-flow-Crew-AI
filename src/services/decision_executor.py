"""HF-13 decision executor: connect the validated decision path to both replan flows.

This is the single cross-mode boundary that takes a :class:`DecisionOutcome`
produced by the HF-12 pipeline, keeps only an accepted, current-context
:class:`PolicyResult`, and hands it to the service application seam for the
appropriate mode. The UI and controllers never authorize or apply an action
themselves; they always go through this executor.

Supported flows (HF-13 specification):
* Delivery: candidate set → pipeline/fallback → policy validation → in-memory
  plan application (``DeliveryService.apply_authorized_plan``).
* Pedestrian: candidate set → pipeline/fallback → policy validation → route
  update (``PedestrianService.apply_authorized_route``).
* Construction demo (HF-14): fixed schedule set → pipeline/fallback → policy
  validation → in-memory schedule update
  (``ConstructionDemoService.apply_authorized_schedule``).

Guarantees enforced here (in addition to the service seams and the policy):
* Only an accepted ``PolicyResult`` reaches an application seam.
* A rejected policy result changes nothing and is surfaced as ``applied=False``.
* A stale snapshot/candidate-context (the decided context no longer matches the
  current session state) changes nothing and is surfaced as ``applied=False``.
* A duplicate accepted ``decision_id`` is an idempotent no-op carried by the
  service application seam.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from src.agents.crew import DecisionOutcome, DecisionPipeline
from src.agents.tools.optimization_tools import CandidateSummaryTool
from src.domain.models import PolicyResult
from src.engines.pedestrian_optimizer import PedestrianOptimizationResult
from src.observability import log_audit_event
from src.services.construction_demo_service import (
    AuthorizedScheduleApplication,
    ConstructionDecisionContext,
    ConstructionDemoService,
    ConstructionOperationalEvent,
    ConstructionWorkflowState,
)
from src.services.delivery_service import (
    AuthorizedPlanApplication,
    DeliveryDecisionContext,
    DeliveryService,
    DeliveryWorkflowState,
    OperationalEvent,
)
from src.services.pedestrian_service import (
    AuthorizedRouteApplication,
    PedestrianOperationalEvent,
    PedestrianService,
    PedestrianWorkflowState,
)


class AppliedDeliveryDecision(BaseModel):
    """Result of running the pipeline and applying an accepted delivery decision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: DeliveryWorkflowState
    decision: DecisionOutcome
    applied: bool
    events: tuple[OperationalEvent, ...] = ()


class AppliedPedestrianDecision(BaseModel):
    """Result of running the pipeline and applying an accepted pedestrian decision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: PedestrianWorkflowState
    decision: DecisionOutcome
    applied: bool
    events: tuple[PedestrianOperationalEvent, ...] = ()


class AppliedConstructionDecision(BaseModel):
    """Result of running the pipeline and applying an accepted demo schedule."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: ConstructionWorkflowState
    decision: DecisionOutcome
    applied: bool
    events: tuple[ConstructionOperationalEvent, ...] = ()


class DecisionExecutor:
    """Authorized-bridge that runs the HF-12 pipeline and applies its outcome."""

    def __init__(
        self,
        pipeline: DecisionPipeline,
        delivery_service: DeliveryService | None = None,
        pedestrian_service: PedestrianService | None = None,
        construction_service: ConstructionDemoService | None = None,
        candidate_tool: CandidateSummaryTool | None = None,
    ) -> None:
        self._pipeline = pipeline
        self._delivery_service = delivery_service
        self._pedestrian_service = pedestrian_service
        self._construction_service = construction_service
        self._candidate_tool = candidate_tool or CandidateSummaryTool()

    def decide_delivery(
        self,
        state: DeliveryWorkflowState,
        context: DeliveryDecisionContext,
    ) -> AppliedDeliveryDecision:
        """Run the delivery candidate set through the pipeline and apply if accepted."""
        summary = self._candidate_tool.run_delivery(context)
        outcome = self._pipeline.decide(
            summary,
            current_snapshot_id=state.active_snapshot.id,
            current_plan_id=state.active_plan_id,
        )
        applied = self._apply_delivery(state, context, outcome)
        self._audit_application(outcome.policy_result, applied.applied)
        return applied

    def decide_pedestrian(
        self,
        state: PedestrianWorkflowState,
        optimization: PedestrianOptimizationResult,
    ) -> AppliedPedestrianDecision:
        """Run the pedestrian candidate set through the pipeline and apply if accepted."""
        summary = self._candidate_tool.run_pedestrian(optimization)
        # The pedestrian summary tool has no session context, so the executor
        # carries the current candidate-set identity from the workflow state so
        # the policy can freshness-check it (mirroring the delivery path).
        summary = summary.model_copy(update={"candidate_context_id": state.candidate_context_id})
        current_plan_id = state.reference_route_id or optimization.fastest_route_id or ""
        outcome = self._pipeline.decide(
            summary,
            current_snapshot_id=state.active_snapshot_id,
            current_plan_id=current_plan_id,
        )
        applied = self._apply_pedestrian(state, optimization, outcome)
        self._audit_application(outcome.policy_result, applied.applied)
        return applied

    def decide_construction(
        self,
        state: ConstructionWorkflowState,
        context: ConstructionDecisionContext,
    ) -> AppliedConstructionDecision:
        """Run the fixed demo schedule set through the pipeline and apply if accepted."""
        summary = self._candidate_tool.run_construction(context)
        outcome = self._pipeline.decide(
            summary,
            current_snapshot_id=state.active_snapshot_id,
            current_plan_id=state.active_schedule_id,
        )
        applied = self._apply_construction(state, context, outcome)
        self._audit_application(outcome.policy_result, applied.applied)
        return applied

    def _apply_delivery(
        self,
        state: DeliveryWorkflowState,
        context: DeliveryDecisionContext,
        outcome: DecisionOutcome,
    ) -> AppliedDeliveryDecision:
        policy_result = outcome.policy_result
        if not self._is_current_delivery(state, context, policy_result):
            return AppliedDeliveryDecision(state=state, decision=outcome, applied=False)
        if self._delivery_service is None:
            return AppliedDeliveryDecision(state=state, decision=outcome, applied=False)
        authorization = AuthorizedPlanApplication(
            decision_id=policy_result.decision.decision_id,
            accepted=True,
            action=policy_result.decision.action,
            input_snapshot_id=policy_result.current_snapshot_id,
            candidate_context_id=policy_result.candidate_context_id,
            selected_plan_id=policy_result.decision.selected_option_id,
        )
        applied = self._delivery_service.apply_authorized_plan(state, context, authorization)
        return AppliedDeliveryDecision(
            state=applied.state,
            decision=outcome,
            applied=applied.applied,
            events=applied.events,
        )

    def _apply_pedestrian(
        self,
        state: PedestrianWorkflowState,
        optimization: PedestrianOptimizationResult,
        outcome: DecisionOutcome,
    ) -> AppliedPedestrianDecision:
        policy_result = outcome.policy_result
        if not self._is_current_pedestrian(state, policy_result):
            return AppliedPedestrianDecision(state=state, decision=outcome, applied=False)
        if self._pedestrian_service is None:
            return AppliedPedestrianDecision(state=state, decision=outcome, applied=False)
        authorization = AuthorizedRouteApplication(
            decision_id=policy_result.decision.decision_id,
            accepted=True,
            action=policy_result.decision.action,
            input_snapshot_id=policy_result.current_snapshot_id,
            candidate_context_id=policy_result.candidate_context_id,
            selected_route_id=policy_result.decision.selected_option_id,
        )
        applied = self._pedestrian_service.apply_authorized_route(
            state, optimization, authorization
        )
        return AppliedPedestrianDecision(
            state=applied.state,
            decision=outcome,
            applied=applied.applied,
            events=applied.events,
        )

    def _apply_construction(
        self,
        state: ConstructionWorkflowState,
        context: ConstructionDecisionContext,
        outcome: DecisionOutcome,
    ) -> AppliedConstructionDecision:
        policy_result = outcome.policy_result
        if not self._is_current_construction(state, context, policy_result):
            return AppliedConstructionDecision(state=state, decision=outcome, applied=False)
        if self._construction_service is None:
            return AppliedConstructionDecision(state=state, decision=outcome, applied=False)
        authorization = AuthorizedScheduleApplication(
            decision_id=policy_result.decision.decision_id,
            accepted=True,
            action=policy_result.decision.action,
            input_snapshot_id=policy_result.current_snapshot_id,
            candidate_context_id=policy_result.candidate_context_id,
            selected_schedule_id=policy_result.decision.selected_option_id,
        )
        applied = self._construction_service.apply_authorized_schedule(
            state, context, authorization
        )
        return AppliedConstructionDecision(
            state=applied.state,
            decision=outcome,
            applied=applied.applied,
            events=applied.events,
        )

    @staticmethod
    def _is_current_delivery(
        state: DeliveryWorkflowState,
        context: DeliveryDecisionContext,
        policy_result: PolicyResult,
    ) -> bool:
        if not policy_result.accepted:
            return False
        return (
            context.input_snapshot_id == state.active_snapshot.id
            and context.candidate_context_id == state.candidate_context_id
            and policy_result.current_snapshot_id == state.active_snapshot.id
            and policy_result.candidate_context_id == state.candidate_context_id
        )

    @staticmethod
    def _is_current_pedestrian(
        state: PedestrianWorkflowState, policy_result: PolicyResult
    ) -> bool:
        if not policy_result.accepted:
            return False
        return (
            policy_result.current_snapshot_id == state.active_snapshot_id
            and policy_result.candidate_context_id == state.candidate_context_id
        )

    @staticmethod
    def _is_current_construction(
        state: ConstructionWorkflowState,
        context: ConstructionDecisionContext,
        policy_result: PolicyResult,
    ) -> bool:
        if not policy_result.accepted:
            return False
        return (
            context.input_snapshot_id == state.active_snapshot_id
            and context.candidate_context_id == state.candidate_context_id
            and policy_result.current_snapshot_id == state.active_snapshot_id
            and policy_result.candidate_context_id == state.candidate_context_id
        )

    @staticmethod
    def _audit_application(policy_result: PolicyResult, applied: bool) -> None:
        decision = policy_result.decision
        log_audit_event(
            "action_application",
            correlation_id=policy_result.candidate_context_id,
            snapshot_id=policy_result.current_snapshot_id,
            decision_id=decision.decision_id,
            action=decision.action.value,
            accepted=policy_result.accepted,
            applied=applied,
            selected_option_id=decision.selected_option_id or "none",
            policy_reason_codes=(
                ":".join(reason.value for reason in policy_result.reason_codes) or "none"
            ),
        )
