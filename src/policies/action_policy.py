"""Authorize (or reject) an agent decision before any state mutation.

Implements ADR-010 (schema + policy validation), ADR-011 (no-action as a
first-class outcome), and ADR-021 (reject stale decisions with optimistic
snapshot checks) in the section 10.4 order. The policy never mutates state;
it returns an immutable :class:`~src.domain.models.PolicyResult`. Only an
accepted result may reach an action executor.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from src.domain.enums import ActionType, DecisionMode, PolicyReasonCode
from src.domain.models import AgentDecision, PolicyResult, StableId

_NO_ACTION_TYPES = frozenset({ActionType.KEEP_CURRENT_PLAN, ActionType.NO_ACTION})

_ALLOWED_ACTIONS_BY_MODE: dict[DecisionMode, frozenset[ActionType]] = {
    DecisionMode.DELIVERY: frozenset(
        {ActionType.REPLAN_DELIVERIES, ActionType.KEEP_CURRENT_PLAN, ActionType.NO_ACTION}
    ),
    DecisionMode.PEDESTRIAN: frozenset(
        {
            ActionType.SELECT_ALTERNATIVE_ROUTE,
            ActionType.REPLAN_PEDESTRIAN_ROUTE,
            ActionType.KEEP_CURRENT_PLAN,
            ActionType.NO_ACTION,
        }
    ),
    DecisionMode.CONSTRUCTION_DEMO: frozenset(
        {ActionType.RESCHEDULE_CONSTRUCTION_DEMO, ActionType.NO_ACTION}
    ),
}

_ALL_KNOWN_ACTIONS = frozenset(ActionType)


class PolicyContext(BaseModel):
    """Current, validated application facts a decision is checked against."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: DecisionMode
    current_snapshot_id: StableId
    candidate_context_id: StableId
    current_plan_id: StableId
    considered_option_ids: tuple[StableId, ...]
    eligible_option_ids: tuple[StableId, ...]
    recommended_option_id: StableId | None = None
    material_improvement_met: bool = False

    @property
    def allowed_action_types(self) -> frozenset[ActionType]:
        return _ALLOWED_ACTIONS_BY_MODE[self.mode]


class ActionPolicyValidator:
    """Validate an :class:`AgentDecision` against a :class:`PolicyContext`.

    The validator is stateless and returns an immutable ``PolicyResult``. It
    never applies an action or changes session state.
    """

    def validate(self, decision: AgentDecision, context: PolicyContext) -> PolicyResult:
        return _evaluate(decision, context)


def _evaluate(decision: AgentDecision, context: PolicyContext) -> PolicyResult:
    reasons: list[PolicyReasonCode] = []

    unaware = decision.action
    if unaware not in _ALL_KNOWN_ACTIONS:
        reasons.append(PolicyReasonCode.UNKNOWN_ACTION)
    elif unaware not in context.allowed_action_types:
        reasons.append(PolicyReasonCode.ACTION_NOT_ALLOWED_FOR_MODE)

    if decision.input_snapshot_id != context.current_snapshot_id:
        reasons.append(PolicyReasonCode.STALE_SNAPSHOT)

    if unaware in _NO_ACTION_TYPES:
        # ADR-011: no-action is first-class whenever no permitted alternative
        # provides material improvement. It needs no selected option.
        return _result(decision, context, reasons)

    if decision.selected_option_id is None:
        reasons.append(PolicyReasonCode.MISSING_SELECTION)
    else:
        _validate_option(decision.selected_option_id, context, reasons)

    if not context.material_improvement_met:
        reasons.append(PolicyReasonCode.BELOW_MATERIAL_IMPROVEMENT)

    return _result(decision, context, reasons)


def _validate_option(
    option_id: StableId, context: PolicyContext, reasons: list[PolicyReasonCode]
) -> None:
    if option_id not in context.considered_option_ids:
        reasons.append(PolicyReasonCode.UNKNOWN_OPTION)
        return
    if option_id not in context.eligible_option_ids:
        reasons.append(PolicyReasonCode.CONSTRAINT_FAILURE)


def _result(
    decision: AgentDecision, context: PolicyContext, reasons: list[PolicyReasonCode]
) -> PolicyResult:
    unique = tuple(dict.fromkeys(reasons))
    accepted = not unique
    return PolicyResult(
        decision=decision,
        accepted=accepted,
        reason_codes=unique,
        current_snapshot_id=context.current_snapshot_id,
        candidate_context_id=context.candidate_context_id,
    )
