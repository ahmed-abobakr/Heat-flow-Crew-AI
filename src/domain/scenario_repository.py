"""Read-only, typed access to the committed HeatFlow demo scenarios."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from src.domain.enums import DataFreshness, JourneyPreference, RouteMode
from src.domain.exceptions import ScenarioLoadError, ScenarioValidationError
from src.domain.models import (
    ConstructionScenario,
    ConstructionScheduleEntry,
    ConstructionTask,
    Coordinate,
    DeliveryPlan,
    DeliveryScenario,
    DeliveryStop,
    Driver,
    PedestrianJourney,
    PedestrianScenario,
    RoutePlan,
    RouteSegment,
    ScenarioManifest,
    ThermalCondition,
    ThermalSnapshot,
)

ModelT = TypeVar("ModelT", bound=BaseModel)


class ScenarioRepository:
    """Load validated immutable models from a repository-local data directory."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir.resolve()

    def load_manifest(self) -> ScenarioManifest:
        path = self._data_dir / "scenario_manifest.json"
        manifest = self._parse(ScenarioManifest, self._read_json(path), path)
        for relative_path in manifest.scenario_files.values():
            fixture_path = self._fixture_path(relative_path, path)
            if not fixture_path.is_file():
                raise ScenarioLoadError(
                    f"{path.name}: declared fixture is missing: {relative_path}"
                )

        policy_path, policy = self._load_fixture(manifest, "policy")
        if policy.get("policy_config_version") != manifest.policy_config_version:
            raise ScenarioValidationError(
                f"{policy_path.name}: policy_config_version does not match scenario manifest"
            )
        return manifest

    def load_delivery_scenario(self) -> DeliveryScenario:
        manifest = self.load_manifest()
        path, raw = self._load_fixture(manifest, "delivery_cairo_morning")
        scenario = self._parse_delivery(raw, path)
        self._validate_manifest_scenario(
            manifest, scenario.scenario_id, RouteMode.DELIVERY.value, path
        )
        self._validate_delivery_relationships(scenario, path)
        return scenario

    def load_pedestrian_journey(
        self, preference: JourneyPreference = JourneyPreference.BALANCED
    ) -> PedestrianJourney:
        manifest = self.load_manifest()
        path, raw = self._load_fixture(manifest, "pedestrian_cairo_walk")
        scenario = self._parse_pedestrian(raw, path)
        self._validate_manifest_scenario(
            manifest, scenario.scenario_id, RouteMode.PEDESTRIAN.value, path
        )
        self._validate_pedestrian_relationships(scenario, path)
        return PedestrianJourney(
            scenario_id=scenario.scenario_id,
            origin=scenario.origin,
            destination=scenario.destination,
            preference=preference,
            candidate_routes=scenario.candidate_routes,
        )

    def load_construction_scenario(self) -> ConstructionScenario:
        manifest = self.load_manifest()
        path, raw = self._load_fixture(manifest, "construction_site_a")
        scenario = self._parse_construction(raw, path)
        self._validate_manifest_scenario(manifest, scenario.scenario_id, "construction_demo", path)
        self._validate_construction_relationships(scenario, path)
        return scenario

    def load_thermal_snapshots(self) -> list[ThermalSnapshot]:
        manifest = self.load_manifest()
        path, raw = self._load_fixture(manifest, "thermal_snapshots")
        if not isinstance(raw.get("snapshots"), list):
            raise ScenarioValidationError(f"{path.name}: snapshots must be an array")
        snapshots = [self._parse_thermal_snapshot(item, path) for item in raw["snapshots"]]
        snapshot_ids = [snapshot.id for snapshot in snapshots]
        if len(snapshot_ids) != len(set(snapshot_ids)):
            raise ScenarioValidationError(f"{path.name}: snapshot IDs must be unique")

        candidates_by_scenario = self._candidate_ids_by_scenario()
        manifest_scenarios = {scenario.scenario_id: scenario for scenario in manifest.scenarios}
        snapshots_by_scenario: dict[str, set[str]] = {
            scenario_id: set() for scenario_id in manifest_scenarios
        }
        for snapshot in snapshots:
            metadata = manifest_scenarios.get(snapshot.scenario_id)
            if metadata is None:
                raise ScenarioValidationError(
                    f"{path.name}: snapshot {snapshot.id} references unknown scenario "
                    f"{snapshot.scenario_id}"
                )
            if snapshot.id not in metadata.thermal_snapshot_ids:
                raise ScenarioValidationError(
                    f"{path.name}: snapshot {snapshot.id} is not declared by its scenario"
                )
            snapshots_by_scenario[snapshot.scenario_id].add(snapshot.id)
            unknown = (
                set(snapshot.affected_candidate_ids) - candidates_by_scenario[snapshot.scenario_id]
            )
            if unknown:
                raise ScenarioValidationError(
                    f"{path.name}: snapshot {snapshot.id} has unknown affected candidate IDs: "
                    f"{', '.join(sorted(unknown))}"
                )
        for scenario_id, metadata in manifest_scenarios.items():
            actual_snapshot_ids = snapshots_by_scenario[scenario_id]
            missing_snapshot_ids = set(metadata.thermal_snapshot_ids) - actual_snapshot_ids
            if missing_snapshot_ids:
                raise ScenarioValidationError(
                    f"{path.name}: scenario {scenario_id} declares missing snapshot IDs: "
                    f"{', '.join(sorted(missing_snapshot_ids))}"
                )
            candidate_ids = candidates_by_scenario.get(scenario_id)
            if candidate_ids is None:
                raise ScenarioValidationError(
                    f"{path.name}: scenario {scenario_id} has no loaded candidate fixture"
                )
            for outcome in metadata.expected_outcomes:
                if outcome.snapshot_id not in actual_snapshot_ids:
                    raise ScenarioValidationError(
                        f"scenario_manifest.json: outcome {outcome.outcome_id} references "
                        f"unknown snapshot {outcome.snapshot_id}"
                    )
                unknown_option_ids = set(outcome.allowed_option_ids) - candidate_ids
                if unknown_option_ids:
                    raise ScenarioValidationError(
                        f"scenario_manifest.json: outcome {outcome.outcome_id} references "
                        f"unknown option IDs: {', '.join(sorted(unknown_option_ids))}"
                    )
        return snapshots

    def load_thermal_snapshot(self, snapshot_id: str) -> ThermalSnapshot:
        for snapshot in self.load_thermal_snapshots():
            if snapshot.id == snapshot_id:
                return snapshot
        raise ScenarioValidationError(
            f"cached_thermal_demo.json: unknown snapshot ID {snapshot_id!r}"
        )

    def _candidate_ids_by_scenario(self) -> dict[str, set[str]]:
        delivery = self.load_delivery_scenario()
        pedestrian = self.load_pedestrian_journey()
        construction = self.load_construction_scenario()
        return {
            delivery.scenario_id: {plan.id for plan in delivery.candidate_plans},
            pedestrian.scenario_id: {route.id for route in pedestrian.candidate_routes},
            construction.scenario_id: {
                construction.original_schedule_id,
                construction.optimized_schedule_id,
            },
        }

    def _load_fixture(self, manifest: ScenarioManifest, key: str) -> tuple[Path, dict[str, Any]]:
        try:
            relative_path = manifest.scenario_files[key]
        except KeyError as exc:
            raise ScenarioLoadError(f"scenario_manifest.json: missing fixture key {key!r}") from exc
        path = self._fixture_path(relative_path, self._data_dir / "scenario_manifest.json")
        return path, self._read_json(path)

    def _fixture_path(self, raw_path: str, manifest_path: Path) -> Path:
        relative_path = Path(raw_path)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise ScenarioValidationError(
                f"{manifest_path.name}: invalid fixture path {raw_path!r}"
            )
        if relative_path.parts and relative_path.parts[0] == self._data_dir.name:
            relative_path = Path(*relative_path.parts[1:])
        path = (self._data_dir / relative_path).resolve()
        try:
            path.relative_to(self._data_dir)
        except ValueError as exc:
            raise ScenarioValidationError(
                f"{manifest_path.name}: fixture path escapes data directory"
            ) from exc
        return path

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        try:
            with path.open(encoding="utf-8") as fixture_file:
                value = json.load(fixture_file)
        except FileNotFoundError as exc:
            raise ScenarioLoadError(f"{path.name}: fixture file does not exist") from exc
        except OSError as exc:
            raise ScenarioLoadError(f"{path.name}: fixture file could not be read") from exc
        except json.JSONDecodeError as exc:
            raise ScenarioLoadError(f"{path.name}: invalid JSON at line {exc.lineno}") from exc
        if not isinstance(value, dict):
            raise ScenarioValidationError(f"{path.name}: root value must be an object")
        return value

    @staticmethod
    def _parse(model_type: type[ModelT], value: Any, path: Path) -> ModelT:
        try:
            return model_type.model_validate(value)
        except ValidationError as exc:
            first_error = exc.errors(include_url=False)[0]
            location = ".".join(str(part) for part in first_error["loc"]) or "root"
            raise ScenarioValidationError(
                f"{path.name}: invalid {location}: {first_error['msg']}"
            ) from exc

    def _parse_coordinate(self, value: Any, path: Path) -> Coordinate:
        if isinstance(value, Mapping):
            coordinate_data = {
                key: value[key] for key in ("latitude", "longitude", "id", "name") if key in value
            }
            return self._parse(Coordinate, coordinate_data, path)
        if isinstance(value, (list, tuple)) and len(value) == 2:
            return self._parse(Coordinate, {"latitude": value[0], "longitude": value[1]}, path)
        raise ScenarioValidationError(
            f"{path.name}: coordinate must be an object or [latitude, longitude]"
        )

    def _parse_route_plan(
        self,
        raw: Any,
        path: Path,
        default_mode: RouteMode,
        freshness: DataFreshness,
        route_id: str | None = None,
    ) -> RoutePlan:
        if not isinstance(raw, Mapping):
            raise ScenarioValidationError(f"{path.name}: route plan must be an object")
        raw_segments = raw.get("segments")
        if not isinstance(raw_segments, list):
            raise ScenarioValidationError(f"{path.name}: route plan segments must be an array")
        segments = []
        for raw_segment in raw_segments:
            if not isinstance(raw_segment, Mapping):
                raise ScenarioValidationError(f"{path.name}: route segment must be an object")
            segment_data = dict(raw_segment)
            segment_data["start"] = self._parse_coordinate(segment_data.get("start"), path)
            segment_data["end"] = self._parse_coordinate(segment_data.get("end"), path)
            segments.append(self._parse(RouteSegment, segment_data, path))

        data = {
            "id": raw.get("id", route_id),
            "mode": raw.get("mode", default_mode.value),
            "source": "ScenarioRepository",
            "freshness": freshness,
            "segments": tuple(segments),
            "label": raw.get("label"),
            "expected_total_distance_km": raw.get("total_distance_km"),
            "expected_total_duration_minutes": raw.get("total_duration_minutes"),
        }
        route = self._parse(RoutePlan, data, path)
        if route.mode != default_mode:
            raise ScenarioValidationError(f"{path.name}: route {route.id} has an invalid mode")
        return route

    def _parse_delivery(self, raw: dict[str, Any], path: Path) -> DeliveryScenario:
        raw_stops = raw.get("stops")
        raw_plans = raw.get("candidate_plans")
        if not isinstance(raw_stops, list) or not isinstance(raw_plans, list):
            raise ScenarioValidationError(f"{path.name}: stops and candidate_plans must be arrays")
        freshness = self._fixture_freshness(raw, path)
        stops = []
        for raw_stop in raw_stops:
            if not isinstance(raw_stop, Mapping):
                raise ScenarioValidationError(f"{path.name}: delivery stop must be an object")
            stop_data = dict(raw_stop)
            stop_data["coordinate"] = self._parse_coordinate(stop_data, path)
            stop_data.pop("latitude", None)
            stop_data.pop("longitude", None)
            stops.append(self._parse(DeliveryStop, stop_data, path))
        plans = []
        for raw_plan in raw_plans:
            if not isinstance(raw_plan, Mapping):
                raise ScenarioValidationError(f"{path.name}: delivery plan must be an object")
            plan_data = dict(raw_plan)
            plan_data["route"] = self._parse_route_plan(
                plan_data.get("route"), path, RouteMode.DELIVERY, freshness, plan_data.get("id")
            )
            plans.append(self._parse(DeliveryPlan, plan_data, path))

        data = dict(raw)
        data["driver"] = self._parse(Driver, raw.get("driver"), path)
        data["depot"] = self._parse_coordinate(raw.get("depot"), path)
        data["stops"] = tuple(stops)
        data["candidate_plans"] = tuple(plans)
        return self._parse(DeliveryScenario, data, path)

    def _parse_pedestrian(self, raw: dict[str, Any], path: Path) -> PedestrianScenario:
        raw_routes = raw.get("candidate_routes")
        if not isinstance(raw_routes, list):
            raise ScenarioValidationError(f"{path.name}: candidate_routes must be an array")
        freshness = self._fixture_freshness(raw, path)
        data = dict(raw)
        data["origin"] = self._parse_coordinate(raw.get("origin"), path)
        data["destination"] = self._parse_coordinate(raw.get("destination"), path)
        data["candidate_routes"] = tuple(
            self._parse_route_plan(route, path, RouteMode.PEDESTRIAN, freshness)
            for route in raw_routes
        )
        return self._parse(PedestrianScenario, data, path)

    def _parse_construction(self, raw: dict[str, Any], path: Path) -> ConstructionScenario:
        raw_tasks = raw.get("tasks")
        raw_schedule = raw.get("optimized_schedule")
        if not isinstance(raw_tasks, list) or not isinstance(raw_schedule, list):
            raise ScenarioValidationError(
                f"{path.name}: tasks and optimized_schedule must be arrays"
            )
        data = dict(raw)
        data["tasks"] = tuple(self._parse(ConstructionTask, task, path) for task in raw_tasks)
        data["optimized_schedule"] = tuple(
            self._parse(ConstructionScheduleEntry, entry, path) for entry in raw_schedule
        )
        return self._parse(ConstructionScenario, data, path)

    def _parse_thermal_snapshot(self, raw: Any, path: Path) -> ThermalSnapshot:
        if not isinstance(raw, Mapping):
            raise ScenarioValidationError(f"{path.name}: thermal snapshot must be an object")
        raw_conditions = raw.get("conditions")
        if not isinstance(raw_conditions, list):
            raise ScenarioValidationError(f"{path.name}: thermal conditions must be an array")
        conditions = []
        for raw_condition in raw_conditions:
            if not isinstance(raw_condition, Mapping):
                raise ScenarioValidationError(f"{path.name}: thermal condition must be an object")
            condition_data = dict(raw_condition)
            condition_data["coordinate"] = self._parse_coordinate(condition_data, path)
            condition_data["source"] = raw.get("source")
            condition_data["freshness"] = raw.get("freshness")
            condition_data["retrieved_at"] = raw.get("retrieved_at")
            condition_data.pop("latitude", None)
            condition_data.pop("longitude", None)
            conditions.append(self._parse(ThermalCondition, condition_data, path))
        data = dict(raw)
        data["conditions"] = tuple(conditions)
        return self._parse(ThermalSnapshot, data, path)

    @staticmethod
    def _fixture_freshness(raw: Mapping[str, Any], path: Path) -> DataFreshness:
        try:
            return DataFreshness(raw.get("data_kind"))
        except ValueError as exc:
            raise ScenarioValidationError(
                f"{path.name}: data_kind must be live, cached, or simulated"
            ) from exc

    @staticmethod
    def _validate_manifest_scenario(
        manifest: ScenarioManifest, scenario_id: str, mode: str, path: Path
    ) -> None:
        for scenario in manifest.scenarios:
            if scenario.scenario_id == scenario_id and scenario.mode.value == mode:
                return
        raise ScenarioValidationError(
            f"{path.name}: scenario {scenario_id} is missing or has the wrong mode "
            "in scenario_manifest.json"
        )

    @staticmethod
    def _validate_delivery_relationships(scenario: DeliveryScenario, path: Path) -> None:
        stops_by_id = {stop.id: stop for stop in scenario.stops}
        expected_stop_ids = set(stops_by_id)
        for plan in scenario.candidate_plans:
            if set(plan.ordered_stop_ids) != expected_stop_ids:
                raise ScenarioValidationError(
                    f"{path.name}: delivery plan {plan.id} must include every declared stop "
                    "exactly once"
                )
            if len(plan.route.segments) != len(plan.ordered_stop_ids):
                raise ScenarioValidationError(
                    f"{path.name}: delivery plan {plan.id} must have one segment per stop"
                )
            if not ScenarioRepository._same_position(plan.route.segments[0].start, scenario.depot):
                raise ScenarioValidationError(
                    f"{path.name}: delivery plan {plan.id} must start at the depot"
                )
            for segment, stop_id in zip(plan.route.segments, plan.ordered_stop_ids, strict=True):
                if not ScenarioRepository._same_position(
                    segment.end, stops_by_id[stop_id].coordinate
                ):
                    raise ScenarioValidationError(
                        f"{path.name}: delivery plan {plan.id} segment does not end at {stop_id}"
                    )

    @staticmethod
    def _validate_pedestrian_relationships(scenario: PedestrianScenario, path: Path) -> None:
        for route in scenario.candidate_routes:
            if not (
                ScenarioRepository._same_position(route.segments[0].start, scenario.origin)
                and ScenarioRepository._same_position(route.segments[-1].end, scenario.destination)
            ):
                raise ScenarioValidationError(
                    f"{path.name}: pedestrian route {route.id} must connect origin to destination"
                )

    @staticmethod
    def _validate_construction_relationships(scenario: ConstructionScenario, path: Path) -> None:
        task_ids = {task.id for task in scenario.tasks}
        schedule_ids = {entry.task_id for entry in scenario.optimized_schedule}
        if set(scenario.expected_conflict_task_ids) - task_ids:
            raise ScenarioValidationError(
                f"{path.name}: expected_conflict_task_ids contains an unknown task"
            )
        if schedule_ids != task_ids:
            raise ScenarioValidationError(
                f"{path.name}: optimized_schedule must contain every declared task exactly once"
            )

    @staticmethod
    def _same_position(first: Coordinate, second: Coordinate) -> bool:
        return first.latitude == second.latitude and first.longitude == second.longitude
