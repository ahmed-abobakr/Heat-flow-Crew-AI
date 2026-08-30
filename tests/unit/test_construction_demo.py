"""HF-14 Construction Demo engine, service, and executor integration tests.

Covers the deterministic fixed-scenario scheduling (§9.6), the demo-only
service guards, and the pipeline/fallback → policy → application seam. All
tests are offline and use the deterministic fallback (no LLM / CrewAI).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.agents.crew import DecisionPipeline, DecisionSource
from src.config import Settings
from src.domain.enums import ActionType, DecisionMode, PolicyReasonCode
from src.domain.models import AgentDecision
from src.domain.scenario_repository import ScenarioRepository
from src.engines.construction_scheduler_demo import (
    ConstructionReasonCode,
    ConstructionScheduler,
)
from src.engines.thermal_risk import ThermalRiskEngine
from src.policies.action_policy import ActionPolicyValidator
from src.services.construction_demo_service import (
    AuthorizedScheduleApplication,
    ConstructionDemoService,
    ConstructionWorkflowState,
)
from src.services.decision_executor import DecisionExecutor

REPOSITORY = Path("data")


def _settings() -> Settings:
    return Settings()


def _service() -> tuple[ConstructionDemoService, ScenarioRepository]:
    settings = _settings()
    repository = ScenarioRepository(REPOSITORY)
    scheduler = ConstructionScheduler(
        settings.construction,
        settings.thermal_risk,
        settings.configuration_version,
        ThermalRiskEngine(settings.thermal_risk, settings.configuration_version),
    )
    return ConstructionDemoService(repository, scheduler), repository


def _executor(service: ConstructionDemoService) -> DecisionExecutor:
    return DecisionExecutor(
        DecisionPipeline(ActionPolicyValidator()), construction_service=service
    )


class TestConstructionSchedulerEngine:
    def test_scores_fixed_schedules_and_recommends_the_optimized_one(self) -> None:
        service, _ = _service()
        result = service.run_initial().schedule_result
        by_id = {c.schedule_id: c for c in result.comparisons}

        original = by_id["construction_schedule_original"]
        alternative = by_id["construction_schedule_optimized"]

        assert result.material_improvement_met
        assert result.material_improvement_percent is not None
        assert result.material_improvement_percent >= 8.0
        assert result.recommended_schedule_id == "construction_schedule_optimized"
        assert original.eligible
        assert alternative.eligible
        assert original.weighted_cost is not None and alternative.weighted_cost is not None
        assert alternative.weighted_cost < original.weighted_cost

        assert original.raw_metrics.outdoor_high_heat_conflicts == 2
        assert alternative.raw_metrics.outdoor_high_heat_conflicts == 0
        assert result.conflict_task_ids == ("task_heavy_outdoor", "task_equipment")

    def test_exposure_and_shift_improvements_match_fixture(self) -> None:
        service, _ = _service()
        result = service.run_initial().schedule_result
        original = next(
            c for c in result.comparisons if c.schedule_id == "construction_schedule_original"
        )
        alternative = next(
            c for c in result.comparisons if c.schedule_id == "construction_schedule_optimized"
        )
        assert alternative.deltas_to_original is not None
        assert alternative.deltas_to_original["exposure_risk_minutes"] < 0
        assert (
            alternative.raw_metrics.exposure_risk_minutes
            < original.raw_metrics.exposure_risk_minutes
        )
        assert alternative.raw_metrics.total_shift_minutes > 0
        assert (
            alternative.deltas_to_original["outdoor_high_heat_conflicts"]
            == -original.raw_metrics.outdoor_high_heat_conflicts
        )

    def test_indoor_task_never_flagged_unscored_or_conflicted(self) -> None:
        service, _ = _service()
        result = service.run_initial().schedule_result
        for comparison in result.comparisons:
            assert ConstructionReasonCode.OUTDOOR_TASK_UNSCORED not in comparison.reason_codes
            indoor = next(
                score
                for score in comparison.task_scores
                if score.task_id == "task_electrical"
            )
            assert not indoor.high_risk_conflict
            assert indoor.exposure_risk_minutes == 0.0

    def test_high_risk_intervals_reflect_forecast(self) -> None:
        service, _ = _service()
        result = service.run_initial().schedule_result
        assert result.high_risk_intervals
        assert all(interval.normalized_risk >= 0.8 for interval in result.high_risk_intervals)

    def test_snapshot_from_another_scenario_is_rejected(self) -> None:
        service, repository = _service()
        scheduler = service._scheduler
        scenario = repository.load_construction_scenario()
        snapshot = repository.load_thermal_snapshot("delivery_thermal_initial")
        with pytest.raises(ValueError, match="thermal snapshot not declared"):
            scheduler.schedule(scenario, snapshot)


class TestConstructionDemoService:
    def test_run_initial_builds_pending_decision_context(self) -> None:
        service, _ = _service()
        result = service.run_initial()
        assert result.state.active_schedule_id == "construction_schedule_original"
        assert result.decision_context is not None
        assert result.decision_context.keep_current is False
        assert result.decision_context.recommended_schedule_id == "construction_schedule_optimized"
        assert result.state.candidate_context_id == (
            f"{result.scenario.scenario_id}_{result.state.active_snapshot_id}_construction_demo"
        )

    def test_apply_authorized_schedule_switches_active(self) -> None:
        service, _ = _service()
        result = service.run_initial()
        context = result.decision_context
        assert context is not None
        applied = service.apply_authorized_schedule(
            result.state,
            context,
            AuthorizedScheduleApplication(
                decision_id="decision_c1",
                accepted=True,
                action=ActionType.RESCHEDULE_CONSTRUCTION_DEMO,
                input_snapshot_id=result.state.active_snapshot_id,
                candidate_context_id=result.state.candidate_context_id,
                selected_schedule_id="construction_schedule_optimized",
            ),
        )
        assert applied.applied
        assert applied.state.active_schedule_id == "construction_schedule_optimized"
        assert "decision_c1" in applied.state.applied_decision_ids
        assert any(event.stage == "schedule_application" for event in applied.events)

    def test_duplicate_decision_is_an_idempotent_noop(self) -> None:
        service, _ = _service()
        result = service.run_initial()
        context = result.decision_context
        assert context is not None
        authorization = AuthorizedScheduleApplication(
            decision_id="decision_dup",
            accepted=True,
            action=ActionType.RESCHEDULE_CONSTRUCTION_DEMO,
            input_snapshot_id=result.state.active_snapshot_id,
            candidate_context_id=result.state.candidate_context_id,
            selected_schedule_id="construction_schedule_optimized",
        )
        first = service.apply_authorized_schedule(result.state, context, authorization)
        assert first.applied
        second = service.apply_authorized_schedule(first.state, context, authorization)
        assert not second.applied
        assert second.events == ()

    def test_stale_context_is_rejected(self) -> None:
        service, _ = _service()
        result = service.run_initial()
        context = result.decision_context
        assert context is not None
        with pytest.raises(ValueError, match="stale_construction_decision_context"):
            service.apply_authorized_schedule(
                result.state,
                context,
                AuthorizedScheduleApplication(
                    decision_id="decision_stale",
                    accepted=True,
                    action=ActionType.RESCHEDULE_CONSTRUCTION_DEMO,
                    input_snapshot_id="other_snapshot",
                    candidate_context_id="other_context",
                    selected_schedule_id="construction_schedule_optimized",
                ),
            )

    def test_unauthorized_or_ineligible_selection_is_rejected(self) -> None:
        service, _ = _service()
        result = service.run_initial()
        context = result.decision_context
        assert context is not None
        with pytest.raises(ValueError, match="unauthorized_or_ineligible_construction_schedule"):
            service.apply_authorized_schedule(
                result.state,
                context,
                AuthorizedScheduleApplication(
                    decision_id="decision_bad",
                    accepted=True,
                    action=ActionType.RESCHEDULE_CONSTRUCTION_DEMO,
                    input_snapshot_id=result.state.active_snapshot_id,
                    candidate_context_id=result.state.candidate_context_id,
                    selected_schedule_id="not_a_schedule",
                ),
            )

    def test_no_action_keeps_active_schedule(self) -> None:
        service, _ = _service()
        result = service.run_initial()
        context = result.decision_context
        assert context is not None
        applied = service.apply_authorized_schedule(
            result.state,
            context,
            AuthorizedScheduleApplication(
                decision_id="decision_noop",
                accepted=True,
                action=ActionType.NO_ACTION,
                input_snapshot_id=result.state.active_snapshot_id,
                candidate_context_id=result.state.candidate_context_id,
                selected_schedule_id=result.state.active_schedule_id,
            ),
        )
        assert applied.applied
        assert applied.state.active_schedule_id == "construction_schedule_original"
        assert any(event.status == "no_action" for event in applied.events)


class TestConstructionDecisionExecutor:
    def test_default_pipeline_applies_accepted_reschedule(self) -> None:
        service, _ = _service()
        executor = _executor(service)
        result = service.run_initial()
        context = result.decision_context
        assert context is not None

        decision = executor.decide_construction(result.state, context)

        assert decision.decision.source is DecisionSource.DETERMINISTIC_FALLBACK
        assert decision.decision.policy_result.accepted
        assert (
            decision.decision.policy_result.decision.action
            is ActionType.RESCHEDULE_CONSTRUCTION_DEMO
        )
        assert decision.applied
        assert decision.state.active_schedule_id == "construction_schedule_optimized"
        assert any(event.stage == "schedule_application" for event in decision.events)

    def test_missing_service_is_a_safe_no_apply(self) -> None:
        service, _ = _service()
        executor = DecisionExecutor(DecisionPipeline(ActionPolicyValidator()))
        result = service.run_initial()
        context = result.decision_context
        assert context is not None

        decision = executor.decide_construction(result.state, context)

        assert decision.decision.policy_result.accepted
        assert not decision.applied
        assert decision.state is result.state

    def test_rejected_outcome_changes_nothing(self) -> None:
        service, _ = _service()
        result = service.run_initial()
        context = result.decision_context
        assert context is not None

        def producer(_summary):
            return AgentDecision(
                decision_id="decision_stale",
                mode=DecisionMode.CONSTRUCTION_DEMO,
                action=ActionType.RESCHEDULE_CONSTRUCTION_DEMO,
                reason="stale agent output",
                requires_replan=True,
                input_snapshot_id="not_the_current_snapshot",
                selected_option_id="construction_schedule_optimized",
            )

        executor = DecisionExecutor(
            DecisionPipeline(ActionPolicyValidator(), decision_producer=producer),
            construction_service=service,
        )
        decision = executor.decide_construction(result.state, context)

        assert not decision.decision.policy_result.accepted
        assert PolicyReasonCode.STALE_SNAPSHOT in decision.decision.policy_result.reason_codes
        assert not decision.applied
        assert decision.state is result.state

    def test_stale_context_is_rejected_at_the_application_seam(self) -> None:
        service, _ = _service()
        result = service.run_initial()
        context = result.decision_context
        assert context is not None
        stale = AuthorizedScheduleApplication(
            decision_id="decision_stale",
            accepted=True,
            action=ActionType.RESCHEDULE_CONSTRUCTION_DEMO,
            input_snapshot_id="other_snapshot",
            candidate_context_id="other_context",
            selected_schedule_id="construction_schedule_optimized",
        )
        with pytest.raises(ValueError, match="stale_construction_decision_context"):
            service.apply_authorized_schedule(result.state, context, stale)


class TestConstructionWorkflowStateModel:
    def test_state_is_frozen_and_construction_only(self) -> None:
        from pydantic import ValidationError

        service, _ = _service()
        state = service.run_initial().state
        with pytest.raises(ValidationError):
            state.scenario_id = "other"
        with pytest.raises(ValidationError):
            ConstructionWorkflowState(  # extra field forbidden
                scenario_id="s",
                active_schedule_id="a",
                active_snapshot_id="n",
                candidate_context_id="c",
                unexpected="x",
            )
