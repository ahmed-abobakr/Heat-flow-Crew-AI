import asyncio
from pathlib import Path

from src.config import Settings
from src.domain.scenario_repository import ScenarioRepository
from src.engines.delivery_constraints import DeliveryConstraintValidator
from src.engines.delivery_optimizer import (
    DeliveryExclusionReason,
    DeliveryExclusionSource,
    DeliveryOptimizationReasonCode,
    DeliveryOptimizer,
)
from src.engines.route_exposure import RouteExposureEngine
from src.providers.routing.demo import DemoRoutingProvider
from src.providers.thermal.mock import MockThermalProvider
from src.services.delivery_baseline_service import DeliveryBaselineService
from src.services.delivery_optimization_service import DeliveryOptimizationService
from src.services.delivery_service import (
    ComparisonDataStatus,
    DeliveryService,
    ProviderStatusRecord,
    ReplanStatus,
)
from src.ui.app_ui import build_app
from src.ui.delivery_fleet import DeliveryFleetController, delivery_fleet_view


def _controller() -> tuple[DeliveryFleetController, DeliveryService, ScenarioRepository]:
    settings = Settings(_env_file=None)
    repository = ScenarioRepository(Path("data"))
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
        MockThermalProvider(repository),
        DemoRoutingProvider(repository),
    )
    return (
        DeliveryFleetController(service, repository.load_delivery_scenario(), settings.timezone),
        service,
        repository,
    )


def test_delivery_view_renders_service_values_without_recalculation() -> None:
    controller, service, repository = _controller()
    result = service.run_initial(repository.load_thermal_snapshot("delivery_thermal_initial"))

    view = delivery_fleet_view(result, repository.load_delivery_scenario(), "Africa/Cairo")

    assert "delivery_cairo_morning" in view.summary_markdown
    assert "Simulated thermal data" in view.provenance_markdown
    assert "delivery_plan_cooler" in view.decision_markdown
    assert len(view.candidate_rows) == len(result.state.active_comparisons)
    assert all(row[-1] == "delivery_thermal_initial" for row in view.candidate_rows)
    assert [row[0] for row in view.kpi_rows] == [
        "Baseline",
        "Active/reference",
        "Optimizer recommendation (pending validation)",
    ]
    comparison = result.state.active_comparisons[-1]
    exclusion = DeliveryExclusionReason(
        source=DeliveryExclusionSource.OPTIMIZER,
        code=DeliveryOptimizationReasonCode.BELOW_MATERIAL_IMPROVEMENT,
        detail="Candidate does not meet the material-improvement threshold.",
    )
    updated_comparison = comparison.model_copy(update={"exclusion_reasons": (exclusion,)})
    updated_state = result.state.model_copy(
        update={"active_comparisons": (*result.state.active_comparisons[:-1], updated_comparison)}
    )
    view = delivery_fleet_view(
        result.model_copy(update={"state": updated_state}),
        repository.load_delivery_scenario(),
        "Africa/Cairo",
    )
    updated_row = next(row for row in view.candidate_rows if row[0] == comparison.plan_id)
    assert exclusion.detail in updated_row[2]


def test_cached_provider_outcome_takes_precedence_over_live_snapshot_freshness() -> None:
    controller, service, repository = _controller()
    result = service.run_initial(repository.load_thermal_snapshot("delivery_thermal_initial"))
    cached_result = result.model_copy(
        update={
            "provider_statuses": (
                ProviderStatusRecord(
                    provider="thermal-test",
                    resource="thermal",
                    outcome="cached",
                    summary="Session cache hit.",
                    attempts=1,
                    elapsed_ms=0,
                ),
            )
        }
    )

    view = controller.view(cached_result)

    assert "**Cached thermal data**" in view.provenance_markdown
    assert "delivery freshness: `cached`" in view.provenance_markdown


def test_provider_routed_geometry_is_rendered_from_workflow_result() -> None:
    controller, service, _ = _controller()

    session = controller.new_session()
    result = asyncio.run(service.run_initial_from_providers(session.workflow_session))
    view = controller.view(result)

    assert result.delivery_scenario is not None
    active_plan = next(
        plan
        for plan in result.delivery_scenario.candidate_plans
        if plan.id == result.state.active_plan_id
    )
    assert active_plan.route.segments[0].id in view.route_markdown
    assert "Validated route geometry" in view.route_markdown


def test_controller_uses_session_state_for_initial_and_changed_workflows() -> None:
    controller, service, _ = _controller()
    session = controller.new_session()

    initial = asyncio.run(controller.run_demo(session))
    thermal = service._thermal_provider
    assert isinstance(thermal, MockThermalProvider)
    thermal._snapshot_id = "delivery_thermal_changed"
    changed = asyncio.run(controller.simulate_thermal_change(initial))

    assert initial.state is not None
    assert changed.state is not None
    assert changed.result is not None
    assert changed.result.replan_status is ReplanStatus.PENDING_REPLAN_DECISION
    assert changed.state.active_snapshot.id == "delivery_thermal_changed"
    assert changed.state.comparison_data_status is ComparisonDataStatus.SCORED


def test_app_builds_with_an_injected_delivery_controller() -> None:
    controller, _, _ = _controller()

    app = build_app(Settings(_env_file=None), controller)

    assert app is not None
