from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from src.domain.enums import DataFreshness, JourneyPreference, RouteMode
from src.domain.exceptions import ScenarioLoadError, ScenarioValidationError
from src.domain.models import DeliveryScenario, PedestrianJourney, ThermalSnapshot
from src.domain.scenario_repository import ScenarioRepository

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


@pytest.fixture
def fixture_data_dir(tmp_path: Path) -> Path:
    copied_data = tmp_path / "data"
    shutil.copytree(DATA, copied_data)
    return copied_data


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def test_repository_loads_all_committed_fixtures_as_domain_models() -> None:
    repository = ScenarioRepository(DATA)

    delivery = repository.load_delivery_scenario()
    pedestrian = repository.load_pedestrian_journey(JourneyPreference.COOLER)
    construction = repository.load_construction_scenario()
    snapshots = repository.load_thermal_snapshots()

    assert isinstance(delivery, DeliveryScenario)
    assert isinstance(pedestrian, PedestrianJourney)
    assert pedestrian.preference is JourneyPreference.COOLER
    assert all(route.mode is RouteMode.PEDESTRIAN for route in pedestrian.candidate_routes)
    assert all(route.freshness is DataFreshness.SIMULATED for route in pedestrian.candidate_routes)
    assert all(plan.route.source == "ScenarioRepository" for plan in delivery.candidate_plans)
    assert construction.optimized_schedule_id == "construction_schedule_optimized"
    assert all(isinstance(snapshot, ThermalSnapshot) for snapshot in snapshots)
    assert all(snapshot.freshness is DataFreshness.SIMULATED for snapshot in snapshots)
    assert all(
        condition.source == snapshot.source
        and condition.freshness is snapshot.freshness
        and condition.retrieved_at == snapshot.retrieved_at
        for snapshot in snapshots
        for condition in snapshot.conditions
    )


def test_repository_returns_a_fresh_immutable_model_graph() -> None:
    repository = ScenarioRepository(DATA)
    first_load = repository.load_delivery_scenario()
    second_load = repository.load_delivery_scenario()

    assert first_load == second_load
    assert first_load is not second_load
    assert first_load.candidate_plans[0].route is not second_load.candidate_plans[0].route


def test_repository_rejects_a_manifest_declared_missing_file(fixture_data_dir: Path) -> None:
    (fixture_data_dir / "delivery_demo.json").unlink()

    with pytest.raises(ScenarioLoadError, match="delivery_demo.json"):
        ScenarioRepository(fixture_data_dir).load_manifest()


def test_repository_reports_malformed_fixture_json(fixture_data_dir: Path) -> None:
    path = fixture_data_dir / "delivery_demo.json"
    path.write_text("{ not valid JSON", encoding="utf-8")

    with pytest.raises(ScenarioLoadError, match="invalid JSON"):
        ScenarioRepository(fixture_data_dir).load_delivery_scenario()


def test_repository_rejects_a_malformed_route_coordinate_pair(fixture_data_dir: Path) -> None:
    path = fixture_data_dir / "pedestrian_demo.json"
    pedestrian_data = json.loads(path.read_text(encoding="utf-8"))
    pedestrian_data["candidate_routes"][0]["segments"][0]["start"] = [30.0]
    write_json(path, pedestrian_data)

    with pytest.raises(ScenarioValidationError, match="coordinate"):
        ScenarioRepository(fixture_data_dir).load_pedestrian_journey()


def test_repository_rejects_unknown_thermal_candidate_id(fixture_data_dir: Path) -> None:
    path = fixture_data_dir / "cached_thermal_demo.json"
    thermal_data = json.loads(path.read_text(encoding="utf-8"))
    thermal_data["snapshots"][0]["affected_candidate_ids"] = ["unknown_plan"]
    write_json(path, thermal_data)

    with pytest.raises(ScenarioValidationError, match="unknown affected candidate IDs"):
        ScenarioRepository(fixture_data_dir).load_thermal_snapshots()


def test_repository_rejects_manifest_with_duplicate_fixture_paths(
    fixture_data_dir: Path,
) -> None:
    path = fixture_data_dir / "scenario_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["scenario_files"]["pedestrian_cairo_walk"] = "data/delivery_demo.json"
    write_json(path, manifest)

    with pytest.raises(ScenarioValidationError, match="scenario fixture paths must be unique"):
        ScenarioRepository(fixture_data_dir).load_manifest()


def test_repository_rejects_manifest_snapshot_id_that_is_not_present(
    fixture_data_dir: Path,
) -> None:
    path = fixture_data_dir / "scenario_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["scenarios"][0]["thermal_snapshot_ids"].append("missing_snapshot")
    write_json(path, manifest)

    with pytest.raises(ScenarioValidationError, match="declares missing snapshot IDs"):
        ScenarioRepository(fixture_data_dir).load_thermal_snapshots()


def test_repository_rejects_manifest_outcome_with_unknown_snapshot(fixture_data_dir: Path) -> None:
    path = fixture_data_dir / "scenario_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["scenarios"][0]["expected_outcomes"][0]["snapshot_id"] = "unknown_snapshot"
    write_json(path, manifest)

    with pytest.raises(ScenarioValidationError, match="unknown snapshot"):
        ScenarioRepository(fixture_data_dir).load_thermal_snapshots()


def test_repository_rejects_manifest_outcome_with_another_scenarios_option(
    fixture_data_dir: Path,
) -> None:
    path = fixture_data_dir / "scenario_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    outcome = manifest["scenarios"][0]["expected_outcomes"][0]
    outcome["allowed_option_ids"] = ["walk_route_fastest"]
    outcome["expected_selected_option_id"] = "walk_route_fastest"
    outcome["active_option_id"] = "walk_route_fastest"
    write_json(path, manifest)

    with pytest.raises(ScenarioValidationError, match="unknown option IDs"):
        ScenarioRepository(fixture_data_dir).load_thermal_snapshots()


def test_repository_rejects_manifest_outcome_with_an_invalid_mode_action(
    fixture_data_dir: Path,
) -> None:
    path = fixture_data_dir / "scenario_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["scenarios"][1]["expected_outcomes"][0]["expected_action"] = "REPLAN_DELIVERIES"
    write_json(path, manifest)

    with pytest.raises(ScenarioValidationError, match="action invalid for pedestrian mode"):
        ScenarioRepository(fixture_data_dir).load_manifest()


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("mode", "pedestrian", "parent scenario mode"),
        ("policy_config_version", "2.0.0", "manifest policy version"),
    ],
)
def test_repository_rejects_manifest_outcome_with_wrong_parent_contract(
    fixture_data_dir: Path, field: str, value: str, message: str
) -> None:
    path = fixture_data_dir / "scenario_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["scenarios"][0]["expected_outcomes"][0][field] = value
    write_json(path, manifest)

    with pytest.raises(ScenarioValidationError, match=message):
        ScenarioRepository(fixture_data_dir).load_manifest()


def test_repository_rejects_delivery_plan_with_unknown_stop(fixture_data_dir: Path) -> None:
    path = fixture_data_dir / "delivery_demo.json"
    delivery_data = json.loads(path.read_text(encoding="utf-8"))
    delivery_data["candidate_plans"][0]["ordered_stop_ids"][0] = "unknown_stop"
    write_json(path, delivery_data)

    with pytest.raises(ScenarioValidationError, match="include every declared stop"):
        ScenarioRepository(fixture_data_dir).load_delivery_scenario()


def test_repository_rejects_pedestrian_totals_that_do_not_match_segments(
    fixture_data_dir: Path,
) -> None:
    path = fixture_data_dir / "pedestrian_demo.json"
    pedestrian_data = json.loads(path.read_text(encoding="utf-8"))
    pedestrian_data["candidate_routes"][0]["total_distance_km"] = 99.0
    write_json(path, pedestrian_data)

    with pytest.raises(ScenarioValidationError, match="declared total distance"):
        ScenarioRepository(fixture_data_dir).load_pedestrian_journey()


def test_repository_rejects_construction_schedule_with_unknown_task(fixture_data_dir: Path) -> None:
    path = fixture_data_dir / "construction_demo.json"
    construction_data = json.loads(path.read_text(encoding="utf-8"))
    construction_data["optimized_schedule"][0]["task_id"] = "unknown_task"
    write_json(path, construction_data)

    with pytest.raises(ScenarioValidationError, match="optimized_schedule"):
        ScenarioRepository(fixture_data_dir).load_construction_scenario()
