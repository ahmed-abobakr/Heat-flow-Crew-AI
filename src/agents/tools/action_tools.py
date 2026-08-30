"""Typed tool adapter for decision selection and constraint awareness.

Thin, deterministic adapter for the Decision Supervisor role (ADR-008). It
surfaces the permitted action set and constraint-passed candidates, and
defensively validates that a proposed :class:`AgentDecision` picks only an
allowed, eligible candidate. It treats any agent-supplied value as untrusted
and never performs authorization itself — the policy validator remains the
single source of truth.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from src.domain.enums import ActionType, DecisionMode
from src.domain.models import AgentDecision, StableId


class DecisionAuthorizationError(ValueError):
    """Raised when a proposed decision selects a disallowed or ineligible option."""


class DecisionConstraintSummary(BaseModel):
    """What a supervisor may action upon, derived only from validated state."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: DecisionMode
    allowed_actions: tuple[ActionType, ...]
    current_snapshot_id: StableId
    candidate_context_id: StableId | None = None
    eligible_option_ids: tuple[StableId, ...]
    considered_option_ids: tuple[StableId, ...]
    current_plan_id: StableId
    recommends_change: bool


class ActionSelectionTool:
    """Expose permitted action options and defensively check a proposed decision."""

    def context(
        self,
        *,
        mode: DecisionMode,
        allowed_actions: set[ActionType] | frozenset[ActionType] | tuple[ActionType, ...],
        current_snapshot_id: StableId,
        candidate_context_id: StableId | None,
        eligible_option_ids: tuple[StableId, ...],
        considered_option_ids: tuple[StableId, ...],
        current_plan_id: StableId,
        recommends_change: bool,
    ) -> DecisionConstraintSummary:
        return DecisionConstraintSummary(
            mode=mode,
            allowed_actions=tuple(sorted(allowed_actions, key=str)),
            current_snapshot_id=current_snapshot_id,
            candidate_context_id=candidate_context_id,
            eligible_option_ids=eligible_option_ids,
            considered_option_ids=considered_option_ids,
            current_plan_id=current_plan_id,
            recommends_change=recommends_change,
        )

    def assert_allowed(
        self, decision: AgentDecision, allowed_actions: set[ActionType], eligible: set[StableId]
    ) -> AgentDecision:
        """Validate an untrusted proposal references only permitted candidates.

        Selection actions must name an eligible candidate; no-action must not
        name one. The decision is returned unchanged; policy still validates it.
        """
        if decision.action not in allowed_actions:
            raise DecisionAuthorizationError(f"action not permitted: {decision.action}")
        if decision.action in {ActionType.KEEP_CURRENT_PLAN, ActionType.NO_ACTION}:
            return decision
        if decision.selected_option_id is None or decision.selected_option_id not in eligible:
            raise DecisionAuthorizationError(
                f"selected option not eligible: {decision.selected_option_id}"
            )
        return decision
