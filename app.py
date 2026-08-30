"""Hugging Face Spaces entry point for HeatFlow AI."""

from pathlib import Path

from src.agents.crew import DecisionPipeline
from src.config import configure_logging, get_settings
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

PROJECT_ROOT = Path(__file__).resolve().parent


def create_app():
    settings = get_settings()
    configure_logging(settings)
    # Resolve repository fixtures from this module, not the process working
    # directory. Hugging Face Spaces invokes ``app.py`` from the repository
    # root, but this also keeps import/build readiness checks reproducible.
    repository = ScenarioRepository(PROJECT_ROOT / "data")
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
    pipeline = DecisionPipeline(
        ActionPolicyValidator(), decision_timeout_seconds=settings.providers.llm_timeout_seconds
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
        pipeline,
        delivery_service=delivery_service,
        pedestrian_service=pedestrian_service,
        construction_service=construction_service,
    )
    return build_app(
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


demo = create_app()

if __name__ == "__main__":
    demo.launch()
