"""Offline contract tests for HF-01 scenario and policy fixtures."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from tests.unit.schema_validator import validate

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


def load_json(name: str) -> dict:
    with (DATA / name).open(encoding="utf-8") as fixture:
        return json.load(fixture)


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def assert_coordinate(test: unittest.TestCase, coordinate: list[float] | dict) -> None:
    if isinstance(coordinate, dict):
        latitude, longitude = coordinate["latitude"], coordinate["longitude"]
    else:
        latitude, longitude = coordinate
    test.assertGreaterEqual(latitude, -90)
    test.assertLessEqual(latitude, 90)
    test.assertGreaterEqual(longitude, -180)
    test.assertLessEqual(longitude, 180)


def assert_within_bounds(
    test: unittest.TestCase, coordinate: list[float] | dict, bounds: dict
) -> None:
    assert_coordinate(test, coordinate)
    if isinstance(coordinate, dict):
        latitude, longitude = coordinate["latitude"], coordinate["longitude"]
    else:
        latitude, longitude = coordinate
    test.assertGreaterEqual(latitude, bounds["min_latitude"])
    test.assertLessEqual(latitude, bounds["max_latitude"])
    test.assertGreaterEqual(longitude, bounds["min_longitude"])
    test.assertLessEqual(longitude, bounds["max_longitude"])


def normalized_component(value: float, reference: dict[str, float]) -> float:
    return min(
        1.0, max(0.0, (value - reference["lower"]) / (reference["upper"] - reference["lower"]))
    )


def thermal_risk(condition: dict, policy: dict) -> float:
    risk = policy["thermal_risk"]
    fields = ("temperature_c", "apparent_temperature_c", "heat_index_c", "wet_bulb_temperature_c")
    weighted_values = [
        (
            normalized_component(condition[field], risk["reference_ranges"][field]),
            risk["component_weights"][field],
        )
        for field in fields
        if condition.get(field) is not None and risk["component_weights"][field] > 0
    ]
    return sum(value * weight for value, weight in weighted_values) / sum(
        weight for _, weight in weighted_values
    )


def condition_for_segment(segment: dict, snapshot: dict) -> dict:
    segment_end = segment["end"]
    segment_time = parse_time(segment["estimated_end"])
    matches = [
        condition
        for condition in snapshot["conditions"]
        if abs(condition["latitude"] - segment_end[0]) < 1e-6
        and abs(condition["longitude"] - segment_end[1]) < 1e-6
    ]
    if not matches:
        raise AssertionError(f"No thermal condition for segment {segment['id']}")
    return min(
        matches, key=lambda condition: abs(parse_time(condition["timestamp"]) - segment_time)
    )


def plan_exposure(plan: dict, snapshot: dict, policy: dict) -> tuple[float, float]:
    exposure = 0.0
    high_heat_minutes = 0.0
    threshold = policy["thermal_risk"]["high_heat_risk_threshold"]
    for segment in plan["route"]["segments"]:
        risk = thermal_risk(condition_for_segment(segment, snapshot), policy)
        exposure += risk * segment["duration_minutes"]
        if risk >= threshold:
            high_heat_minutes += segment["duration_minutes"]
    return exposure, high_heat_minutes


class DemoScenarioContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = load_json("scenario_manifest.json")
        cls.policy = load_json("mvp_policy_config.json")
        cls.delivery = load_json("delivery_demo.json")
        cls.pedestrian = load_json("pedestrian_demo.json")
        cls.construction = load_json("construction_demo.json")
        cls.thermal = load_json("cached_thermal_demo.json")
        cls.schema = load_json("hf01_fixture_schema.json")

    def test_manifest_references_all_local_fixture_files(self) -> None:
        self.assertEqual(
            self.manifest["policy_config_version"], self.policy["policy_config_version"]
        )
        for relative_path in self.manifest["scenario_files"].values():
            self.assertTrue((ROOT / relative_path).is_file(), relative_path)

    def test_manifest_declares_a_valid_geographic_boundary(self) -> None:
        bounds = self.manifest["geographic_bounds"]
        self.assertLess(bounds["min_latitude"], bounds["max_latitude"])
        self.assertLess(bounds["min_longitude"], bounds["max_longitude"])

    def test_delivery_scenario_is_complete_and_candidates_cover_all_stops(self) -> None:
        stops = self.delivery["stops"]
        self.assertGreaterEqual(len(stops), 4)
        self.assertLessEqual(len(stops), 6)
        stop_ids = [stop["id"] for stop in stops]
        self.assertEqual(len(stop_ids), len(set(stop_ids)))
        self.assertTrue(any(stop["priority"] == "critical" for stop in stops))
        self.assertTrue(any(stop["latest_time"] for stop in stops))
        assert_coordinate(self, self.delivery["depot"])

        candidate_ids = {plan["id"] for plan in self.delivery["candidate_plans"]}
        self.assertIn(self.delivery["baseline_plan_id"], candidate_ids)
        self.assertGreaterEqual(len(candidate_ids), 2)
        self.assertLessEqual(len(candidate_ids), 3)
        for plan in self.delivery["candidate_plans"]:
            self.assertEqual(sorted(plan["ordered_stop_ids"]), sorted(stop_ids))
            for segment in plan["route"]["segments"]:
                self.assertGreater(segment["distance_km"], 0)
                self.assertGreater(segment["duration_minutes"], 0)
                assert_coordinate(self, segment["start"])
                assert_coordinate(self, segment["end"])
                self.assertLess(
                    parse_time(segment["estimated_start"]), parse_time(segment["estimated_end"])
                )

    def test_pedestrian_scenario_has_exactly_three_valid_alternatives(self) -> None:
        routes = self.pedestrian["candidate_routes"]
        self.assertEqual(len(routes), 3)
        route_ids = [route["id"] for route in routes]
        self.assertEqual(len(route_ids), len(set(route_ids)))
        assert_coordinate(self, self.pedestrian["origin"])
        assert_coordinate(self, self.pedestrian["destination"])
        fastest = min(route["total_distance_km"] for route in routes)
        coolest_detour_limit = fastest * (1 + self.policy["pedestrian"]["max_detour_percent"] / 100)
        self.assertTrue(
            any(
                route["id"] == "walk_route_fastest" and route["total_distance_km"] == fastest
                for route in routes
            )
        )
        self.assertTrue(
            any(
                route["id"] == "walk_route_coolest"
                and route["total_distance_km"] <= coolest_detour_limit
                for route in routes
            )
        )
        for route in routes:
            self.assertGreater(route["total_distance_km"], 0)
            self.assertGreater(route["total_duration_minutes"], 0)
            self.assertTrue(route["segments"])

    def test_route_geometry_is_contiguous_and_matches_declared_totals(self) -> None:
        depot = [self.delivery["depot"]["latitude"], self.delivery["depot"]["longitude"]]
        stops = {
            stop["id"]: [stop["latitude"], stop["longitude"]] for stop in self.delivery["stops"]
        }
        for plan in self.delivery["candidate_plans"]:
            segments = plan["route"]["segments"]
            self.assertEqual(segments[0]["start"], depot)
            for previous, current in zip(segments, segments[1:], strict=False):
                self.assertEqual(previous["end"], current["start"])
            for segment, stop_id in zip(segments, plan["ordered_stop_ids"], strict=False):
                self.assertEqual(segment["end"], stops[stop_id])

        origin = [self.pedestrian["origin"]["latitude"], self.pedestrian["origin"]["longitude"]]
        destination = [
            self.pedestrian["destination"]["latitude"],
            self.pedestrian["destination"]["longitude"],
        ]
        for route in self.pedestrian["candidate_routes"]:
            segments = route["segments"]
            self.assertEqual(segments[0]["start"], origin)
            self.assertEqual(segments[-1]["end"], destination)
            for previous, current in zip(segments, segments[1:], strict=False):
                self.assertEqual(previous["end"], current["start"])
            self.assertAlmostEqual(
                sum(segment["distance_km"] for segment in segments), route["total_distance_km"]
            )
            self.assertAlmostEqual(
                sum(segment["duration_minutes"] for segment in segments),
                route["total_duration_minutes"],
            )

    def test_all_scored_coordinates_are_within_the_declared_boundary(self) -> None:
        bounds = self.manifest["geographic_bounds"]
        assert_within_bounds(self, self.delivery["depot"], bounds)
        for stop in self.delivery["stops"]:
            assert_within_bounds(self, stop, bounds)
        assert_within_bounds(self, self.pedestrian["origin"], bounds)
        assert_within_bounds(self, self.pedestrian["destination"], bounds)
        for plan in self.delivery["candidate_plans"]:
            for segment in plan["route"]["segments"]:
                assert_within_bounds(self, segment["start"], bounds)
                assert_within_bounds(self, segment["end"], bounds)
        for route in self.pedestrian["candidate_routes"]:
            for segment in route["segments"]:
                assert_within_bounds(self, segment["start"], bounds)
                assert_within_bounds(self, segment["end"], bounds)
        for snapshot in self.thermal["snapshots"]:
            for condition in snapshot["conditions"]:
                assert_within_bounds(self, condition, bounds)

    def test_thermal_snapshots_are_complete_and_truthfully_labelled(self) -> None:
        snapshots = self.thermal["snapshots"]
        snapshot_ids = [snapshot["id"] for snapshot in snapshots]
        self.assertEqual(len(snapshot_ids), len(set(snapshot_ids)))
        required_snapshot_ids = {
            "delivery_thermal_initial",
            "delivery_thermal_changed",
            "delivery_thermal_minor_change",
            "pedestrian_thermal_initial",
            "pedestrian_thermal_changed",
            "construction_thermal_forecast",
        }
        self.assertTrue(required_snapshot_ids.issubset(snapshot_ids))
        for snapshot in snapshots:
            self.assertEqual(snapshot["freshness"], "simulated")
            self.assertEqual(snapshot["source"], "MockThermalProvider")
            self.assertIsInstance(parse_time(snapshot["observation_time"]), datetime)
            self.assertIsInstance(parse_time(snapshot["retrieved_at"]), datetime)
            self.assertTrue(snapshot["conditions"])
            for condition in snapshot["conditions"]:
                assert_coordinate(self, condition)
                parse_time(condition["timestamp"])
                self.assertTrue(
                    any(
                        condition[key] is not None
                        for key in (
                            "temperature_c",
                            "apparent_temperature_c",
                            "heat_index_c",
                            "wet_bulb_temperature_c",
                        )
                    )
                )

    def test_policy_configuration_is_valid_and_preferences_are_ordered(self) -> None:
        risk = self.policy["thermal_risk"]
        self.assertGreaterEqual(risk["high_heat_risk_threshold"], 0)
        self.assertLessEqual(risk["high_heat_risk_threshold"], 1)
        self.assertGreater(risk["thermal_change_threshold"], 0)
        self.assertGreater(sum(risk["component_weights"].values()), 0)
        for group in (
            self.policy["delivery"]["cost_weights"],
            *self.policy["pedestrian"]["profiles"].values(),
        ):
            self.assertTrue(all(value >= 0 for value in group.values()))
            self.assertGreater(sum(group.values()), 0)
        profiles = self.policy["pedestrian"]["profiles"]
        self.assertGreater(
            profiles["cooler"]["thermal_exposure"], profiles["faster"]["thermal_exposure"]
        )
        self.assertGreater(profiles["faster"]["walking_time"], profiles["cooler"]["walking_time"])

    def test_expected_outcomes_reference_known_options_and_snapshots(self) -> None:
        delivery_plan_ids = {plan["id"] for plan in self.delivery["candidate_plans"]}
        pedestrian_route_ids = {route["id"] for route in self.pedestrian["candidate_routes"]}
        construction_schedule_ids = {
            self.construction["original_schedule_id"],
            self.construction["optimized_schedule_id"],
        }
        snapshot_ids = {snapshot["id"] for snapshot in self.thermal["snapshots"]}
        snapshot_scenario_ids = {
            snapshot["id"]: snapshot["scenario_id"] for snapshot in self.thermal["snapshots"]
        }
        allowed_actions_by_mode = {
            "delivery": {"REPLAN_DELIVERIES", "KEEP_CURRENT_PLAN"},
            "pedestrian": {
                "SELECT_ALTERNATIVE_ROUTE",
                "REPLAN_PEDESTRIAN_ROUTE",
                "KEEP_CURRENT_PLAN",
            },
            "construction_demo": {"RESCHEDULE_CONSTRUCTION_DEMO"},
        }
        allowed_directions = {"decrease", "increase within limit", "unchanged", "no action"}
        outcome_ids = set()
        for scenario in self.manifest["scenarios"]:
            for outcome in scenario["expected_outcomes"]:
                self.assertNotIn(outcome["outcome_id"], outcome_ids)
                outcome_ids.add(outcome["outcome_id"])
                self.assertEqual(outcome["mode"], scenario["mode"])
                self.assertEqual(
                    outcome["policy_config_version"], self.policy["policy_config_version"]
                )
                self.assertIn(outcome["snapshot_id"], snapshot_ids)
                self.assertEqual(
                    snapshot_scenario_ids[outcome["snapshot_id"]],
                    scenario["scenario_id"],
                    f"{outcome['outcome_id']} references a snapshot from another scenario",
                )
                self.assertIn(outcome["expected_action"], allowed_actions_by_mode[scenario["mode"]])
                self.assertEqual(outcome["constraint_expectation"], "valid")
                selected = outcome["expected_selected_option_id"]
                if scenario["mode"] == "delivery":
                    self.assertIn(selected, delivery_plan_ids)
                    self.assertTrue(set(outcome["allowed_option_ids"]).issubset(delivery_plan_ids))
                elif scenario["mode"] == "pedestrian":
                    self.assertIn(selected, pedestrian_route_ids)
                    self.assertTrue(
                        set(outcome["allowed_option_ids"]).issubset(pedestrian_route_ids)
                    )
                else:
                    self.assertEqual(selected, self.construction["optimized_schedule_id"])
                    self.assertTrue(
                        set(outcome["allowed_option_ids"]).issubset(construction_schedule_ids)
                    )
                self.assertIn(selected, outcome["allowed_option_ids"])
                if "active_option_id" in outcome:
                    self.assertIn(outcome["active_option_id"], outcome["allowed_option_ids"])
                self.assertTrue(outcome["expected_kpi_directions"])
                self.assertTrue(
                    set(outcome["expected_kpi_directions"].values()).issubset(allowed_directions)
                )

    def test_manifest_and_thermal_snapshots_match_their_scenario_fixtures(self) -> None:
        scenario_ids = {scenario["scenario_id"] for scenario in self.manifest["scenarios"]}
        self.assertEqual(
            scenario_ids,
            {
                self.delivery["scenario_id"],
                self.pedestrian["scenario_id"],
                self.construction["scenario_id"],
            },
        )
        snapshot_ids_by_scenario = {scenario_id: set() for scenario_id in scenario_ids}
        for snapshot in self.thermal["snapshots"]:
            self.assertIn(snapshot["scenario_id"], scenario_ids)
            snapshot_ids_by_scenario[snapshot["scenario_id"]].add(snapshot["id"])
        for scenario in self.manifest["scenarios"]:
            self.assertEqual(
                set(scenario["thermal_snapshot_ids"]),
                snapshot_ids_by_scenario[scenario["scenario_id"]],
                f"thermal snapshot IDs do not match {scenario['scenario_id']}",
            )

    def test_delivery_fixture_supports_the_documented_plan_rankings(self) -> None:
        snapshots = {snapshot["id"]: snapshot for snapshot in self.thermal["snapshots"]}
        plans = {plan["id"]: plan for plan in self.delivery["candidate_plans"]}

        initial_scores = {
            plan_id: plan_exposure(plan, snapshots["delivery_thermal_initial"], self.policy)
            for plan_id, plan in plans.items()
        }
        self.assertLess(
            initial_scores["delivery_plan_cooler"][0], initial_scores["delivery_plan_baseline"][0]
        )
        self.assertLess(
            initial_scores["delivery_plan_cooler"][0], initial_scores["delivery_plan_replanned"][0]
        )

        changed_scores = {
            plan_id: plan_exposure(plan, snapshots["delivery_thermal_changed"], self.policy)
            for plan_id, plan in plans.items()
        }
        self.assertLess(
            changed_scores["delivery_plan_replanned"][0],
            changed_scores["delivery_plan_baseline"][0],
        )
        self.assertLess(
            changed_scores["delivery_plan_replanned"][0], changed_scores["delivery_plan_cooler"][0]
        )

        expected_initially_affected = {
            plan_id for plan_id, (_, minutes) in initial_scores.items() if minutes > 0
        }
        expected_changed_affected = {
            plan_id for plan_id, (_, minutes) in changed_scores.items() if minutes > 0
        }
        self.assertEqual(
            expected_initially_affected, {"delivery_plan_baseline", "delivery_plan_replanned"}
        )
        self.assertEqual(
            expected_changed_affected, {"delivery_plan_baseline", "delivery_plan_cooler"}
        )

    def test_delivery_minor_change_is_below_the_replan_threshold(self) -> None:
        snapshots = {snapshot["id"]: snapshot for snapshot in self.thermal["snapshots"]}
        plan = next(
            plan
            for plan in self.delivery["candidate_plans"]
            if plan["id"] == "delivery_plan_replanned"
        )
        duration = sum(segment["duration_minutes"] for segment in plan["route"]["segments"])
        changed_risk = (
            plan_exposure(plan, snapshots["delivery_thermal_changed"], self.policy)[0] / duration
        )
        minor_risk = (
            plan_exposure(plan, snapshots["delivery_thermal_minor_change"], self.policy)[0]
            / duration
        )
        self.assertLess(
            abs(changed_risk - minor_risk), self.policy["thermal_risk"]["thermal_change_threshold"]
        )

    def test_delivery_candidates_stay_within_configured_detour_limits(self) -> None:
        plans = {plan["id"]: plan for plan in self.delivery["candidate_plans"]}
        baseline = plans[self.delivery["baseline_plan_id"]]
        baseline_distance = sum(segment["distance_km"] for segment in baseline["route"]["segments"])
        baseline_duration = sum(
            segment["duration_minutes"] for segment in baseline["route"]["segments"]
        )
        for plan in plans.values():
            distance = sum(segment["distance_km"] for segment in plan["route"]["segments"])
            duration = sum(segment["duration_minutes"] for segment in plan["route"]["segments"])
            detour_percent = ((distance - baseline_distance) / baseline_distance) * 100
            self.assertLessEqual(
                detour_percent, self.policy["delivery"]["max_delivery_detour_percent"]
            )
            self.assertLessEqual(
                duration - baseline_duration,
                self.policy["delivery"]["max_delivery_extra_travel_minutes"],
            )

    def test_pedestrian_fixture_supports_preference_and_replan_outcomes(self) -> None:
        snapshots = {snapshot["id"]: snapshot for snapshot in self.thermal["snapshots"]}
        routes = self.pedestrian["candidate_routes"]

        def scores_for(snapshot_id: str, profile_name: str) -> dict[str, float]:
            profile = self.policy["pedestrian"]["profiles"][profile_name]
            exposures = {
                route["id"]: plan_exposure(
                    {"route": {"segments": route["segments"]}}, snapshots[snapshot_id], self.policy
                )[0]
                for route in routes
            }
            durations = [route["total_duration_minutes"] for route in routes]
            distances = [route["total_distance_km"] for route in routes]
            exposure_values = list(exposures.values())

            def normalize(value: float, values: list[float]) -> float:
                lower, upper = min(values), max(values)
                return 0.0 if lower == upper else (value - lower) / (upper - lower)

            return {
                route["id"]: (
                    profile["walking_time"] * normalize(route["total_duration_minutes"], durations)
                    + profile["thermal_exposure"]
                    * normalize(exposures[route["id"]], exposure_values)
                    + profile["distance"] * normalize(route["total_distance_km"], distances)
                )
                for route in routes
            }

        self.assertEqual(
            min(
                scores_for("pedestrian_thermal_initial", "balanced"),
                key=scores_for("pedestrian_thermal_initial", "balanced").get,
            ),
            "walk_route_balanced",
        )
        self.assertEqual(
            min(
                scores_for("pedestrian_thermal_initial", "cooler"),
                key=scores_for("pedestrian_thermal_initial", "cooler").get,
            ),
            "walk_route_coolest",
        )
        self.assertEqual(
            min(
                scores_for("pedestrian_thermal_initial", "faster"),
                key=scores_for("pedestrian_thermal_initial", "faster").get,
            ),
            "walk_route_fastest",
        )
        self.assertEqual(
            min(
                scores_for("pedestrian_thermal_changed", "balanced"),
                key=scores_for("pedestrian_thermal_changed", "balanced").get,
            ),
            "walk_route_coolest",
        )

        initial_high_heat_routes = {
            route["id"]
            for route in routes
            if plan_exposure(
                {"route": {"segments": route["segments"]}},
                snapshots["pedestrian_thermal_initial"],
                self.policy,
            )[1]
            > 0
        }
        changed_high_heat_routes = {
            route["id"]
            for route in routes
            if plan_exposure(
                {"route": {"segments": route["segments"]}},
                snapshots["pedestrian_thermal_changed"],
                self.policy,
            )[1]
            > 0
        }
        self.assertEqual(initial_high_heat_routes, {"walk_route_fastest"})
        self.assertEqual(changed_high_heat_routes, {"walk_route_fastest", "walk_route_balanced"})

    def test_material_change_and_no_action_fixtures_are_present(self) -> None:
        delivery_outcomes = self.manifest["scenarios"][0]["expected_outcomes"]
        pedestrian_outcomes = self.manifest["scenarios"][1]["expected_outcomes"]
        self.assertTrue(
            any(item["expected_action"] == "KEEP_CURRENT_PLAN" for item in delivery_outcomes)
        )
        self.assertTrue(
            any(item["expected_action"] == "REPLAN_DELIVERIES" for item in delivery_outcomes)
        )
        self.assertTrue(
            any(
                item["expected_action"] == "REPLAN_PEDESTRIAN_ROUTE" for item in pedestrian_outcomes
            )
        )

    def test_versioned_fixture_schema_is_present_and_enforced(self) -> None:
        self.assertEqual(self.schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        fixtures = {
            "scenario_manifest": self.manifest,
            "delivery_demo": self.delivery,
            "pedestrian_demo": self.pedestrian,
            "construction_demo": self.construction,
            "cached_thermal_demo": self.thermal,
            "mvp_policy_config": self.policy,
        }
        self.assertEqual(set(self.schema["fixture_refs"]), set(fixtures))
        for name, fixture in fixtures.items():
            errors = validate(fixture, {"$ref": self.schema["fixture_refs"][name]}, self.schema)
            self.assertEqual(errors, [], f"{name} schema errors: {errors}")

    def test_delivery_candidate_arrivals_respect_deadlines_and_service_time(self) -> None:
        stops = {stop["id"]: stop for stop in self.delivery["stops"]}
        for plan in self.delivery["candidate_plans"]:
            segments = plan["route"]["segments"]
            self.assertEqual(len(segments), len(plan["ordered_stop_ids"]))
            for index, (segment, stop_id) in enumerate(
                zip(segments, plan["ordered_stop_ids"], strict=False)
            ):
                stop = stops[stop_id]
                self.assertEqual(segment["end"], [stop["latitude"], stop["longitude"]])
                arrival = parse_time(segment["estimated_end"])
                self.assertGreaterEqual(
                    arrival,
                    parse_time(stop["earliest_time"]),
                    f"{plan['id']} arrives before {stop_id} opens",
                )
                self.assertLessEqual(
                    arrival, parse_time(stop["latest_time"]), f"{plan['id']} misses {stop_id}"
                )
                if index:
                    previous_stop = stops[plan["ordered_stop_ids"][index - 1]]
                    previous_end = parse_time(segments[index - 1]["estimated_end"])
                    self.assertGreaterEqual(
                        parse_time(segment["estimated_start"]),
                        previous_end + timedelta(minutes=previous_stop["service_duration_minutes"]),
                    )
            critical_stops = [stop for stop in stops.values() if stop["priority"] == "critical"]
            self.assertTrue(critical_stops)

    def test_policy_values_and_reference_ranges_are_within_contract_bounds(self) -> None:
        risk = self.policy["thermal_risk"]
        self.assertLessEqual(risk["thermal_change_threshold"], 1)
        for reference in risk["reference_ranges"].values():
            self.assertLess(reference["lower"], reference["upper"])
        for key in (
            "max_delivery_delay_minutes",
            "max_delivery_extra_travel_minutes",
            "max_delivery_detour_percent",
        ):
            self.assertGreaterEqual(self.policy["delivery"][key], 0)
        for section in (self.policy["delivery"], self.policy["pedestrian"]):
            self.assertGreater(section["material_improvement_percent"], 0)
            self.assertLessEqual(section["material_improvement_percent"], 100)
        self.assertGreaterEqual(self.policy["pedestrian"]["max_detour_percent"], 0)
        for timeout in self.policy["providers"].values():
            self.assertGreater(timeout, 0)
            self.assertLessEqual(timeout, 60)
        self.assertAlmostEqual(sum(self.policy["delivery"]["cost_weights"].values()), 1.0)
        for profile in self.policy["pedestrian"]["profiles"].values():
            self.assertAlmostEqual(sum(profile.values()), 1.0)

    def test_pedestrian_changed_snapshot_exceeds_material_change_threshold(self) -> None:
        snapshots = {snapshot["id"]: snapshot for snapshot in self.thermal["snapshots"]}
        balanced = next(
            route
            for route in self.pedestrian["candidate_routes"]
            if route["id"] == "walk_route_balanced"
        )
        duration = sum(segment["duration_minutes"] for segment in balanced["segments"])
        initial = (
            plan_exposure(
                {"route": {"segments": balanced["segments"]}},
                snapshots["pedestrian_thermal_initial"],
                self.policy,
            )[0]
            / duration
        )
        changed = (
            plan_exposure(
                {"route": {"segments": balanced["segments"]}},
                snapshots["pedestrian_thermal_changed"],
                self.policy,
            )[0]
            / duration
        )
        self.assertGreaterEqual(
            abs(changed - initial), self.policy["thermal_risk"]["thermal_change_threshold"]
        )

    def test_construction_is_fixed_demo_only(self) -> None:
        self.assertEqual(self.construction["data_kind"], "simulated")
        self.assertTrue(self.construction["expected_conflict_task_ids"])
        task_ids = {task["id"] for task in self.construction["tasks"]}
        self.assertTrue(set(self.construction["expected_conflict_task_ids"]).issubset(task_ids))
        self.assertEqual(
            {entry["task_id"] for entry in self.construction["optimized_schedule"]}, task_ids
        )

    def test_required_ids_are_unique_within_their_scopes(self) -> None:
        def assert_unique(values: list[str], scope: str) -> None:
            self.assertEqual(len(values), len(set(values)), f"duplicate ID in {scope}")

        assert_unique(
            [scenario["scenario_id"] for scenario in self.manifest["scenarios"]], "scenarios"
        )
        assert_unique([plan["id"] for plan in self.delivery["candidate_plans"]], "delivery plans")
        assert_unique(
            [route["id"] for route in self.pedestrian["candidate_routes"]], "pedestrian routes"
        )
        assert_unique([stop["id"] for stop in self.delivery["stops"]], "delivery stops")
        assert_unique([task["id"] for task in self.construction["tasks"]], "construction tasks")
        assert_unique(
            [snapshot["id"] for snapshot in self.thermal["snapshots"]], "thermal snapshots"
        )

    def test_construction_fixture_excludes_prohibited_data_fields(self) -> None:
        prohibited_field_tokens = {
            "worker",
            "workers",
            "employee",
            "employees",
            "payroll",
            "dependency",
            "dependencies",
            "attendance",
            "integration",
            "integrations",
        }

        def assert_no_prohibited_fields(value: object, path: str = "construction") -> None:
            if isinstance(value, dict):
                for key, nested_value in value.items():
                    normalized_key = key.lower().replace("-", "_").replace(" ", "_")
                    self.assertTrue(
                        prohibited_field_tokens.isdisjoint(normalized_key.split("_")),
                        f"prohibited field at {path}.{key}",
                    )
                    assert_no_prohibited_fields(nested_value, f"{path}.{key}")
            elif isinstance(value, list):
                for index, nested_value in enumerate(value):
                    assert_no_prohibited_fields(nested_value, f"{path}[{index}]")

        assert_no_prohibited_fields(self.construction)


if __name__ == "__main__":
    unittest.main()
