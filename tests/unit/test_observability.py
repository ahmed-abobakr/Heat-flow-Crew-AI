"""HF-16 safe structured audit-log tests."""

from __future__ import annotations

import logging

from src.agents.crew import DecisionPipeline
from src.agents.tools.optimization_tools import CandidateSetSummary, CandidateSummary
from src.domain.enums import ActionType, DecisionMode
from src.domain.models import AgentDecision
from src.observability import log_audit_event
from src.policies.action_policy import ActionPolicyValidator


def test_audit_event_keeps_only_safe_operational_facts(caplog) -> None:
    caplog.set_level(logging.INFO, logger="heatflow.audit")

    log_audit_event(
        "provider_result",
        correlation_id="delivery_ctx_1",
        outcome="fallback_simulated",
        attempts=2,
        elapsed_ms=15,
        fallback=True,
        provider_payload="Bearer sentinel-secret\nraw response body",
    )

    message = caplog.records[-1].getMessage()
    assert '"correlation_id":"delivery_ctx_1"' in message
    assert '"outcome":"fallback_simulated"' in message
    assert '"attempts":2' in message
    assert "sentinel-secret" not in message
    assert "raw response body" not in message
    assert "provider_payload" not in message


def test_decision_pipeline_emits_policy_audit_facts(caplog) -> None:
    caplog.set_level(logging.INFO, logger="heatflow.audit")
    summary = CandidateSetSummary(
        mode="DELIVERY",
        current_snapshot_id="snapshot_1",
        candidate_context_id="delivery_snapshot_1_1_1_0",
        current_plan_id="plan_baseline",
        recommended_option_id="plan_cooler",
        material_improvement_met=True,
        candidates=(
            CandidateSummary(
                option_id="plan_baseline",
                label="Baseline",
                eligible=True,
                snapshot_id="snapshot_1",
            ),
            CandidateSummary(
                option_id="plan_cooler",
                label="Cooler",
                eligible=True,
                snapshot_id="snapshot_1",
            ),
        ),
    )

    DecisionPipeline(ActionPolicyValidator()).decide(
        summary,
        current_snapshot_id="snapshot_1",
        current_plan_id="plan_baseline",
    )

    message = next(
        record.getMessage()
        for record in caplog.records
        if '"event_type":"decision_policy"' in record.getMessage()
    )
    assert '"accepted":true' in message
    assert '"candidate_count":2' in message
    assert '"source":"deterministic_fallback"' in message
    assert '"selected_option_id":"plan_cooler"' in message
    assert '"policy_reason_codes":"none"' in message

    failure = next(
        record.getMessage()
        for record in caplog.records
        if '"event_type":"agent_decision_failed"' in record.getMessage()
    )
    assert '"error_category":"agent_unavailable"' in failure
    assert '"fallback":true' in failure


def test_agent_audit_events_record_start_and_success(caplog) -> None:
    caplog.set_level(logging.INFO, logger="heatflow.audit")
    summary = CandidateSetSummary(
        mode="DELIVERY",
        current_snapshot_id="snapshot_1",
        candidate_context_id="delivery_context_1",
        current_plan_id="plan_baseline",
        recommended_option_id="plan_cooler",
        material_improvement_met=True,
        candidates=(
            CandidateSummary(option_id="plan_baseline", label="Baseline", eligible=True),
            CandidateSummary(option_id="plan_cooler", label="Cooler", eligible=True),
        ),
    )

    def producer(_: CandidateSetSummary) -> AgentDecision:
        return AgentDecision(
            decision_id="agent_decision_1",
            mode=DecisionMode.DELIVERY,
            action=ActionType.REPLAN_DELIVERIES,
            reason="validated candidate selected",
            alternatives_considered=("plan_baseline", "plan_cooler"),
            requires_replan=True,
            input_snapshot_id="snapshot_1",
            selected_option_id="plan_cooler",
        )

    DecisionPipeline(ActionPolicyValidator(), decision_producer=producer).decide(
        summary,
        current_snapshot_id="snapshot_1",
        current_plan_id="plan_baseline",
    )

    messages = [record.getMessage() for record in caplog.records]
    assert any('"event_type":"agent_decision_started"' in message for message in messages)
    success = next(
        message for message in messages if '"event_type":"agent_decision_succeeded"' in message
    )
    assert '"selected_option_id":"plan_cooler"' in success
    assert '"fallback":false' in success
