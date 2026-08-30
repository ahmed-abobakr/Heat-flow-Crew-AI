"""Bounded decision adapter and validated decision pipeline.

The three CrewAI roles (Heat Analyst, Operations Optimization, Decision
Supervisor) per ADR-008/ADR-009 receive already-calculated summaries through
the typed tools and the Decision Supervisor's guard
(:class:`~src.agents.tools.action_tools.ActionSelectionTool`). CrewAI itself is
an optional bounded component enabled only when ``llm_enabled`` and the
``crewai`` package are available; otherwise and on any failure or malformed
output the workflow delegates to the deterministic fallback (ADR-012). Every
candidate decision is passed through the same action policy validator before
it may be applied.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from src.agents.fallback import build_fallback_decision
from src.agents.tools.optimization_tools import CandidateSetSummary
from src.domain.enums import DecisionMode
from src.domain.models import AgentDecision, PolicyResult, StableId
from src.policies.action_policy import ActionPolicyValidator, PolicyContext


class DecisionSource(StrEnum):
    AGENT = "agent"
    DETERMINISTIC_FALLBACK = "deterministic_fallback"


class DecisionEvent(BaseModel):
    """Safe, high-level lifecycle event per ADR-016.

    Exposes only stage, status, and concise metric-based explanation; never
    prompts, chain-of-thought, raw CrewAI reasoning, or secrets.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    stage: str
    status: str
    summary: str


class DecisionOutcome(BaseModel):
    """Immutable result of running the decision layer."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    policy_result: PolicyResult
    source: DecisionSource
    candidate_summary: CandidateSetSummary
    events: tuple[DecisionEvent, ...] = ()


class DeterministicFallback:
    """Deterministic candidate selection used when the agent path is unavailable."""

    def decide(
        self,
        summary: CandidateSetSummary,
        decision_id: StableId,
        current_snapshot_id: StableId,
        current_plan_id: StableId,
    ) -> AgentDecision:
        return build_fallback_decision(
            summary,
            DecisionMode(summary.mode.lower()),
            decision_id,
            current_snapshot_id,
            current_plan_id,
        )


class DecisionPipeline:
    """Run agent-or-fallback, then policy validation, returning an outcome.

    ``decision_producer`` is injected for testability and represents the CrewAI
    boundary: given the typed candidate summary it returns an ``AgentDecision``
    or ``None``. When it is absent, returns ``None``, or raises, the
    deterministic fallback decision is used instead. Either way the same
    ``ActionPolicyValidator`` authorizes the result before it is returned.
    """

    def __init__(
        self,
        validator: ActionPolicyValidator,
        fallback: DeterministicFallback | None = None,
        decision_producer: Callable[[CandidateSetSummary], AgentDecision | None] | None = None,
        decision_id_factory: Callable[[], StableId] | None = None,
    ) -> None:
        self._validator = validator
        self._fallback = fallback or DeterministicFallback()
        self._decision_producer = decision_producer
        self._auto_decision_counter = 0
        self._decision_id_factory = decision_id_factory or self._next_auto_decision_id

    def _next_auto_decision_id(self) -> StableId:
        # Unique-per-call so each decision is independently applicable and a
        # later application is not silently treated as a duplicate (HF-13).
        self._auto_decision_counter += 1
        return f"decision_auto_{self._auto_decision_counter}"

    def decide(
        self,
        summary: CandidateSetSummary,
        *,
        current_snapshot_id: StableId,
        current_plan_id: StableId,
    ) -> DecisionOutcome:
        decision_id = self._decision_id_factory()
        decision: AgentDecision | None = None
        source = DecisionSource.DETERMINISTIC_FALLBACK
        events: list[DecisionEvent] = []

        events.append(
            DecisionEvent(
                stage="decision",
                status="started",
                summary=f"Decision pipeline started for snapshot {current_snapshot_id}",
            )
        )

        if self._decision_producer is not None:
            try:
                decision = self._decision_producer(summary)
            except (ValueError, TypeError):
                decision = None
            if decision is not None:
                source = DecisionSource.AGENT

        if decision is None:
            decision = self._fallback.decide(
                summary, decision_id, current_snapshot_id, current_plan_id
            )
            source = DecisionSource.DETERMINISTIC_FALLBACK
            events.append(
                DecisionEvent(
                    stage="decision",
                    status="fallback_used",
                    summary="Deterministic fallback selected (agent unavailable or rejected)",
                )
            )

        context = self._policy_context(summary, current_snapshot_id, current_plan_id)
        policy_result = self._validator.validate(decision, context)

        status_label = "accepted" if policy_result.accepted else "rejected"
        events.append(
            DecisionEvent(
                stage="policy_validation",
                status=status_label,
                summary=(
                    f"Policy {status_label} {decision.action.value} "
                    f"with reason codes {tuple(r.value for r in policy_result.reason_codes)}"
                ),
            )
        )

        return DecisionOutcome(
            policy_result=policy_result,
            source=source,
            candidate_summary=summary,
            events=tuple(events),
        )

    def _policy_context(
        self,
        summary: CandidateSetSummary,
        current_snapshot_id: StableId,
        current_plan_id: StableId,
    ) -> PolicyContext:
        considered = tuple(c.option_id for c in summary.candidates)
        eligible = tuple(c.option_id for c in summary.candidates if c.eligible)
        return PolicyContext(
            mode=DecisionMode(summary.mode.lower()),
            current_snapshot_id=current_snapshot_id,
            candidate_context_id=summary.candidate_context_id or "unknown",
            current_plan_id=current_plan_id,
            considered_option_ids=considered,
            eligible_option_ids=eligible,
            recommended_option_id=summary.recommended_option_id,
            material_improvement_met=summary.material_improvement_met,
        )
