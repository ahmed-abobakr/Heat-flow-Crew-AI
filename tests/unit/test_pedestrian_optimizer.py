import asyncio
from pathlib import Path

import pytest

from src.config import Settings
from src.domain.enums import JourneyPreference
from src.domain.scenario_repository import ScenarioRepository
from src.engines.pedestrian_optimizer import PedestrianOptimizer, PedestrianReasonCode
from src.engines.route_exposure import RouteExposureEngine
from src.providers.routing.demo import DemoRoutingProvider
from src.providers.thermal.mock import MockThermalProvider
from src.services.pedestrian_service import PedestrianService


@pytest.fixture()
def dependencies() -> tuple[ScenarioRepository, Settings, RouteExposureEngine, PedestrianOptimizer]:
    settings = Settings(_env_file=None)
    repository = ScenarioRepository(Path("data"))
    engine = RouteExposureEngine(settings.thermal_risk, settings.configuration_version)
    optimizer = PedestrianOptimizer(settings.pedestrian, settings.configuration_version)
    return repository, settings, engine, optimizer


def test_optimizer_uses_complete_hf05_results_and_fixed_profile(
    dependencies: tuple[ScenarioRepository, Settings, RouteExposureEngine, PedestrianOptimizer],
) -> None:
    repository, settings, engine, optimizer = dependencies
    journey = repository.load_pedestrian_journey(JourneyPreference.COOLER)
    snapshot = repository.load_thermal_snapshot("pedestrian_thermal_initial")
    exposures = {
        route.id: engine.score_route(route, snapshot) for route in journey.candidate_routes
    }

    result = optimizer.optimize(journey, exposures)

    assert result.input_snapshot_id == snapshot.id
    assert result.preference is JourneyPreference.COOLER
    assert result.recommended_route_id == "walk_route_coolest"
    assert all(item.eligible for item in result.comparisons)
    assert all(item.weighted_cost is not None for item in result.comparisons)
    assert (
        settings.pedestrian.profiles["cooler"]["thermal_exposure"]
        > settings.pedestrian.profiles["faster"]["thermal_exposure"]
    )


def test_incomplete_route_is_visible_but_unranked(
    dependencies: tuple[ScenarioRepository, Settings, RouteExposureEngine, PedestrianOptimizer],
) -> None:
    repository, _, engine, optimizer = dependencies
    journey = repository.load_pedestrian_journey()
    snapshot = repository.load_thermal_snapshot("pedestrian_thermal_initial")
    exposures = {
        route.id: engine.score_route(route, snapshot) for route in journey.candidate_routes
    }
    broken = exposures["walk_route_fastest"].model_copy(
        update={"total_exposure_risk_minutes": None, "high_heat_minutes": None}
    )
    exposures[broken.route_id] = broken

    result = optimizer.optimize(journey, exposures)
    comparison = next(item for item in result.comparisons if item.route_id == broken.route_id)

    assert not comparison.eligible
    assert comparison.weighted_cost is None
    assert comparison.rank is None
    assert PedestrianReasonCode.INCOMPLETE_EXPOSURE in comparison.reason_codes


def test_fixture_profiles_reproduce_approved_initial_outcomes(
    dependencies: tuple[ScenarioRepository, Settings, RouteExposureEngine, PedestrianOptimizer],
) -> None:
    repository, _, engine, optimizer = dependencies
    snapshot = repository.load_thermal_snapshot("pedestrian_thermal_initial")
    expected = {
        JourneyPreference.BALANCED: "walk_route_balanced",
        JourneyPreference.COOLER: "walk_route_coolest",
        JourneyPreference.FASTER: "walk_route_fastest",
    }

    for preference, route_id in expected.items():
        journey = repository.load_pedestrian_journey(preference)
        exposures = {
            route.id: engine.score_route(route, snapshot) for route in journey.candidate_routes
        }
        assert optimizer.optimize(journey, exposures).recommended_route_id == route_id


def test_mixed_snapshot_exposures_are_explicitly_ineligible(
    dependencies: tuple[ScenarioRepository, Settings, RouteExposureEngine, PedestrianOptimizer],
) -> None:
    repository, _, engine, optimizer = dependencies
    journey = repository.load_pedestrian_journey()
    initial = repository.load_thermal_snapshot("pedestrian_thermal_initial")
    changed = repository.load_thermal_snapshot("pedestrian_thermal_changed")
    exposures = {route.id: engine.score_route(route, initial) for route in journey.candidate_routes}
    exposures["walk_route_fastest"] = engine.score_route(journey.candidate_routes[0], changed)

    result = optimizer.optimize(journey, exposures)

    assert result.recommended_route_id is None
    assert all(not comparison.eligible for comparison in result.comparisons)
    assert all(
        PedestrianReasonCode.CONTEXT_MISMATCH in comparison.reason_codes
        for comparison in result.comparisons
    )


def test_service_preserves_prior_comparisons_on_changed_snapshot(
    dependencies: tuple[ScenarioRepository, Settings, RouteExposureEngine, PedestrianOptimizer],
) -> None:
    repository, _, engine, optimizer = dependencies
    service = PedestrianService(repository, engine, optimizer)

    initial = service.run_initial(JourneyPreference.BALANCED)
    changed = service.reevaluate(
        initial.state, repository.load_thermal_snapshot("pedestrian_thermal_changed")
    )

    assert changed.state.previous_snapshot_id == "pedestrian_thermal_initial"
    assert changed.state.previous_comparisons == initial.optimization.comparisons
    assert changed.optimization.input_snapshot_id == "pedestrian_thermal_changed"


def test_provider_workflow_uses_session_cache_and_changed_snapshot(
    dependencies: tuple[ScenarioRepository, Settings, RouteExposureEngine, PedestrianOptimizer],
) -> None:
    repository, _, engine, optimizer = dependencies
    service = PedestrianService(
        repository,
        engine,
        optimizer,
        MockThermalProvider(repository),
        DemoRoutingProvider(repository),
    )
    session = service.new_session()

    initial = asyncio.run(service.run_initial_from_providers(JourneyPreference.BALANCED, session))
    repeated = asyncio.run(service.run_initial_from_providers(JourneyPreference.BALANCED, session))
    changed = asyncio.run(service.reevaluate_from_providers(initial.state, session))

    assert {status.outcome for status in repeated.provider_statuses} == {"cached"}
    assert changed.optimization.input_snapshot_id == "pedestrian_thermal_changed"
    assert changed.optimization.recommended_route_id == "walk_route_coolest"
    assert changed.state.reference_route_id is None
    assert [event.stage for event in changed.events[:3]] == ["scenario", "provider", "provider"]
    assert initial.provider_statuses[0].outcome == "demo"
