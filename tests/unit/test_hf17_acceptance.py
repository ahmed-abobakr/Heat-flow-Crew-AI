"""HF-17 offline end-to-end acceptance evidence for the primary demo journeys."""

from __future__ import annotations

import asyncio
import socket
from pathlib import Path

from src.agents.crew import DecisionPipeline
from src.config import Settings
from src.domain.enums import JourneyPreference
from src.domain.scenario_repository import ScenarioRepository
from src.engines.construction_scheduler_demo import ConstructionScheduler
from src.engines.delivery_constraints import DeliveryConstraintValidator
from src.engines.delivery_optimizer import DeliveryOptimizer
from src.engines.pedestrian_optimizer import PedestrianOptimizer
from src.engines.route_exposure import RouteExposureEngine
from src.engines.thermal_risk import ThermalRiskEngine
from src.policies.action_policy import ActionPolicyValidator
from src.providers.factory import build_providers
from src.services.construction_demo_service import ConstructionDemoService
from src.services.decision_executor import DecisionExecutor
from src.services.delivery_baseline_service import DeliveryBaselineService
from src.services.delivery_optimization_service import DeliveryOptimizationService
from src.services.delivery_service import DeliveryService
from src.services.pedestrian_service import PedestrianService
from src.ui.app_ui import build_app
from src.ui.construction_demo import ConstructionDemoController
from src.ui.cool_route import CoolRouteController
from src.ui.delivery_fleet import DeliveryFleetController


def _controllers() -> tuple[
    Settings,
    DeliveryFleetController,
    CoolRouteController,
    ConstructionDemoController,
]:
    settings = Settings(_env_file=None)
    repository = ScenarioRepository(Path("data"))
    providers = build_providers(settings, repository)
    optimization_service = DeliveryOptimizationService(
        DeliveryBaselineService(
            repository,
            DeliveryConstraintValidator(settings.delivery, settings.configuration_version),
        ),
        DeliveryOptimizer(settings.delivery, settings.configuration_version),
    )
    delivery_service = DeliveryService(
        optimization_service,
        RouteExposureEngine(settings.thermal_risk, settings.configuration_version),
        settings.thermal_risk,
        providers.thermal,
        providers.routing,
        live_provider_cache_ttl_seconds=settings.cache_ttl_seconds,
    )
    pedestrian_service = PedestrianService(
        repository,
        RouteExposureEngine(settings.thermal_risk, settings.configuration_version),
        PedestrianOptimizer(settings.pedestrian, settings.configuration_version),
        providers.thermal,
        providers.routing,
    )
    construction_service = ConstructionDemoService(
        repository,
        ConstructionScheduler(
            settings.construction,
            settings.thermal_risk,
            settings.configuration_version,
            ThermalRiskEngine(settings.thermal_risk, settings.configuration_version),
        ),
    )
    executor = DecisionExecutor(
        DecisionPipeline(ActionPolicyValidator()),
        delivery_service=delivery_service,
        pedestrian_service=pedestrian_service,
        construction_service=construction_service,
    )
    return (
        settings,
        DeliveryFleetController(
            delivery_service,
            repository.load_delivery_scenario(),
            settings.timezone,
            executor,
        ),
        CoolRouteController(
            pedestrian_service,
            repository.load_pedestrian_journey(),
            settings.timezone,
            executor,
        ),
        ConstructionDemoController(construction_service, settings.timezone, executor),
    )


def test_hf17_offline_primary_journeys_are_policy_valid_and_session_local(monkeypatch) -> None:
    def network_forbidden(*_: object, **__: object) -> None:
        raise AssertionError("HF-17 demo acceptance must not open a network connection")

    monkeypatch.setattr(socket.socket, "connect", network_forbidden)
    settings, delivery, cool_route, construction = _controllers()

    app = build_app(settings, delivery, cool_route, construction)
    config = str(app.get_config_file())
    for label in ("Delivery Fleet", "CoolRoute", "Construction Demo", "About / Architecture"):
        assert label in config

    delivery_initial = asyncio.run(delivery.run_demo(None))
    assert delivery_initial.state is not None
    assert delivery_initial.decision is not None and delivery_initial.decision.applied
    delivery_changed = asyncio.run(delivery.simulate_thermal_change(delivery_initial))
    assert delivery_changed.state is not None
    assert delivery_changed.state.active_snapshot.id == "delivery_thermal_changed"
    assert delivery_changed.workflow_session is delivery_initial.workflow_session

    expected_routes = {
        JourneyPreference.BALANCED: "walk_route_balanced",
        JourneyPreference.COOLER: "walk_route_coolest",
        JourneyPreference.FASTER: "walk_route_fastest",
    }
    for preference, expected_route in expected_routes.items():
        route_session = asyncio.run(cool_route.run_demo(preference, None))
        assert route_session.state is not None
        assert route_session.state.reference_route_id == expected_route
        assert route_session.decision is not None and route_session.decision.applied

    balanced = asyncio.run(cool_route.run_demo(JourneyPreference.BALANCED, None))
    hotspot_changed = asyncio.run(cool_route.simulate_hotspot_change(balanced))
    assert hotspot_changed.state is not None
    assert hotspot_changed.state.active_snapshot_id == "pedestrian_thermal_changed"
    assert hotspot_changed.workflow_session is balanced.workflow_session

    construction_session = asyncio.run(construction.run_demo())
    assert construction_session.decision is not None and construction_session.decision.applied
    assert construction_session.state.active_schedule_id == "construction_schedule_optimized"
    assert delivery_changed.state.active_snapshot.id == "delivery_thermal_changed"
