import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from src.config import Settings
from src.domain.enums import ActionType
from src.domain.scenario_repository import ScenarioRepository
from src.engines.delivery_constraints import DeliveryConstraintValidator
from src.engines.delivery_optimizer import DeliveryOptimizer
from src.engines.route_exposure import RouteExposureEngine
from src.providers.routing.demo import DemoRoutingProvider
from src.providers.status import (
    ProviderError,
    ProviderOutcome,
    ProviderResource,
    ProviderResult,
    ProviderStatus,
)
from src.providers.thermal.mock import MockThermalProvider
from src.services.delivery_baseline_service import DeliveryBaselineService
from src.services.delivery_optimization_service import DeliveryOptimizationService
from src.services.delivery_service import (
    AuthorizedPlanApplication,
    ComparisonDataStatus,
    DeliveryService,
    DeliveryWorkflowError,
    ReplanStatus,
)


class _LiveThermalProvider:
    def __init__(self, snapshot) -> None:
        self._snapshot = snapshot

    async def get_conditions(self, coordinates, interval):
        return ProviderResult(
            self._snapshot,
            ProviderStatus(
                "fortyguard",
                ProviderResource.THERMAL,
                ProviderOutcome.LIVE,
                "Live thermal data",
                1,
                1,
            ),
        )


class _MalformedThermalProvider:
    async def get_conditions(self, coordinates, interval):
        return ProviderResult(
            "not_a_thermal_snapshot",
            ProviderStatus(
                "fortyguard",
                ProviderResource.THERMAL,
                ProviderOutcome.LIVE,
                "Live thermal data",
                1,
                1,
            ),
        )


class _LiveRoutingProvider:
    def __init__(self, repository) -> None:
        self._demo = DemoRoutingProvider(repository)

    async def get_routes(self, origin, destination, mode, alternatives, waypoints=None):
        result = await self._demo.get_routes(origin, destination, mode, alternatives, waypoints)
        return ProviderResult(
            result.value,
            ProviderStatus(
                "external_routing",
                ProviderResource.ROUTING,
                ProviderOutcome.LIVE,
                "Live route geometry",
                1,
                1,
            ),
        )


class _FailingProvider:
    async def get_conditions(self, coordinates, interval):
        raise ProviderError("provider_timeout")

    async def get_routes(self, origin, destination, mode, alternatives, waypoints=None):
        raise ProviderError("provider_timeout")


def _service() -> tuple[DeliveryService, ScenarioRepository]:
    settings = Settings(_env_file=None)
    repository = ScenarioRepository(Path("data"))
    optimization_service = DeliveryOptimizationService(
        DeliveryBaselineService(
            repository,
            DeliveryConstraintValidator(settings.delivery, settings.configuration_version),
        ),
        DeliveryOptimizer(settings.delivery, settings.configuration_version),
    )
    return (
        DeliveryService(
            optimization_service,
            RouteExposureEngine(settings.thermal_risk, settings.configuration_version),
            settings.thermal_risk,
        ),
        repository,
    )


def test_initial_delivery_workflow_creates_pending_context() -> None:
    service, repository = _service()

    result = service.run_initial(repository.load_thermal_snapshot("delivery_thermal_initial"))

    assert result.replan_status is ReplanStatus.INITIAL_EVALUATION
    assert result.state.active_plan_id == "delivery_plan_baseline"
    assert result.decision_context is not None
    assert result.decision_context.recommended_plan_id == "delivery_plan_cooler"
    assert len(result.decision_context.comparisons) == 3
    assert [event.stage for event in result.events] == ["scenario", "scoring", "optimization"]


def test_material_change_creates_new_pending_replan_context() -> None:
    service, repository = _service()
    initial = service.run_initial(repository.load_thermal_snapshot("delivery_thermal_initial"))
    state = initial.state.model_copy(update={"active_plan_id": "delivery_plan_cooler"})

    result = service.evaluate_thermal_change(
        state, repository.load_thermal_snapshot("delivery_thermal_changed")
    )

    assert result.replan_status is ReplanStatus.PENDING_REPLAN_DECISION
    assert result.material_change is not None
    assert result.material_change.requires_replan
    assert result.decision_context is not None
    assert result.decision_context.recommended_plan_id == "delivery_plan_replanned"
    assert result.state.active_snapshot.id == "delivery_thermal_changed"
    assert result.state.previous_comparisons == initial.state.active_comparisons


def test_minor_change_preserves_state_without_rescoring_context() -> None:
    service, repository = _service()
    initial = service.run_initial(repository.load_thermal_snapshot("delivery_thermal_changed"))
    state = initial.state.model_copy(update={"active_plan_id": "delivery_plan_replanned"})

    result = service.evaluate_thermal_change(
        state, repository.load_thermal_snapshot("delivery_thermal_minor_change")
    )

    assert result.replan_status is ReplanStatus.NO_REPLAN_REQUIRED
    assert result.decision_context is None
    assert result.state.active_plan_id == state.active_plan_id
    assert result.state.active_snapshot.id == "delivery_thermal_minor_change"
    assert result.state.candidate_context_id != state.candidate_context_id
    assert result.state.previous_comparisons == state.active_comparisons
    assert result.state.active_comparisons == state.active_comparisons
    assert result.state.comparison_data_status is ComparisonDataStatus.CARRIED_FORWARD
    assert all(
        comparison.input_snapshot_id == "delivery_thermal_changed"
        for comparison in result.state.active_comparisons
    )
    assert result.material_change is not None
    assert not result.material_change.requires_replan


def test_change_rejects_snapshot_from_another_scenario() -> None:
    service, repository = _service()
    initial = service.run_initial(repository.load_thermal_snapshot("delivery_thermal_initial"))

    with pytest.raises(DeliveryWorkflowError, match="thermal_snapshot_not_declared"):
        service.evaluate_thermal_change(
            initial.state, repository.load_thermal_snapshot("pedestrian_thermal_initial")
        )


def test_provider_run_records_thermal_and_routing_statuses() -> None:
    service, repository = _service()
    service._thermal_provider = MockThermalProvider(repository)
    service._routing_provider = DemoRoutingProvider(repository)

    result = asyncio.run(service.run_initial_from_providers())

    assert {status.resource for status in result.provider_statuses} == {"thermal", "routing"}
    assert {event.stage for event in result.events} >= {"thermal_provider", "routing_provider"}


def test_live_provider_snapshot_is_normalized_to_the_delivery_context() -> None:
    service, repository = _service()
    fixture = repository.load_thermal_snapshot("delivery_thermal_initial")
    conditions = tuple(
        item.model_copy(update={"source": "fortyguard", "freshness": "live"})
        for item in fixture.conditions
    )
    live_snapshot = fixture.model_copy(
        update={
            "scenario_id": "live_thermal",
            "source": "fortyguard",
            "freshness": "live",
            "conditions": conditions,
        }
    )
    service._thermal_provider = _LiveThermalProvider(live_snapshot)
    service._routing_provider = DemoRoutingProvider(repository)

    result = asyncio.run(service.run_initial_from_providers())

    assert result.state.active_snapshot.scenario_id == "delivery_cairo_morning"
    assert result.provider_statuses[0].outcome == "live"


def test_provider_errors_use_deterministic_fixture_fallbacks() -> None:
    service, _ = _service()
    failing = _FailingProvider()
    service._thermal_provider = failing
    service._routing_provider = failing

    result = asyncio.run(service.run_initial_from_providers())

    assert all(status.outcome == "fallback_simulated" for status in result.provider_statuses)
    assert result.state.active_snapshot.freshness.value == "simulated"


def test_session_caches_simulated_provider_responses() -> None:
    service, repository = _service()
    thermal = MockThermalProvider(repository)
    routing = DemoRoutingProvider(repository)
    thermal.get_conditions = AsyncMock(wraps=thermal.get_conditions)
    routing.get_routes = AsyncMock(wraps=routing.get_routes)
    service._thermal_provider = thermal
    service._routing_provider = routing
    session = service.new_session()

    asyncio.run(service.run_initial_from_providers(session))
    asyncio.run(service.run_initial_from_providers(session))

    assert thermal.get_conditions.await_count == 1
    assert routing.get_routes.await_count == 3


def test_session_caches_live_provider_responses_and_labels_cache_hits() -> None:
    service, repository = _service()
    fixture = repository.load_thermal_snapshot("delivery_thermal_initial")
    live_snapshot = fixture.model_copy(
        update={
            "scenario_id": "live_thermal",
            "source": "fortyguard",
            "freshness": "live",
            "conditions": tuple(
                item.model_copy(update={"source": "fortyguard", "freshness": "live"})
                for item in fixture.conditions
            ),
        }
    )
    thermal = _LiveThermalProvider(live_snapshot)
    routing = _LiveRoutingProvider(repository)
    thermal.get_conditions = AsyncMock(wraps=thermal.get_conditions)
    routing.get_routes = AsyncMock(wraps=routing.get_routes)
    service._thermal_provider = thermal
    service._routing_provider = routing
    session = service.new_session()

    asyncio.run(service.run_initial_from_providers(session))
    cached = asyncio.run(service.run_initial_from_providers(session))

    assert thermal.get_conditions.await_count == 1
    assert routing.get_routes.await_count == 3
    assert {status.outcome for status in cached.provider_statuses} == {"cached"}


def test_session_cache_isolated_between_provider_instances() -> None:
    service, repository = _service()
    fixture = repository.load_thermal_snapshot("delivery_thermal_initial")
    first = _LiveThermalProvider(fixture)
    second = _LiveThermalProvider(fixture)
    first.get_conditions = AsyncMock(wraps=first.get_conditions)
    second.get_conditions = AsyncMock(wraps=second.get_conditions)
    service._routing_provider = DemoRoutingProvider(repository)
    session = service.new_session()

    service._thermal_provider = first
    asyncio.run(service.run_initial_from_providers(session))
    service._thermal_provider = second
    asyncio.run(service.run_initial_from_providers(session))

    assert first.get_conditions.await_count == 1
    assert second.get_conditions.await_count == 1


def test_malformed_thermal_provider_response_uses_fixture_fallback() -> None:
    service, repository = _service()
    service._thermal_provider = _MalformedThermalProvider()
    service._routing_provider = DemoRoutingProvider(repository)

    result = asyncio.run(service.run_initial_from_providers())

    assert result.provider_statuses[0].outcome == "fallback_simulated"
    assert result.state.active_snapshot.freshness.value == "simulated"


def test_minor_change_scores_only_the_active_route_when_metadata_has_no_affected_plans() -> None:
    service, repository = _service()
    engine = service._exposure_engine
    assert engine is not None
    spy = Mock(wraps=engine)
    service._exposure_engine = spy
    session = service.new_session()
    initial = service.run_initial(
        repository.load_thermal_snapshot("delivery_thermal_changed"), session
    )
    state = initial.state.model_copy(update={"active_plan_id": "delivery_plan_replanned"})

    service.evaluate_thermal_change(
        state, repository.load_thermal_snapshot("delivery_thermal_minor_change"), session
    )

    assert spy.score_route.call_count == 4


def test_authorized_plan_application_is_current_and_idempotent() -> None:
    service, repository = _service()
    initial = service.run_initial(repository.load_thermal_snapshot("delivery_thermal_initial"))
    assert initial.decision_context is not None
    authorization = AuthorizedPlanApplication(
        decision_id="decision_01",
        accepted=True,
        action=ActionType.REPLAN_DELIVERIES,
        input_snapshot_id=initial.state.active_snapshot.id,
        candidate_context_id=initial.state.candidate_context_id,
        selected_plan_id="delivery_plan_cooler",
    )

    applied = service.apply_authorized_plan(initial.state, initial.decision_context, authorization)
    duplicate = service.apply_authorized_plan(
        applied.state, initial.decision_context, authorization
    )

    assert applied.applied
    assert applied.state.active_plan_id == "delivery_plan_cooler"
    assert not duplicate.applied
    assert duplicate.events == ()


def test_authorized_plan_application_rejects_a_stale_context() -> None:
    service, repository = _service()
    initial = service.run_initial(repository.load_thermal_snapshot("delivery_thermal_initial"))
    assert initial.decision_context is not None
    authorization = AuthorizedPlanApplication(
        decision_id="decision_02",
        accepted=True,
        action=ActionType.REPLAN_DELIVERIES,
        input_snapshot_id="delivery_thermal_changed",
        candidate_context_id=initial.state.candidate_context_id,
        selected_plan_id="delivery_plan_cooler",
    )

    with pytest.raises(DeliveryWorkflowError, match="stale_delivery_decision_context"):
        service.apply_authorized_plan(initial.state, initial.decision_context, authorization)


def test_authorized_no_action_keeps_the_active_plan() -> None:
    service, repository = _service()
    initial = service.run_initial(repository.load_thermal_snapshot("delivery_thermal_initial"))
    assert initial.decision_context is not None
    authorization = AuthorizedPlanApplication(
        decision_id="decision_03",
        accepted=True,
        action=ActionType.KEEP_CURRENT_PLAN,
        input_snapshot_id=initial.state.active_snapshot.id,
        candidate_context_id=initial.state.candidate_context_id,
    )

    result = service.apply_authorized_plan(initial.state, initial.decision_context, authorization)

    assert result.applied
    assert result.state.active_plan_id == "delivery_plan_baseline"
    assert result.events[0].status == "no_action"


def test_segment_shape_mismatch_is_an_insufficient_thermal_data_outcome() -> None:
    service, repository = _service()
    initial_snapshot = repository.load_thermal_snapshot("delivery_thermal_initial")
    changed_snapshot = repository.load_thermal_snapshot("delivery_thermal_changed")
    session = service.new_session()
    previous = service._score_scenario(initial_snapshot, session, ("delivery_plan_cooler",))
    current = service._score_scenario(changed_snapshot, session, ("delivery_plan_cooler",))
    current_route = current["delivery_plan_cooler"].model_copy(update={"segments": ()})

    result = service._material_change(
        previous, {"delivery_plan_cooler": current_route}, "delivery_plan_cooler"
    )

    assert result.status is ReplanStatus.INSUFFICIENT_THERMAL_DATA
