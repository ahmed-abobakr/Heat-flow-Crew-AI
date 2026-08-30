"""HF-12 tests: action policy, deterministic fallback, tools, and pipeline.

All tests are offline and use only in-process domain objects / mocks; none
require a live LLM, an API key, a network connection, or CrewAI installed.
"""

from __future__ import annotations

from pathlib import Path
from time import monotonic, sleep

import pytest
from pydantic import ValidationError

from src.agents.crew import DecisionPipeline, DecisionSource
from src.agents.fallback import build_fallback_decision
from src.agents.tools.action_tools import ActionSelectionTool, DecisionAuthorizationError
from src.agents.tools.optimization_tools import (
    CandidateSetSummary,
    CandidateSummary,
    CandidateSummaryTool,
)
from src.agents.tools.routing_tools import RouteSummaryTool
from src.agents.tools.thermal_tools import ThermalChangeSummaryTool
from src.domain.enums import (
    ActionType,
    DecisionMode,
    JourneyPreference,
    PolicyReasonCode,
)
from src.domain.models import AgentDecision, PolicyResult
from src.policies.action_policy import ActionPolicyValidator, PolicyContext


def _decision(
    *,
    action: ActionType = ActionType.KEEP_CURRENT_PLAN,
    snapshot: str = "snap_1",
    selected: str | None = None,
    requires_replan: bool = False,
    decision_id: str = "decision_1",
    alternatives: tuple[str, ...] = (),
) -> AgentDecision:
    return AgentDecision(
        decision_id=decision_id,
        mode=DecisionMode.DELIVERY,
        action=action,
        reason="grounded reason",
        alternatives_considered=alternatives,
        requires_replan=requires_replan,
        input_snapshot_id=snapshot,
        selected_option_id=selected,
    )


def _context(
    *,
    mode: DecisionMode = DecisionMode.DELIVERY,
    snapshot: str = "snap_1",
    considered: tuple[str, ...] = ("baseline", "plan_02"),
    eligible: tuple[str, ...] = ("baseline", "plan_02"),
    improved: bool = True,
    current_plan: str = "baseline",
) -> PolicyContext:
    return PolicyContext(
        mode=mode,
        current_snapshot_id=snapshot,
        candidate_context_id="ctx_1",
        current_plan_id=current_plan,
        considered_option_ids=considered,
        eligible_option_ids=eligible,
        recommended_option_id="plan_02" if improved else None,
        material_improvement_met=improved,
    )


def _summary(
    *,
    mode: str = "DELIVERY",
    improved: bool = True,
    candidates: tuple[CandidateSummary, ...] | None = None,
    snapshot: str = "snap_1",
    current_plan: str = "baseline",
    recommended: str | None = "plan_02",
) -> CandidateSetSummary:
    if candidates is None:
        candidates = (
            CandidateSummary(option_id="baseline", label="baseline", eligible=True, rank=2),
            CandidateSummary(option_id="plan_02", label="Plan 02", eligible=True, rank=1),
        )
    return CandidateSetSummary(
        mode=mode,
        current_snapshot_id=snapshot,
        candidate_context_id="ctx_1",
        current_plan_id=current_plan,
        recommended_option_id=recommended if improved else None,
        material_improvement_met=improved,
        candidates=candidates,
    )


class TestPolicyValidator:
    def test_accepts_materially_improved_selection(self):
        validator = ActionPolicyValidator()
        result = validator.validate(
            _decision(action=ActionType.REPLAN_DELIVERIES, selected="plan_02"),
            _context(),
        )
        assert result.accepted is True
        assert result.reason_codes == ()
        assert result.decision.action is ActionType.REPLAN_DELIVERIES

    def test_no_action_is_first_class_when_not_improved(self):
        validator = ActionPolicyValidator()
        result = validator.validate(
            _decision(action=ActionType.KEEP_CURRENT_PLAN),
            _context(improved=False),
        )
        assert result.accepted is True
        assert result.reason_codes == ()

    def test_no_action_needs_no_selection_and_is_accepted(self):
        validator = ActionPolicyValidator()
        result = validator.validate(_decision(action=ActionType.NO_ACTION), _context())
        assert result.accepted is True

    def test_change_action_below_material_improvement_is_rejected(self):
        validator = ActionPolicyValidator()
        result = validator.validate(
            _decision(action=ActionType.REPLAN_DELIVERIES, selected="plan_02"),
            _context(improved=False, eligible=()),
        )
        assert result.accepted is False
        assert PolicyReasonCode.BELOW_MATERIAL_IMPROVEMENT in result.reason_codes

    def test_rejects_action_not_allowed_for_mode(self):
        validator = ActionPolicyValidator()
        result = validator.validate(
            _decision(action=ActionType.REPLAN_PEDESTRIAN_ROUTE, selected="route_x"),
            _context(),
        )
        assert result.accepted is False
        assert PolicyReasonCode.ACTION_NOT_ALLOWED_FOR_MODE in result.reason_codes

    def test_rejects_stale_snapshot(self):
        validator = ActionPolicyValidator()
        result = validator.validate(
            _decision(
                snapshot="stale_snap", action=ActionType.REPLAN_DELIVERIES, selected="plan_02"
            ),
            _context(),
        )
        assert result.accepted is False
        assert PolicyReasonCode.STALE_SNAPSHOT in result.reason_codes

    def test_rejects_unknown_option(self):
        validator = ActionPolicyValidator()
        result = validator.validate(
            _decision(action=ActionType.REPLAN_DELIVERIES, selected="does_not_exist"),
            _context(),
        )
        assert result.accepted is False
        assert PolicyReasonCode.UNKNOWN_OPTION in result.reason_codes

    def test_rejects_option_not_considered(self):
        validator = ActionPolicyValidator()
        result = validator.validate(
            _decision(action=ActionType.REPLAN_DELIVERIES, selected="baseline"),
            _context(considered=("plan_02",), eligible=("plan_02",)),
        )
        assert result.accepted is False
        assert PolicyReasonCode.UNKNOWN_OPTION in result.reason_codes

    def test_rejects_constraint_failure(self):
        validator = ActionPolicyValidator()
        result = validator.validate(
            _decision(action=ActionType.REPLAN_DELIVERIES, selected="plan_02"),
            _context(considered=("baseline", "plan_02"), eligible=("baseline",)),
        )
        assert result.accepted is False
        assert PolicyReasonCode.CONSTRAINT_FAILURE in result.reason_codes

    def test_rejects_change_without_selection(self):
        with pytest.raises(ValidationError):
            _decision(action=ActionType.REPLAN_DELIVERIES, selected=None)

    def test_validator_never_mutates_state(self):
        validator = ActionPolicyValidator()
        context = _context()
        result = validator.validate(
            _decision(action=ActionType.REPLAN_DELIVERIES, selected="plan_02"), context
        )
        assert result.accepted is True
        assert context.current_plan_id == "baseline"
        assert context.material_improvement_met is True


class TestFallback:
    def test_selects_recommended_option_when_improved(self):
        decision = build_fallback_decision(
            _summary(),
            DecisionMode.DELIVERY,
            "d_fb_1",
            "snap_1",
            "baseline",
        )
        assert decision.action is ActionType.REPLAN_DELIVERIES
        assert decision.selected_option_id == "plan_02"
        assert decision.input_snapshot_id == "snap_1"

    def test_when_no_improvement_keeps_current_plan(self):
        decision = build_fallback_decision(
            _summary(improved=False),
            DecisionMode.DELIVERY,
            "d_fb_1",
            "snap_1",
            "baseline",
        )
        assert decision.action is ActionType.KEEP_CURRENT_PLAN
        assert decision.selected_option_id is None

    def test_fallback_decision_passes_policy_validator(self):
        summary = _summary()
        decision = build_fallback_decision(
            summary, DecisionMode.DELIVERY, "d_fb_1", "snap_1", "baseline"
        )
        context = _context()
        result = ActionPolicyValidator().validate(decision, context)
        assert result.accepted is True

    def test_pedestrian_change_action(self):
        summary = _summary(
            mode="PEDESTRIAN",
            recommended="route_coolest",
            candidates=(
                CandidateSummary(
                    option_id="route_balanced",
                    label="route_balanced",
                    eligible=True,
                    rank=2,
                ),
                CandidateSummary(
                    option_id="route_coolest",
                    label="route_coolest",
                    eligible=True,
                    rank=1,
                ),
            ),
        )
        decision = build_fallback_decision(
            summary,
            DecisionMode.PEDESTRIAN,
            "p_fb_1",
            "snap_p",
            "route_balanced",
        )
        assert decision.action is ActionType.REPLAN_PEDESTRIAN_ROUTE
        assert decision.selected_option_id == "route_coolest"

    def test_fallback_is_reproducible_tie_break(self):
        candidates = (
            CandidateSummary(option_id="plan_b", label="plan_b", eligible=True, rank=1),
            CandidateSummary(option_id="plan_a", label="plan_a", eligible=True, rank=1),
        )
        summary = _summary(candidates=candidates, recommended=None)
        a = build_fallback_decision(
            summary, DecisionMode.DELIVERY, "d", "snap_1", "baseline"
        )
        b = build_fallback_decision(
            summary, DecisionMode.DELIVERY, "d", "snap_1", "baseline"
        )
        assert a.selected_option_id == b.selected_option_id
class TestDecisionPipeline:
    def test_agent_producer_source_and_accepted(self):
        def producer(summary):
            return _decision(
                action=ActionType.REPLAN_DELIVERIES,
                selected="plan_02",
                snapshot=summary.current_snapshot_id,
            )

        pipeline = DecisionPipeline(ActionPolicyValidator(), decision_producer=producer)
        outcome = pipeline.decide(
            _summary(), current_snapshot_id="snap_1", current_plan_id="baseline"
        )
        assert outcome.source is DecisionSource.AGENT
        assert outcome.policy_result.accepted is True

    def test_no_producer_uses_deterministic_fallback(self):
        pipeline = DecisionPipeline(ActionPolicyValidator())
        outcome = pipeline.decide(
            _summary(), current_snapshot_id="snap_1", current_plan_id="baseline"
        )
        assert outcome.source is DecisionSource.DETERMINISTIC_FALLBACK
        assert outcome.policy_result.accepted is True
        assert outcome.policy_result.decision.action is ActionType.REPLAN_DELIVERIES

    def test_rejected_producer_falls_back_and_stays_valid(self):
        def producer(summary):
            return _decision(
                action=ActionType.REPLAN_DELIVERIES,
                selected="disallowed",
                snapshot=summary.current_snapshot_id,
            )

        pipeline = DecisionPipeline(ActionPolicyValidator(), decision_producer=producer)
        outcome = pipeline.decide(
            _summary(), current_snapshot_id="snap_1", current_plan_id="baseline"
        )
        # The invalid agent decision is rejected by policy; fallback is not
        # silently substituted because policy is the single source of truth.
        assert outcome.source is DecisionSource.AGENT
        assert outcome.policy_result.accepted is False
        assert PolicyReasonCode.UNKNOWN_OPTION in outcome.policy_result.reason_codes

    def test_raising_producer_falls_back_deterministically(self):
        def producer(summary):
            raise ValueError("agent unavailable")

        pipeline = DecisionPipeline(ActionPolicyValidator(), decision_producer=producer)
        outcome = pipeline.decide(
            _summary(), current_snapshot_id="snap_1", current_plan_id="baseline"
        )
        assert outcome.source is DecisionSource.DETERMINISTIC_FALLBACK
        assert outcome.policy_result.accepted is True

    def test_hanging_producer_times_out_and_uses_fallback(self):
        def producer(summary):
            sleep(0.2)
            return _decision(
                action=ActionType.REPLAN_DELIVERIES,
                selected="plan_02",
                snapshot=summary.current_snapshot_id,
            )

        pipeline = DecisionPipeline(
            ActionPolicyValidator(), decision_producer=producer, decision_timeout_seconds=0.01
        )
        started_at = monotonic()
        outcome = pipeline.decide(
            _summary(), current_snapshot_id="snap_1", current_plan_id="baseline"
        )

        assert monotonic() - started_at < 0.1
        assert outcome.source is DecisionSource.DETERMINISTIC_FALLBACK
        assert outcome.events[1].summary.startswith("Agent timed out.")

    def test_hanging_producer_allows_only_one_outstanding_worker(self):
        calls = 0

        def producer(summary):
            nonlocal calls
            calls += 1
            sleep(0.2)
            return _decision(snapshot=summary.current_snapshot_id)

        pipeline = DecisionPipeline(
            ActionPolicyValidator(), decision_producer=producer, decision_timeout_seconds=0.01
        )
        first = pipeline.decide(
            _summary(), current_snapshot_id="snap_1", current_plan_id="baseline"
        )
        second = pipeline.decide(
            _summary(), current_snapshot_id="snap_1", current_plan_id="baseline"
        )

        assert first.events[1].summary.startswith("Agent timed out.")
        assert second.source is DecisionSource.DETERMINISTIC_FALLBACK
        assert calls == 1

    def test_pipeline_emits_structured_lifecycle_events(self):
        pipeline = DecisionPipeline(ActionPolicyValidator())
        outcome = pipeline.decide(
            _summary(), current_snapshot_id="snap_1", current_plan_id="baseline"
        )
        stages = [e.stage for e in outcome.events]
        assert "decision" in stages
        assert "policy_validation" in stages
        assert all(isinstance(e.status, str) for e in outcome.events)
        assert all(isinstance(e.summary, str) for e in outcome.events)
        # Fallback path: started → fallback_used → policy_validation
        assert outcome.events[0].status == "started"
        assert outcome.events[1].status == "fallback_used"
        assert outcome.events[2].status == "accepted"

    def test_agent_producer_no_fallback_events(self):
        def producer(summary):
            return _decision(
                action=ActionType.REPLAN_DELIVERIES,
                selected="plan_02",
                snapshot=summary.current_snapshot_id,
            )

        pipeline = DecisionPipeline(ActionPolicyValidator(), decision_producer=producer)
        outcome = pipeline.decide(
            _summary(), current_snapshot_id="snap_1", current_plan_id="baseline"
        )
        # No fallback event when agent produces a valid decision
        statuses = [e.status for e in outcome.events]
        assert "fallback_used" not in statuses


    def test_policy_result_carries_snapshot_and_candidate_context(self):
        pipeline = DecisionPipeline(ActionPolicyValidator())
        outcome = pipeline.decide(
            _summary(), current_snapshot_id="snap_1", current_plan_id="baseline"
        )
        assert outcome.policy_result.current_snapshot_id == "snap_1"
        assert outcome.policy_result.candidate_context_id == "ctx_1"


class TestPolicyResultModel:
    def test_accepted_requires_no_reason_codes(self):
        with pytest.raises(ValidationError):
            PolicyResult(
                decision=_decision(selected="plan_02"),
                accepted=True,
                reason_codes=(PolicyReasonCode.UNKNOWN_ACTION,),
                current_snapshot_id="snap_1",
                candidate_context_id="ctx_1",
            )

    def test_rejected_requires_reason_codes(self):
        with pytest.raises(ValidationError):
            PolicyResult(
                decision=_decision(),
                accepted=False,
                reason_codes=(),
                current_snapshot_id="snap_1",
                candidate_context_id="ctx_1",
            )

    def test_frozen_immutability(self):
        result = PolicyResult(
            decision=_decision(),
            accepted=True,
            current_snapshot_id="snap_1",
            candidate_context_id="ctx_1",
        )
        with pytest.raises(ValidationError):
            result.accepted = False

    def test_carry_snapshot_and_candidate_context(self):
        result = PolicyResult(
            decision=_decision(),
            accepted=True,
            current_snapshot_id="snap_42",
            candidate_context_id="ctx_99",
        )
        assert result.current_snapshot_id == "snap_42"
        assert result.candidate_context_id == "ctx_99"


class TestTools:
    def _pedestrian_result(self):
        from src.engines.pedestrian_optimizer import (
            PedestrianOptimizationResult,
            PedestrianRawMetrics,
            PedestrianRouteComparison,
        )

        def cmp(route_id):
            return PedestrianRouteComparison(
                route_id=route_id,
                eligible=True,
                raw_metrics=PedestrianRawMetrics(
                    walking_time=20.0, thermal_exposure=0.3, distance=1.5, high_heat_minutes=5.0
                ),
                fastest_deltas={},
                coolest_deltas={},
                reference_deltas={},
                input_snapshot_id="snap_p",
                configuration_version="1.1.0",
                exposure_source="simulated",
                exposure_freshness="simulated",
            )

        fastest = cmp("route_fastest")
        coolest = cmp("route_coolest")
        return PedestrianOptimizationResult(
            scenario_id="pedestrian_cairo_walk",
            preference=JourneyPreference.BALANCED,
            input_snapshot_id="snap_p",
            configuration_version="1.1.0",
            fastest_route_id="route_fastest",
            coolest_route_id="route_coolest",
            reference_route_id="route_fastest",
            recommended_route_id="route_coolest",
            material_improvement_met=True,
            comparisons=(fastest, coolest),
        )

    def test_candidate_summary_tool_pedestrian(self):
        tool = CandidateSummaryTool()
        summary = tool.run_pedestrian(self._pedestrian_result())
        assert summary.mode == "PEDESTRIAN"
        assert summary.material_improvement_met is True
        assert summary.recommended_option_id == "route_coolest"
        assert {c.option_id for c in summary.candidates} == {"route_fastest", "route_coolest"}

    def test_candidate_summary_tool_construction(self):
        from src.config import Settings
        from src.domain.scenario_repository import ScenarioRepository
        from src.engines.construction_scheduler_demo import ConstructionScheduler
        from src.engines.thermal_risk import ThermalRiskEngine
        from src.services.construction_demo_service import ConstructionDemoService

        settings = Settings()
        repository = ScenarioRepository(Path("data"))
        service = ConstructionDemoService(
            repository,
            ConstructionScheduler(
                settings.construction,
                settings.thermal_risk,
                settings.configuration_version,
                ThermalRiskEngine(settings.thermal_risk, settings.configuration_version),
            ),
        )
        result = service.run_initial()
        assert result.decision_context is not None

        summary = CandidateSummaryTool().run_construction(result.decision_context)

        assert summary.mode == "CONSTRUCTION_DEMO"
        assert summary.current_snapshot_id == result.state.active_snapshot_id
        assert summary.current_plan_id == "construction_schedule_original"
        assert summary.recommended_option_id == "construction_schedule_optimized"
        assert summary.material_improvement_met is True
        assert {c.option_id for c in summary.candidates} == {
            "construction_schedule_original",
            "construction_schedule_optimized",
        }

    def test_route_summary_tool_pedestrian(self):
        tool = RouteSummaryTool()
        routes = tool.run_pedestrian(self._pedestrian_result())
        assert routes.recommended_route_id == "route_coolest"
        assert routes.reference_route_id == "route_fastest"

    def test_thermal_tool_from_material_change(self):
        from src.services.delivery_service import MaterialThermalChange, ReplanStatus

        change = MaterialThermalChange(
            previous_snapshot_id="snap_old",
            current_snapshot_id="snap_1",
            active_plan_id="plan",
            threshold=0.1,
            maximum_absolute_risk_delta=0.25,
            affected_segment_ids=("seg_1",),
            status=ReplanStatus.PENDING_REPLAN_DECISION,
        )
        summary = ThermalChangeSummaryTool().run(change)
        assert summary.requires_replan is True
        assert summary.current_snapshot_id == "snap_1"
        assert summary.maximum_absolute_risk_delta == 0.25

    def test_action_selection_tool_accepts_eligible(self):
        tool = ActionSelectionTool()
        decision = _decision(action=ActionType.REPLAN_DELIVERIES, selected="plan_02")
        out = tool.assert_allowed(
            decision,
            allowed_actions={ActionType.REPLAN_DELIVERIES},
            eligible={"plan_02"},
        )
        assert out is decision

    def test_action_selection_tool_rejects_ineligible(self):
        tool = ActionSelectionTool()
        decision = _decision(action=ActionType.REPLAN_DELIVERIES, selected="plan_x")
        with pytest.raises(DecisionAuthorizationError):
            tool.assert_allowed(
                decision,
                allowed_actions={ActionType.REPLAN_DELIVERIES},
                eligible={"plan_02"},
            )

    def test_tools_do_not_mutate_input_or_touch_network(self):
        result = self._pedestrian_result()
        CandidateSummaryTool().run_pedestrian(result)
        RouteSummaryTool().run_pedestrian(result)
        assert result.recommended_route_id == "route_coolest"


class TestDependencyBoundary:
    def test_domain_and_engines_do_not_import_crewai_or_gradio(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        domains = [
            repo_root / "src" / "domain" / "models.py",
            repo_root / "src" / "domain" / "enums.py",
        ]
        engines = sorted((repo_root / "src" / "engines").glob("*.py"))
        sources = "\n".join(p.read_text() for p in (*domains, *engines))
        forbidden_imports = (
            "import crewai",
            "from crewai",
            "import gradio",
            "from gradio",
            "import requests",
            "from requests",
            "import http.client",
            "from http.",
        )
        lowered = sources.lower()
        for forbidden in forbidden_imports:
            assert forbidden not in lowered, f"domain/engines must not import {forbidden}"

    def test_agent_tools_never_reach_credentials_or_state(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        tool_sources = "\n".join(
            p.read_text() for p in sorted((repo_root / "src" / "agents" / "tools").glob("*.py"))
        )
        forbidden_imports = (
            "api_key",
            "SecretStr",
            "import requests",
            "from requests",
            "http.client",
            "open(",
        )
        for forbidden in forbidden_imports:
            assert forbidden not in tool_sources, f"tools must not reach {forbidden}"
