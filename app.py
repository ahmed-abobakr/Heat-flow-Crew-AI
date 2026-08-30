"""Hugging Face Spaces entry point for HeatFlow AI."""

from pathlib import Path

from src.agents.crew import DecisionPipeline
from src.config import configure_logging, get_settings
from src.domain.scenario_repository import ScenarioRepository
from src.engines.delivery_constraints import DeliveryConstraintValidator
from src.engines.delivery_optimizer import DeliveryOptimizer
from src.engines.pedestrian_optimizer import PedestrianOptimizer
from src.engines.route_exposure import RouteExposureEngine
from src.policies.action_policy import ActionPolicyValidator
from src.providers.factory import build_providers
from src.services.decision_executor import DecisionExecutor
from src.services.delivery_baseline_service import DeliveryBaselineService
from src.services.delivery_optimization_service import DeliveryOptimizationService
from src.services.delivery_service import DeliveryService
from src.services.pedestrian_service import PedestrianService
from src.ui.app_ui import build_app
from src.ui.cool_route import CoolRouteController
from src.ui.delivery_fleet import DeliveryFleetController


def create_app():
    settings = get_settings()
    configure_logging(settings)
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
    pipeline = DecisionPipeline(ActionPolicyValidator())
    executor = DecisionExecutor(
        pipeline,
        delivery_service=delivery_service,
        pedestrian_service=pedestrian_service,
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
    )


demo = create_app()

if __name__ == "__main__":
    demo.launch()
