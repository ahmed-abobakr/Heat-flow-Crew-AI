"""Deterministic decision fallback (ADR-012) and policy-safe selection.

When the CrewAI agent service is absent, slow, malformed, or its decision is
rejected, this strategy selects the lowest-cost valid candidate when it passes
the improvement threshold and otherwise returns ``KEEP_CURRENT_PLAN``. The
produced :class:`AgentDecision` is still passed through the same action policy
validator (section 10.5); agent failure must never yield an unsafe selection.
"""

from __future__ import annotations

from src.agents.tools.optimization_tools import CandidateSetSummary
from src.domain.enums import ActionType, DecisionMode
from src.domain.models import AgentDecision, StableId

_CHANGE_ACTION_BY_MODE: dict[DecisionMode, ActionType] = {
    DecisionMode.DELIVERY: ActionType.REPLAN_DELIVERIES,
    DecisionMode.PEDESTRIAN: ActionType.REPLAN_PEDESTRIAN_ROUTE,
    DecisionMode.CONSTRUCTION_DEMO: ActionType.RESCHEDULE_CONSTRUCTION_DEMO,
}


def _prefer(option_id: StableId) -> int:
    """Deterministic tie-break so the fallback is reproducible."""
    return 0 if option_id else 1


def build_fallback_decision(
    summary: CandidateSetSummary,
    mode: DecisionMode,
    decision_id: StableId,
    current_snapshot_id: StableId,
    current_plan_id: StableId,
) -> AgentDecision:
    """Choose the lowest-cost eligible candidate or keep the current plan.

    The selection follows the deterministic recommendation when a material
    improvement exists; otherwise it keeps the current plan. The returned
    decision is a candidate only and is subject to the action policy validator.
    """
    eligible = [c for c in summary.candidates if c.eligible]

    selected: StableId | None = None
    action: ActionType = ActionType.KEEP_CURRENT_PLAN
    requires_replan = False

    if summary.material_improvement_met and eligible:
        # Prefer the optimizer recommendation, else the lowest-cost eligible
        # candidate (lowest rank), with a deterministic tie-break by id.
        pick = next(
            (c for c in eligible if c.option_id == summary.recommended_option_id), None
        )
        if pick is None:
            pick = min(
                eligible,
                key=lambda c: (c.rank if c.rank is not None else 1 << 30, _prefer(c.option_id)),
            )
        selected = pick.option_id
        action = _CHANGE_ACTION_BY_MODE[mode]
        requires_replan = True

    return AgentDecision(
        decision_id=decision_id,
        mode=mode,
        action=action,
        reason=(
            f"Deterministic fallback: selected {selected}"
            if selected
            else "Deterministic fallback: no material improvement; keeping current plan"
        ),
        alternatives_considered=tuple(c.option_id for c in eligible),
        requires_replan=requires_replan,
        input_snapshot_id=current_snapshot_id,
        selected_option_id=selected,
    )
