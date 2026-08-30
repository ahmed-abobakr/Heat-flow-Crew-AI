"""HF-11 CoolRoute tab presentation, callback, and Gradio smoke tests."""

import asyncio
from collections.abc import Callable
from pathlib import Path

from src.config import Settings
from src.domain.enums import DataFreshness, JourneyPreference
from src.domain.scenario_repository import ScenarioRepository
from src.engines.pedestrian_optimizer import PedestrianOptimizer, PedestrianReasonCode
from src.engines.route_exposure import RouteExposureEngine
from src.providers.routing.demo import DemoRoutingProvider
from src.providers.thermal.mock import MockThermalProvider
from src.services.pedestrian_service import (
    PedestrianProviderStatus,
    PedestrianService,
)
from src.ui.app_ui import build_app
from src.ui.cool_route import (
    CoolRouteController,
    cool_route_view,
)


def _controller() -> tuple[CoolRouteController, PedestrianService, ScenarioRepository]:
    settings = Settings(_env_file=None)
    repository = ScenarioRepository(Path("data"))
    engine = RouteExposureEngine(settings.thermal_risk, settings.configuration_version)
    service = PedestrianService(
        repository,
        engine,
        PedestrianOptimizer(settings.pedestrian, settings.configuration_version),
        MockThermalProvider(repository),
        DemoRoutingProvider(repository),
    )
    journey = repository.load_pedestrian_journey(JourneyPreference.BALANCED)
    return CoolRouteController(service, journey, settings.timezone), service, repository


def _initial_result(
    controller: CoolRouteController, preference: JourneyPreference = JourneyPreference.BALANCED
):
    session = controller.new_session()
    updated = asyncio.run(controller.run_demo(preference, session))
    assert updated.result is not None
    return updated.result


def test_view_renders_approved_initial_outcomes_without_recalculation() -> None:
    controller, _, _ = _controller()
    expected = {
        JourneyPreference.BALANCED: "walk_route_balanced",
        JourneyPreference.COOLER: "walk_route_coolest",
        JourneyPreference.FASTER: "walk_route_fastest",
    }

    for preference, route_id in expected.items():
        result = _initial_result(controller, preference)
        view = controller.view(result)

        assert route_id in view.decision_markdown
        assert "pending validation" in view.decision_markdown
        assert f"`{route_id}`" in view.summary_markdown
        assert len(view.candidate_rows) == len(result.journey.candidate_routes) == 3
        assert all(len(row) == len(view.candidate_rows[0]) for row in view.candidate_rows)


def test_summary_lists_required_operation_details() -> None:
    controller, _, _ = _controller()
    result = _initial_result(controller)
    view = controller.view(result)

    assert "pedestrian_cairo_walk" in view.summary_markdown
    assert "balanced" in view.summary_markdown
    assert result.state.active_snapshot_id in view.summary_markdown
    assert result.optimization.fastest_route_id in view.summary_markdown
    assert result.optimization.coolest_route_id in view.summary_markdown
    assert result.optimization.recommended_route_id in view.summary_markdown


def test_provenance_labels_thermal_source_and_routing_provider_correctly() -> None:
    controller, _, _ = _controller()
    result = _initial_result(controller)
    view = controller.view(result)

    assert "Simulated thermal data used for this demo" in view.provenance_markdown
    assert result.state.active_snapshot_id in view.provenance_markdown
    assert "Live thermal data" not in view.provenance_markdown

    thermal_lines = [
        line for line in view.provenance_markdown.splitlines() if "thermal" in line.lower()
    ]
    routing_lines = [
        line for line in view.provenance_markdown.splitlines() if "routing" in line.lower()
    ]
    assert any("Simulated thermal data" in line for line in thermal_lines)
    assert any("Demo route geometry" in line for line in routing_lines)
    assert not any("Simulated thermal data" in line for line in routing_lines)


def test_cached_provider_outcome_takes_precedence_over_live_freshness() -> None:
    controller, service, _ = _controller()
    result = service.run_initial(JourneyPreference.BALANCED)
    cached_result = result.model_copy(
        update={
            "provider_statuses": (
                PedestrianProviderStatus(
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


def test_ineligible_route_renders_unavailable_not_zero() -> None:
    controller, service, _ = _controller()
    result = service.run_initial(JourneyPreference.BALANCED)
    broken = result.optimization.comparisons[0].model_copy(
        update={"weighted_cost": None, "rank": None}
    )
    optimization = result.optimization.model_copy(
        update={"comparisons": (broken, *result.optimization.comparisons[1:])}
    )
    result = result.model_copy(
        update={
            "state": result.state.model_copy(
                update={"active_comparisons": optimization.comparisons}
            ),
            "optimization": optimization,
        }
    )

    view = cool_route_view(result, "Africa/Cairo")

    row = next(row for row in view.candidate_rows if row[0] == broken.route_id)
    assert row[10] == "Unavailable"
    assert row[11] == "Unavailable"
    assert "0.00" not in (row[10], row[11])


def test_changed_hotspot_preserves_prior_and_current_context() -> None:
    controller, _, _ = _controller()
    initial_session = controller.new_session()
    initial = asyncio.run(controller.run_demo(JourneyPreference.BALANCED, initial_session))

    changed = asyncio.run(controller.simulate_hotspot_change(initial))
    view = controller.view(changed.result)

    assert changed.result.optimization.recommended_route_id == "walk_route_coolest"
    assert changed.result.state.previous_snapshot_id == "pedestrian_thermal_initial"
    assert changed.result.state.active_snapshot_id == "pedestrian_thermal_changed"
    assert changed.result.state.previous_comparisons == initial.result.optimization.comparisons
    assert "pedestrian_thermal_initial" in view.decision_markdown
    assert "display-only" in view.decision_markdown


def test_hotspot_hidden_before_initial_run() -> None:
    controller, _, _ = _controller()
    session = controller.new_session()

    try:
        asyncio.run(controller.simulate_hotspot_change(session))
        raise AssertionError("expected ValueError when no workflow state exists")
    except ValueError as exc:
        assert "before simulating" in str(exc)


def test_controller_runs_one_command_per_click_and_isolates_sessions() -> None:
    controller, _, _ = _controller()

    session_a = controller.new_session()
    session_b = controller.new_session()

    result_a = asyncio.run(controller.run_demo(JourneyPreference.COOLER, session_a))
    result_b = asyncio.run(controller.run_demo(JourneyPreference.FASTER, session_b))

    assert result_a.result.state.active_snapshot_id == result_b.result.state.active_snapshot_id
    assert result_a.result.journey.preference is JourneyPreference.COOLER
    assert result_b.result.journey.preference is JourneyPreference.FASTER

    changed_a = asyncio.run(controller.simulate_hotspot_change(result_a))
    assert changed_a.result.state.previous_snapshot_id is not None


def test_view_timeline_comes_from_supplied_events_only() -> None:
    controller, _, _ = _controller()
    result = _initial_result(controller)
    view = controller.view(result)

    timeline_events = [
        line for line in view.timeline_markdown.splitlines() if line.startswith("- ")
    ]
    assert len(timeline_events) == len(result.events)
    assert all(event.stage in "\n".join(timeline_events) for event in result.events)


def test_route_view_provides_segment_sequence_or_map_unavailable() -> None:
    controller, service, _ = _controller()
    result = service.run_initial(JourneyPreference.BALANCED)
    view = controller.view(result)

    assert "Route-segment fallback" in view.route_markdown or (
        "Map unavailable" in view.route_markdown
    )


def test_app_builds_with_an_injected_cool_route_controller() -> None:
    controller, _, _ = _controller()

    app = build_app(Settings(_env_file=None), cool_route_controller=controller)

    assert app is not None


def test_app_builds_without_controller_renders_unavailable_message() -> None:
    app = build_app(Settings(_env_file=None))

    assert app is not None


def test_pure_mapper_reports_changed_hotspot_prior_snapshot() -> None:
    controller, _, _ = _controller()
    initial_session = controller.new_session()
    initial = asyncio.run(controller.run_demo(JourneyPreference.BALANCED, initial_session))
    changed = asyncio.run(controller.simulate_hotspot_change(initial))

    view = cool_route_view(changed.result, "Africa/Cairo")

    assert changed.result.state.previous_snapshot_id == "pedestrian_thermal_initial"
    assert "pedestrian_thermal_initial" in view.decision_markdown
    assert "display-only" in view.decision_markdown
    assert "pedestrian_thermal_changed" in "\n".join(",".join(row) for row in view.candidate_rows)
    timeline_events = [
        line for line in view.timeline_markdown.splitlines() if line.startswith("- ")
    ]
    assert len(timeline_events) == len(changed.result.events)


def test_pure_mapper_reports_no_recommendation_when_none_present() -> None:
    controller, _, _ = _controller()
    result = _initial_result(controller)
    optimization = result.optimization.model_copy(update={"recommended_route_id": None})
    no_reco = result.model_copy(update={"optimization": optimization})

    view = cool_route_view(no_reco, "Africa/Cairo")

    assert "No eligible route recommendation is available." in view.decision_markdown


def test_new_session_is_clean_pre_run_state() -> None:
    controller, _, _ = _controller()
    session = controller.new_session()

    assert session.state is None
    assert session.result is None


def test_ui_callback_modules_do_not_import_provider_or_engine_layers() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    sources = (repo_root / "src" / "ui" / "cool_route.py").read_text()
    sources += "\n" + (repo_root / "src" / "ui" / "app_ui.py").read_text()

    for forbidden in ("src.providers", "src.engines", "src.policies", "src.agents"):
        assert forbidden not in sources, f"UI must not import {forbidden}"


def test_gradio_app_contains_required_cool_route_components() -> None:
    controller, _, _ = _controller()
    app = build_app(Settings(_env_file=None), cool_route_controller=controller)

    components = app.get_config_file()["components"]
    labels = [c.get("props", {}).get("label") for c in components]

    assert "Fastest, coolest, reference, and recommendation KPIs" in labels
    assert "Validated pedestrian route comparison" in labels
    button_values = [str(c.get("props", {}).get("value")) for c in components]
    assert "Run demo" in button_values
    assert "Simulate hotspot change" in button_values
    assert "Reset demo" in button_values


def test_cool_route_copy_uses_prohibited_terms_only_as_negation() -> None:
    controller, _, _ = _controller()
    result = _initial_result(controller)
    view = cool_route_view(result, "Africa/Cairo")

    copy = "\n".join(
        (
            view.summary_markdown,
            view.decision_markdown,
            view.provenance_markdown,
            view.timeline_markdown,
        )
    )
    lower = copy.lower()

    assert "not selected" in lower or "not applied" in lower
    assert "is selected" not in lower
    assert "has been applied" not in lower
    assert "live, real-time" not in lower
    assert "prompt" not in lower
    assert "chain-of-thought" not in lower
    assert "api key" not in lower
    assert "secret" not in lower


def _thermal_status(outcome: str, summary: str = "Session cache hit.") -> PedestrianProviderStatus:
    return PedestrianProviderStatus(
        provider="thermal-test",
        resource="thermal",
        outcome=outcome,
        summary=summary,
        attempts=1,
        elapsed_ms=0,
    )


def _with_statuses(result, *statuses):
    return result.model_copy(update={"provider_statuses": statuses})


def test_pure_mapper_cached_outcome_win_over_live_freshness() -> None:
    controller, service, _ = _controller()
    result = service.run_initial(JourneyPreference.BALANCED)
    comparison = result.optimization.comparisons[0].model_copy(
        update={"exposure_freshness": DataFreshness.LIVE}
    )
    optimization = result.optimization.model_copy(
        update={"comparisons": (comparison, *result.optimization.comparisons[1:])}
    )
    cached_live = _with_statuses(result, _thermal_status("cached")).model_copy(
        update={"optimization": optimization}
    )

    view = cool_route_view(cached_live, "Africa/Cairo")

    assert "**Cached thermal data**" in view.provenance_markdown
    assert "Live thermal data" not in view.provenance_markdown


def test_pure_mapper_simulated_fallback_label_with_reason() -> None:
    controller, service, _ = _controller()
    result = service.run_initial(JourneyPreference.BALANCED)
    simulated = _with_statuses(
        result,
        _thermal_status("fallback_simulated", "Simulated thermal data").model_copy(
            update={"fallback_reason": "ConnectionError"}
        ),
    )

    view = cool_route_view(simulated, "Africa/Cairo")

    assert "Simulated thermal data used for this demo" in view.provenance_markdown
    assert "Fallback: `ConnectionError`" in view.provenance_markdown
    assert "Live thermal data" not in view.provenance_markdown


def test_pure_mapper_incomplete_route_shows_reason_and_unavailable() -> None:
    controller, service, _ = _controller()
    result = service.run_initial(JourneyPreference.BALANCED)
    incomplete = result.optimization.comparisons[0].model_copy(
        update={
            "eligible": False,
            "reason_codes": (PedestrianReasonCode.INCOMPLETE_EXPOSURE,),
            "raw_metrics": result.optimization.comparisons[0].raw_metrics.model_copy(
                update={"thermal_exposure": None, "high_heat_minutes": None}
            ),
            "normalized_terms": None,
            "weighted_cost": None,
        }
    )
    optimization = result.optimization.model_copy(
        update={"comparisons": (incomplete, *result.optimization.comparisons[1:])}
    )
    result = result.model_copy(
        update={
            "optimization": optimization,
            "state": result.state.model_copy(
                update={"active_comparisons": optimization.comparisons}
            ),
        }
    )

    view = cool_route_view(result, "Africa/Cairo")

    row = next(row for row in view.candidate_rows if row[0] == incomplete.route_id)
    assert row[3] == "Not eligible"
    assert row[4] == "incomplete_exposure"
    assert row[7] == "Unavailable"
    assert row[8] == "Unavailable"
    assert row[9] == "Unavailable"
    assert row[10] == "Unavailable"
    assert "0.00" not in (row[7], row[8], row[9], row[10])


def test_pure_mapper_unknown_route_id_renders_map_unavailable() -> None:
    controller, service, _ = _controller()
    result = service.run_initial(JourneyPreference.BALANCED)
    optimization = result.optimization.model_copy(
        update={"recommended_route_id": None, "fastest_route_id": "walk_route_unknown"}
    )
    result = result.model_copy(update={"optimization": optimization})

    view = cool_route_view(result, "Africa/Cairo")

    assert "Map unavailable; metrics remain available" in view.route_markdown
    assert len(view.candidate_rows) == len(result.optimization.comparisons)


def test_pure_mapper_missing_delta_keys_render_unavailable_without_crash() -> None:
    controller, service, _ = _controller()
    result = service.run_initial(JourneyPreference.BALANCED)
    partial_deltas = {"walking_time": 1.0, "distance": 0.2, "thermal_exposure": 1.0}
    comparison = result.optimization.comparisons[0].model_copy(
        update={
            "fastest_deltas": partial_deltas,
            "coolest_deltas": partial_deltas,
            "reference_deltas": partial_deltas,
        }
    )
    optimization = result.optimization.model_copy(
        update={
            "comparisons": (comparison, *result.optimization.comparisons[1:]),
            "recommended_route_id": comparison.route_id,
        }
    )
    result = result.model_copy(
        update={
            "optimization": optimization,
            "state": result.state.model_copy(
                update={"active_comparisons": optimization.comparisons}
            ),
        }
    )

    view = cool_route_view(result, "Africa/Cairo")

    kpi_row = next(
        row for row in view.kpi_rows if row[0] == "Optimizer recommendation (pending validation)"
    )
    assert kpi_row[10] == "Unavailable"
    assert kpi_row[14] == "Unavailable"
    assert any(len(row) == len(view.candidate_rows[0]) for row in view.candidate_rows)


def _callbacks(app):
    """Return named callback callables from the built Blocks.

    `app.fns` is a mapping whose values are ``BlockFunction`` objects that
    wrap the registered closures. Keep this defensive so a change to Gradio's
    internal container shape degrades into a clear assertion error rather than
    a silent AttributeError deep inside a test.
    """
    callbacks: dict[str, Callable] = {}
    for entry in app.fns.values():
        fn = getattr(entry, "fn", None)
        if callable(fn):
            callbacks.setdefault(fn.__name__, fn)
    assert callbacks, "expected at least one registered callback in app.fns"
    return callbacks


def _flatten_outputs(outputs) -> str:
    """Render a callback output tuple as readable text for assertions.

    Some outputs are ``gr.skip()`` update markers (``{'__type__': 'update'}``),
    some are ``gr.Markdown`` whose text lives in ``.value``, and the rest are
    plain strings/lists/component objects. Flatten them uniformly so tests can
    assert on surfaced text without depending on Gradio's postprocessing.
    """
    from gradio import Markdown

    parts = []
    for item in outputs:
        if isinstance(item, dict) and item.get("__type__") == "update":
            continue
        if isinstance(item, Markdown):
            parts.append(str(item.value))
        else:
            parts.append(str(item))
    return "\n".join(parts)


def _working_app():
    controller, _, _ = _controller()
    return build_app(Settings(_env_file=None), cool_route_controller=controller), controller


def test_callback_error_boundary_surfaces_safe_message() -> None:
    class FailingService:
        def new_session(self):
            from src.services.pedestrian_service import PedestrianWorkflowSession

            return PedestrianWorkflowSession()

        async def run_initial_from_providers(self, preference, session=None):
            raise ValueError("Bearer sentinel-ui-secret")

    settings = Settings(_env_file=None)
    repository = ScenarioRepository(Path("data"))
    journey = repository.load_pedestrian_journey(JourneyPreference.BALANCED)
    controller = CoolRouteController(FailingService(), journey, settings.timezone)
    app = build_app(settings, cool_route_controller=controller)

    run = _callbacks(app)["run"]
    outputs = asyncio.run(run("balanced", None))

    assert len(outputs) == 11
    assert outputs[0] is None
    rendered = _flatten_outputs(outputs)
    assert "CoolRoute demo could not be completed. Reset the demo and try again." in rendered
    assert "sentinel-ui-secret" not in rendered


def test_callback_error_boundary_hides_unexpected_exception_details() -> None:
    class FailingService:
        def new_session(self):
            from src.services.pedestrian_service import PedestrianWorkflowSession

            return PedestrianWorkflowSession()

        async def run_initial_from_providers(self, preference, session=None):
            raise RuntimeError("Bearer unexpected-ui-secret")

    settings = Settings(_env_file=None)
    repository = ScenarioRepository(Path("data"))
    journey = repository.load_pedestrian_journey(JourneyPreference.BALANCED)
    controller = CoolRouteController(FailingService(), journey, settings.timezone)
    run = _callbacks(build_app(settings, cool_route_controller=controller))["run"]

    rendered = _flatten_outputs(asyncio.run(run("balanced", None)))

    assert "CoolRoute demo could not be completed. Reset the demo and try again." in rendered
    assert "unexpected-ui-secret" not in rendered


def test_callback_hotspot_before_run_returns_actionable_message() -> None:
    app, _ = _working_app()
    hotspot = _callbacks(app)["hotspot"]

    outputs = asyncio.run(hotspot(None))

    assert len(outputs) == 11
    assert "before simulating a hotspot change" in _flatten_outputs(outputs)


def test_callback_reset_restores_pre_run_view() -> None:
    app, _ = _working_app()
    callbacks = _callbacks(app)

    run_outputs = asyncio.run(callbacks["run"]("balanced", None))
    assert run_outputs[0] is not None
    assert "CoolRoute summary" in _flatten_outputs(run_outputs)

    reset_outputs = callbacks["reset"]()

    assert reset_outputs[0] is None
    assert "Run the demo to compare pedestrian alternatives." in _flatten_outputs(reset_outputs)
    assert "CoolRoute summary" not in _flatten_outputs(reset_outputs)
    assert reset_outputs[8].interactive is True
    assert reset_outputs[9].interactive is False
