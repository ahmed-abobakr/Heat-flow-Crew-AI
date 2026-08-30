"""HF-13 tests: the decision executor connects the pipeline to both replan flows.

Covers the delivery and pedestrian primary-mode integrations through the
HF-12 policy layer: accepted SELECT/REPLAN application, KEEP_CURRENT_PLAN,
rejected outcomes, stale contexts, and duplicate-idempotent application. All
tests are offline and use the deterministic fallback (no LLM / CrewAI).
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from src.agents.crew import DecisionPipeline, DecisionSource
from src.agents.tools.optimization_tools import (
    CandidateSetSummary,
    CandidateSummary,
    CandidateSummaryTool,
)
from src.config import Settings
from src.domain.enums import ActionType, DecisionMode, JourneyPreference, PolicyReasonCode
from src.domain.models import AgentDecision
from src.domain.scenario_repository import ScenarioRepository
from src.engines.delivery_constraints import DeliveryConstraintValidator
from src.engines.delivery_optimizer import DeliveryOptimizer
from src.engines.pedestrian_optimizer import PedestrianOptimizer
from src.engines.route_exposure import RouteExposureEngine
from src.policies.action_policy import ActionPolicyValidator
from src.providers.routing.demo import DemoRoutingProvider
from src.providers.thermal.mock import MockThermalProvider
from src.services.decision_executor import DecisionExecutor
from src.services.delivery_baseline_service import DeliveryBaselineService
from src.services.delivery_optimization_service import DeliveryOptimizationService
from src.services.delivery_service import (
    AuthorizedPlanApplication,
    DeliveryService,
)
from src.services.pedestrian_service import (
    AuthorizedRouteApplication,
    PedestrianService,
)

REPOSITORY = Path("data")


def _settings() -> Settings:
    return Settings()


def _delivery_service(
    with_providers: bool = False,
) -> tuple[DeliveryService, ScenarioRepository]:
    settings = _settings()
    repository = ScenarioRepository(REPOSITORY)
    optimization_service = DeliveryOptimizationService(
        DeliveryBaselineService(
            repository,
            DeliveryConstraintValidator(settings.delivery, settings.configuration_version),
        ),
        DeliveryOptimizer(settings.delivery, settings.configuration_version),
    )
    service = DeliveryService(
        optimization_service,
        RouteExposureEngine(settings.thermal_risk, settings.configuration_version),
        settings.thermal_risk,
        *(  # providers (optional)
            (MockThermalProvider(repository), DemoRoutingProvider(repository))
            if with_providers
            else ()
        ),
    )
    return service, repository


def _pedestrian_service(
    with_providers: bool = False,
) -> tuple[PedestrianService, ScenarioRepository]:
    settings = _settings()
    repository = ScenarioRepository(REPOSITORY)
    service = PedestrianService(
        repository,
        RouteExposureEngine(settings.thermal_risk, settings.configuration_version),
        PedestrianOptimizer(settings.pedestrian, settings.configuration_version),
        *(  # providers (optional)
            (MockThermalProvider(repository), DemoRoutingProvider(repository))
            if with_providers
            else ()
        ),
    )
    return service, repository


def _executor(
    delivery: DeliveryService | None = None, pedestrian: PedestrianService | None = None
) -> DecisionExecutor:
    return DecisionExecutor(
        DecisionPipeline(ActionPolicyValidator()),
        delivery_service=delivery,
        pedestrian_service=pedestrian,
    )


class TestDeliveryExecutor:
    def test_initial_delivery_select_applies_an_accepted_replan(self) -> None:
        service, repository = _delivery_service()
        executor = _executor(delivery=service)
        result = service.run_initial(
            repository.load_thermal_snapshot("delivery_thermal_initial")
        )

        applied = executor.decide_delivery(result.state, result.decision_context)

        assert applied.decision.source is DecisionSource.DETERMINISTIC_FALLBACK
        assert applied.decision.policy_result.accepted
        assert applied.decision.policy_result.decision.action is ActionType.REPLAN_DELIVERIES
        assert applied.applied
        assert applied.state.active_plan_id == "delivery_plan_cooler"
        assert applied.decision.policy_result.current_snapshot_id == result.state.active_snapshot.id
        assert any(event.stage == "plan_application" for event in applied.events)

    def test_delivery_duplicate_accepted_decision_is_an_idempotent_noop(self) -> None:
        service, repository = _delivery_service()
        executor = _executor(delivery=service)
        result = service.run_initial(
            repository.load_thermal_snapshot("delivery_thermal_initial")
        )

        first = executor.decide_delivery(result.state, result.decision_context)
        assert first.applied
        # Applying the exact same accepted decision id again is a no-op.
        same_authorization = AuthorizedPlanApplication(
            decision_id=first.decision.policy_result.decision.decision_id,
            accepted=True,
            action=ActionType.REPLAN_DELIVERIES,
            input_snapshot_id=first.decision.policy_result.current_snapshot_id,
            candidate_context_id=first.decision.policy_result.candidate_context_id,
            selected_plan_id=first.decision.policy_result.decision.selected_option_id,
        )
        duplicate = service.apply_authorized_plan(
            first.state, result.decision_context, same_authorization
        )
        assert not duplicate.applied
        assert duplicate.events == ()
        assert first.state.applied_decision_ids.count(
            first.decision.policy_result.decision.decision_id
        ) == 1

    def test_delivery_keep_current_is_accepted_and_preserves_active_plan(self) -> None:
        service, repository = _delivery_service()
        result = service.run_initial(
            repository.load_thermal_snapshot("delivery_thermal_initial")
        )

        def producer(summary):
            return AgentDecision(
                decision_id="decision_keep",
                mode=DecisionMode.DELIVERY,
                action=ActionType.KEEP_CURRENT_PLAN,
                reason="No material improvement; preserving the active plan.",
                requires_replan=False,
                input_snapshot_id=summary.current_snapshot_id,
            )

        pipeline = DecisionPipeline(ActionPolicyValidator(), decision_producer=producer)
        executor = DecisionExecutor(pipeline, delivery_service=service)
        decision = executor.decide_delivery(result.state, result.decision_context)

        assert decision.decision.policy_result.accepted
        assert decision.decision.policy_result.decision.action is ActionType.KEEP_CURRENT_PLAN
        assert decision.applied
        assert decision.state.active_plan_id == result.state.active_plan_id
        assert any(event.status == "no_action" for event in decision.events)

    def test_delivery_rejected_outcome_changes_nothing(self) -> None:
        service, repository = _delivery_service()
        result = service.run_initial(
            repository.load_thermal_snapshot("delivery_thermal_initial")
        )

        def producer(_summary):
            return AgentDecision(
                decision_id="decision_bad",
                mode=DecisionMode.DELIVERY,
                action=ActionType.REPLAN_DELIVERIES,
                reason="stale agent output",
                requires_replan=True,
                input_snapshot_id="not_the_current_snapshot",
                selected_option_id="delivery_plan_cooler",
            )

        pipeline = DecisionPipeline(
            ActionPolicyValidator(), decision_producer=producer
        )
        executor = DecisionExecutor(pipeline, delivery_service=service)
        decision = executor.decide_delivery(result.state, result.decision_context)

        assert not decision.decision.policy_result.accepted
        assert PolicyReasonCode.STALE_SNAPSHOT in decision.decision.policy_result.reason_codes
        assert not decision.applied
        assert decision.state is result.state

    def test_delivery_stale_context_is_not_applied(self) -> None:
        service, repository = _delivery_service()
        executor = _executor(delivery=service)
        result = service.run_initial(
            repository.load_thermal_snapshot("delivery_thermal_initial")
        )
        # Decide against the initial context, then present a state that has
        # advanced to a different snapshot/context.
        advanced = result.state.model_copy(
            update={"active_snapshot": repository.load_thermal_snapshot("delivery_thermal_changed")}
        )

        decision = executor.decide_delivery(advanced, result.decision_context)

        assert not decision.applied
        assert decision.state is advanced

    def test_delivery_replan_flow_reapplies_after_material_change(self) -> None:
        """Initial selection, then a material thermal change re-decides/re-plans."""
        service, repository = _delivery_service()
        executor = _executor(delivery=service)
        initial = service.run_initial(
            repository.load_thermal_snapshot("delivery_thermal_initial")
        )

        first = executor.decide_delivery(initial.state, initial.decision_context)
        assert first.applied
        assert first.state.active_plan_id == "delivery_plan_cooler"

        changed = service.evaluate_thermal_change(
            first.state, repository.load_thermal_snapshot("delivery_thermal_changed")
        )
        assert changed.decision_context is not None
        second = executor.decide_delivery(changed.state, changed.decision_context)

        assert second.decision.policy_result.accepted
        assert second.applied
        assert second.state.active_plan_id == "delivery_plan_replanned"
        # After applying the replan the applied decision-id registry grows.
        assert first.state.applied_decision_ids
        assert len(second.state.applied_decision_ids) == len(first.state.applied_decision_ids) + 1


class TestPedestrianExecutor:
    def test_initial_pedestrian_select_applies_accepted_route(self) -> None:
        service, repository = _pedestrian_service()
        executor = _executor(pedestrian=service)
        result = service.run_initial(
            JourneyPreference.BALANCED,
            repository.load_thermal_snapshot("pedestrian_thermal_initial"),
        )

        decision = executor.decide_pedestrian(result.state, result.optimization)

        assert decision.decision.policy_result.accepted
        assert decision.applied
        assert decision.state.reference_route_id is not None
        assert decision.state.applied_decision_ids
        assert any(event.stage == "route_application" for event in decision.events)

    def test_pedestrian_duplicate_accepted_decision_is_idempotent(self) -> None:
        service, repository = _pedestrian_service()
        executor = _executor(pedestrian=service)
        result = service.run_initial(
            JourneyPreference.BALANCED,
            repository.load_thermal_snapshot("pedestrian_thermal_initial"),
        )

        first = executor.decide_pedestrian(result.state, result.optimization)
        assert first.applied
        same_authorization = AuthorizedRouteApplication(
            decision_id=first.decision.policy_result.decision.decision_id,
            accepted=True,
            action=ActionType.REPLAN_PEDESTRIAN_ROUTE,
            input_snapshot_id=first.decision.policy_result.current_snapshot_id,
            candidate_context_id=first.decision.policy_result.candidate_context_id,
            selected_route_id=first.decision.policy_result.decision.selected_option_id,
        )
        duplicate = service.apply_authorized_route(
            first.state, result.optimization, same_authorization
        )
        assert not duplicate.applied
        assert duplicate.events == ()
        assert first.state.applied_decision_ids.count(
            first.decision.policy_result.decision.decision_id
        ) == 1

    def test_pedestrian_keep_current_is_accepted(self) -> None:
        service, repository = _pedestrian_service()

        def producer(summary):
            return AgentDecision(
                decision_id="decision_keep",
                mode=DecisionMode.PEDESTRIAN,
                action=ActionType.KEEP_CURRENT_PLAN,
                reason="No material improvement; preserving the active route.",
                requires_replan=False,
                input_snapshot_id=summary.current_snapshot_id,
            )

        pipeline = DecisionPipeline(ActionPolicyValidator(), decision_producer=producer)
        executor = DecisionExecutor(pipeline, pedestrian_service=service)
        result = service.run_initial(
            JourneyPreference.BALANCED,
            repository.load_thermal_snapshot("pedestrian_thermal_initial"),
        )

        decision = executor.decide_pedestrian(result.state, result.optimization)

        assert decision.decision.policy_result.accepted
        assert decision.decision.policy_result.decision.action is ActionType.KEEP_CURRENT_PLAN
        assert decision.applied
        assert decision.state.reference_route_id == result.state.reference_route_id
        assert any(event.status == "no_action" for event in decision.events)

    def test_pedestrian_rejected_outcome_changes_nothing(self) -> None:
        service, repository = _pedestrian_service()
        result = service.run_initial(
            JourneyPreference.BALANCED,
            repository.load_thermal_snapshot("pedestrian_thermal_initial"),
        )

        def producer(summary):
            return AgentDecision(
                decision_id="decision_bad",
                mode=DecisionMode.PEDESTRIAN,
                action=ActionType.REPLAN_PEDESTRIAN_ROUTE,
                reason="stale agent output",
                requires_replan=True,
                input_snapshot_id="not_the_current_snapshot",
                selected_option_id="walk_route_coolest",
            )

        pipeline = DecisionPipeline(ActionPolicyValidator(), decision_producer=producer)
        executor = DecisionExecutor(pipeline, pedestrian_service=service)
        decision = executor.decide_pedestrian(result.state, result.optimization)

        assert not decision.decision.policy_result.accepted
        assert PolicyReasonCode.STALE_SNAPSHOT in decision.decision.policy_result.reason_codes
        assert not decision.applied
        assert decision.state is result.state

    def test_pedestrian_stale_context_is_rejected_at_the_application_seam(self) -> None:
        service, repository = _pedestrian_service()
        result = service.run_initial(
            JourneyPreference.BALANCED,
            repository.load_thermal_snapshot("pedestrian_thermal_initial"),
        )

        stale = AuthorizedRouteApplication(
            decision_id="decision_stale",
            accepted=True,
            action=ActionType.REPLAN_PEDESTRIAN_ROUTE,
            input_snapshot_id="pedestrian_thermal_changed",
            candidate_context_id="mismatched_context",
        )

        with pytest.raises(ValueError, match="stale_pedestrian_decision_context"):
            service.apply_authorized_route(result.state, result.optimization, stale)


class TestExecutorGuards:
    def test_missing_service_is_a_safe_no_apply(self) -> None:
        service, repository = _delivery_service()
        executor = _executor(delivery=None)
        result = service.run_initial(
            repository.load_thermal_snapshot("delivery_thermal_initial")
        )

        decision = executor.decide_delivery(result.state, result.decision_context)

        assert decision.decision.policy_result.accepted
        assert not decision.applied
        assert decision.state is result.state


class _NoImprovementSummaryTool(CandidateSummaryTool):
    """A candidate tool that reports no material improvement for the below-threshold case."""

    def __init__(self, inner: CandidateSummaryTool) -> None:
        self._inner = inner

    def run_delivery(self, context):
        summary = self._inner.run_delivery(context)
        return summary.model_copy(update={"material_improvement_met": False})

    def run_pedestrian(self, result):
        summary = self._inner.run_pedestrian(result)
        return summary.model_copy(update={"material_improvement_met": False})


class TestPolicyThresholdRejection:
    def test_below_material_improvement_rejects_and_changes_nothing(self) -> None:
        """A replan below the improvement threshold is not a successful decision."""
        service, repository = _delivery_service()
        result = service.run_initial(
            repository.load_thermal_snapshot("delivery_thermal_initial")
        )

        def producer(summary):
            return AgentDecision(
                decision_id="decision_forced_replan",
                mode=DecisionMode.DELIVERY,
                action=ActionType.REPLAN_DELIVERIES,
                reason="Forced replan attempt below the improvement threshold.",
                requires_replan=True,
                input_snapshot_id=summary.current_snapshot_id,
                selected_option_id=summary.recommended_option_id,
            )

        pipeline = DecisionPipeline(ActionPolicyValidator(), decision_producer=producer)
        executor = DecisionExecutor(
            pipeline,
            delivery_service=service,
            candidate_tool=_NoImprovementSummaryTool(CandidateSummaryTool()),
        )
        decision = executor.decide_delivery(result.state, result.decision_context)

        assert not decision.decision.policy_result.accepted
        assert (
            PolicyReasonCode.BELOW_MATERIAL_IMPROVEMENT
            in decision.decision.policy_result.reason_codes
        )
        assert not decision.applied
        assert decision.state is result.state
        assert decision.state.active_plan_id == result.state.active_plan_id


class TestPedestrianContextFormat:
    def test_candidate_context_id_is_a_valid_stable_id(self) -> None:
        """The pedestrian candidate_context_id must satisfy the StableId pattern."""
        import re

        pattern = r"^[a-z0-9_]+$"
        service, repository = _pedestrian_service()
        result = service.run_initial(
            JourneyPreference.BALANCED,
            repository.load_thermal_snapshot("pedestrian_thermal_initial"),
        )

        assert result.state.candidate_context_id is not None
        assert re.match(pattern, result.state.candidate_context_id)


class TestDecisionPipelineIds:
    def test_default_pipeline_produces_unique_decision_ids(self) -> None:
        """Repeated decisions must not reuse the same auto decision id."""
        pipeline = DecisionPipeline(ActionPolicyValidator())

        def summary(index):
            return CandidateSetSummary(
                mode="DELIVERY",
                current_snapshot_id="snapshot_a",
                candidate_context_id="ctx",
                current_plan_id="plan_a",
                recommended_option_id="plan_b",
                material_improvement_met=True,
                candidates=(
                    CandidateSummary(
                        option_id="plan_a", label="plan_a", eligible=True, rank=2
                    ),
                    CandidateSummary(
                        option_id="plan_b", label="plan_b", eligible=True, rank=1
                    ),
                ),
            )

        ids = {
            pipeline._next_auto_decision_id() for _ in range(5)
        }
        assert len(ids) == 5


class TestPedestrianSeamIdempotency:
    def test_seam_duplicate_application_is_a_noop_on_fresh_state(self) -> None:
        """Applying the same accepted decision twice at the seam is idempotent."""
        from collections import Counter

        service, repository = _pedestrian_service()
        result = service.run_initial(
            JourneyPreference.BALANCED,
            repository.load_thermal_snapshot("pedestrian_thermal_initial"),
        )

        first = service.apply_authorized_route(
            result.state,
            result.optimization,
            AuthorizedRouteApplication(
                decision_id="decision_dup",
                accepted=True,
                action=ActionType.REPLAN_PEDESTRIAN_ROUTE,
                input_snapshot_id=result.state.active_snapshot_id,
                candidate_context_id=result.state.candidate_context_id,
                selected_route_id=result.optimization.recommended_route_id,
            ),
        )
        assert first.applied

        second = service.apply_authorized_route(
            first.state,
            result.optimization,
            AuthorizedRouteApplication(
                decision_id="decision_dup",
                accepted=True,
                action=ActionType.REPLAN_PEDESTRIAN_ROUTE,
                input_snapshot_id=first.state.active_snapshot_id,
                candidate_context_id=first.state.candidate_context_id,
                selected_route_id=result.optimization.recommended_route_id,
            ),
        )
        assert not second.applied
        assert second.events == ()
        assert Counter(first.state.applied_decision_ids)["decision_dup"] == 1


class TestDeliveryExecutorProviders:
    def test_initial_and_replan_through_mocked_providers(self) -> None:
        """Full provider path: initial select, then a mocked material change replans."""
        service, repository = _delivery_service(with_providers=True)
        executor = _executor(delivery=service)

        initial = asyncio.run(service.run_initial_from_providers())
        first = executor.decide_delivery(initial.state, initial.decision_context)
        assert first.decision.policy_result.accepted
        assert first.applied
        assert first.state.active_plan_id == "delivery_plan_cooler"
        assert any(event.stage == "plan_application" for event in first.events)

        thermal = service._thermal_provider
        assert isinstance(thermal, MockThermalProvider)
        thermal._snapshot_id = "delivery_thermal_changed"
        changed = asyncio.run(service.evaluate_thermal_change_from_providers(first.state))
        assert changed.decision_context is not None
        assert changed.state.active_snapshot.id == "delivery_thermal_changed"

        second = executor.decide_delivery(changed.state, changed.decision_context)
        assert second.decision.policy_result.accepted
        assert second.applied
        assert second.state.active_plan_id == "delivery_plan_replanned"
        assert len(second.state.applied_decision_ids) == len(first.state.applied_decision_ids) + 1


class TestPedestrianExecutorProviders:
    def test_initial_and_reeval_through_mocked_providers(self) -> None:
        """Full provider path: initial select, then a mocked hotspot change updates."""
        service, repository = _pedestrian_service(with_providers=True)
        executor = _executor(pedestrian=service)

        initial = asyncio.run(
            service.run_initial_from_providers(JourneyPreference.BALANCED)
        )
        first = executor.decide_pedestrian(initial.state, initial.optimization)
        assert first.decision.policy_result.accepted
        assert first.applied
        assert first.state.reference_route_id is not None

        thermal = service._thermal_provider
        assert isinstance(thermal, MockThermalProvider)
        thermal._snapshot_id = "pedestrian_thermal_changed"
        reeval = asyncio.run(
            service.reevaluate_from_providers(first.state, service.new_session())
        )
        assert reeval.state.active_snapshot_id == "pedestrian_thermal_changed"

        second = executor.decide_pedestrian(reeval.state, reeval.optimization)
        assert second.decision.policy_result.accepted
        assert second.applied
        assert len(second.state.applied_decision_ids) == len(
            first.state.applied_decision_ids
        ) + 1

    def test_route_application_event_timestamp_is_deterministic(self) -> None:
        """The pedestrian application event uses the snapshot timestamp, not now()."""
        service, repository = _pedestrian_service(with_providers=True)
        executor = _executor(pedestrian=service)
        result = asyncio.run(
            service.run_initial_from_providers(JourneyPreference.BALANCED)
        )

        decision = executor.decide_pedestrian(result.state, result.optimization)

        assert decision.applied
        event = next(e for e in decision.events if e.stage == "route_application")
        assert event.timestamp == result.state.active_snapshot_retrieved_at
        assert event.timestamp is not None
