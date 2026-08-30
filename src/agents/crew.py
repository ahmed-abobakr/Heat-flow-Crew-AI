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
from queue import Empty, Queue
from threading import BoundedSemaphore, Thread

from pydantic import BaseModel, ConfigDict

from src.agents.fallback import build_fallback_decision
from src.agents.tools.optimization_tools import CandidateSetSummary
from src.domain.enums import DecisionMode
from src.domain.models import AgentDecision, PolicyResult, StableId
from src.observability import log_audit_event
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
        decision_timeout_seconds: float = 8,
    ) -> None:
        if decision_timeout_seconds <= 0:
            raise ValueError("decision timeout must be positive")
        self._validator = validator
        self._fallback = fallback or DeterministicFallback()
        self._decision_producer = decision_producer
        self._decision_timeout_seconds = decision_timeout_seconds
        # A timed-out synchronous producer cannot be cancelled safely in
        # Python. Permit at most one outstanding call per pipeline so a hung
        # remote dependency cannot accumulate daemon threads in this process.
        self._producer_slot = BoundedSemaphore(value=1)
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

        context = self._policy_context(summary, current_snapshot_id, current_plan_id)
        if self._decision_producer is not None:
            log_audit_event(
                "agent_decision_started",
                correlation_id=context.candidate_context_id,
                snapshot_id=current_snapshot_id,
                mode=context.mode.value,
                candidate_count=len(summary.candidates),
                outcome="started",
            )

        decision, producer_status = self._produce_decision(summary)
        if decision is not None:
            source = DecisionSource.AGENT
            log_audit_event(
                "agent_decision_succeeded",
                correlation_id=context.candidate_context_id,
                snapshot_id=current_snapshot_id,
                mode=context.mode.value,
                candidate_count=len(summary.candidates),
                decision_id=decision.decision_id,
                action=decision.action.value,
                selected_option_id=decision.selected_option_id or "none",
                outcome="succeeded",
                fallback=False,
            )
        else:
            log_audit_event(
                "agent_decision_failed",
                correlation_id=context.candidate_context_id,
                snapshot_id=current_snapshot_id,
                mode=context.mode.value,
                candidate_count=len(summary.candidates),
                outcome="failed",
                fallback=True,
                error_category=producer_status,
            )

        if decision is None:
            decision = self._fallback.decide(
                summary, decision_id, current_snapshot_id, current_plan_id
            )
            source = DecisionSource.DETERMINISTIC_FALLBACK
            events.append(
                DecisionEvent(
                    stage="decision",
                    status="fallback_used",
                    summary=_fallback_summary(producer_status),
                )
            )

        policy_result = self._validator.validate(decision, context)

        log_audit_event(
            "decision_policy",
            correlation_id=context.candidate_context_id,
            snapshot_id=current_snapshot_id,
            mode=context.mode.value,
            candidate_count=len(summary.candidates),
            decision_id=decision.decision_id,
            source=source.value,
            action=decision.action.value,
            accepted=policy_result.accepted,
            selected_option_id=decision.selected_option_id or "none",
            policy_reason_codes=_reason_codes(policy_result),
        )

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

    def _produce_decision(
        self, summary: CandidateSetSummary
    ) -> tuple[AgentDecision | None, str]:
        """Invoke the optional CrewAI boundary without blocking the workflow."""
        if self._decision_producer is None:
            return None, "agent_unavailable"
        if not self._producer_slot.acquire(blocking=False):
            return None, "agent_busy"

        result: Queue[AgentDecision | None] = Queue(maxsize=1)

        def invoke() -> None:
            try:
                candidate = self._decision_producer(summary)
            except Exception:
                result.put(None)
            else:
                result.put(candidate if isinstance(candidate, AgentDecision) else None)
            finally:
                self._producer_slot.release()

        Thread(target=invoke, daemon=True).start()
        try:
            return result.get(timeout=self._decision_timeout_seconds), "agent_completed"
        except Empty:
            return None, "agent_timeout"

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


def _fallback_summary(producer_status: str) -> str:
    if producer_status == "agent_timeout":
        return "Agent timed out. Deterministic fallback selected a validated option."
    return "Agent unavailable or invalid. Deterministic fallback selected a validated option."


def _reason_codes(policy_result: PolicyResult) -> str:
    return ":".join(reason.value for reason in policy_result.reason_codes) or "none"
