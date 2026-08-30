"""HF-14 Construction Demo tab presentation and Gradio smoke tests."""

from __future__ import annotations

import asyncio
from pathlib import Path

import gradio as gr

from src.agents.crew import DecisionPipeline
from src.config import Settings
from src.domain.scenario_repository import ScenarioRepository
from src.engines.construction_scheduler_demo import ConstructionScheduler
from src.engines.thermal_risk import ThermalRiskEngine
from src.policies.action_policy import ActionPolicyValidator
from src.services.construction_demo_service import ConstructionDemoService
from src.services.decision_executor import DecisionExecutor
from src.ui.app_ui import build_app
from src.ui.construction_demo import ConstructionDemoController


def _controller() -> tuple[ConstructionDemoController, ConstructionDemoService]:
    settings = Settings(_env_file=None)
    repository = ScenarioRepository(Path("data"))
    service = ConstructionDemoService(
        repository,
        ConstructionScheduler(
            settings.construction,
            settings.thermal_risk,
            settings.configuration_version,
            ThermalRiskEngine(settings.thermal_risk, settings.configuration_version),
        ),
    )
    executor = DecisionExecutor(
        DecisionPipeline(ActionPolicyValidator()), construction_service=service
    )
    return ConstructionDemoController(service, settings.timezone, executor), service


def _session(controller: ConstructionDemoController):
    return asyncio.run(controller.run_demo())


def test_view_renders_approved_outcomes_without_recalculation() -> None:
    controller, _ = _controller()
    session = _session(controller)
    assert session.result is not None
    view = controller.view(session.result, session.decision)

    assert "construction_schedule_optimized" in view.summary_markdown
    assert session.decision is not None
    assert "Applied" in view.decision_markdown
    assert view.kpi_rows
    assert all(len(row) == len(view.kpi_rows[0]) for row in view.kpi_rows)
    assert view.schedule_rows
    assert all(len(row) == len(view.schedule_rows[0]) for row in view.schedule_rows)


def test_summary_and_provenance_list_required_details() -> None:
    controller, _ = _controller()
    session = _session(controller)
    assert session.result is not None
    view = controller.view(session.result)

    assert "construction_schedule_original" in view.provenance_markdown
    assert "construction_thermal_forecast" in view.provenance_markdown
    assert "Simulated thermal data used for this demo" in view.provenance_markdown
    assert "Observation/forecast time" in view.provenance_markdown
    assert "Retrieved:" in view.provenance_markdown
    assert any(
        "high-risk conflict(s)" in row[-1] or "conflict" in view.summary_markdown
        for row in view.summary_markdown
    )
    assert view.high_risk_markdown.startswith("### High-risk intervals")


def test_build_app_includes_construction_tab() -> None:
    settings = Settings(_env_file=None)
    repo = ScenarioRepository(Path("data"))
    service = ConstructionDemoService(
        repo,
        ConstructionScheduler(
            settings.construction,
            settings.thermal_risk,
            settings.configuration_version,
            ThermalRiskEngine(settings.thermal_risk, settings.configuration_version),
        ),
    )
    controller = ConstructionDemoController(service, settings.timezone)
    app = build_app(settings, construction_controller=controller)
    assert app is not None
    assert any(
        isinstance(component, gr.Button) and component.value == "Reset demo"
        for component in app.blocks.values()
    )


def test_construction_reset_callback_restores_pre_run_view() -> None:
    controller, _ = _controller()
    app = build_app(Settings(_env_file=None), construction_controller=controller)
    callbacks = {
        entry.fn.__name__: entry.fn
        for entry in app.fns.values()
        if callable(getattr(entry, "fn", None))
    }

    run_outputs = asyncio.run(callbacks["run"](None))
    assert run_outputs[0] is not None
    reset_outputs = callbacks["reset"]()

    assert reset_outputs[0] is None
    assert reset_outputs[8].interactive is True
    assert (
        "Run the demo to compare the fixed construction schedules."
        in str(reset_outputs[1].value)
    )


def test_about_tab_describes_implemented_architecture_and_boundaries() -> None:
    app = build_app(Settings(_env_file=None))
    config = str(app.get_config_file())

    assert "About / Architecture" in config
    assert "deterministic fallback selection" in config
    assert "policy validation" in config
    assert "no database" in config
    assert "fixed scenario data only" in config
    assert config.count("HeatFlow compares **modeled environmental thermal exposure**") == 1
