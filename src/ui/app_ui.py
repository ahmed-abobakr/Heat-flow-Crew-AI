"""Presentation-only Gradio shell for the incremental HeatFlow workflows."""

from __future__ import annotations

import gradio as gr

from src.config import Settings
from src.domain.enums import JourneyPreference
from src.observability import log_audit_event
from src.ui.construction_demo import ConstructionDemoController, ConstructionDemoTabSession
from src.ui.cool_route import (
    CoolRouteController,
    CoolRouteTabSession,
    _coordinate,
)
from src.ui.delivery_fleet import DeliveryFleetController, DeliveryTabSession


def _safe_workflow_error(workflow: str) -> str:
    """Return a stable, actionable UI message without exception details."""
    log_audit_event("ui_callback_failure", outcome="failed", error_category="callback_failure")
    return f"{workflow} demo could not be completed. Reset the demo and try again."


def build_app(
    settings: Settings,
    delivery_controller: DeliveryFleetController | None = None,
    cool_route_controller: CoolRouteController | None = None,
    construction_controller: ConstructionDemoController | None = None,
) -> gr.Blocks:
    data_status = (
        "simulated offline data" if settings.using_demo_fallback else "configured live providers"
    )
    with gr.Blocks(title="HeatFlow AI") as app:
        gr.Markdown("# HeatFlow AI")
        gr.Markdown(
            "Compare **modeled thermal exposure** for fixed operational alternatives. "
            "This MVP provides relative environmental comparisons, not medical advice."
        )
        gr.Markdown(
            f"**Runtime status:** {data_status}. Configuration v{settings.configuration_version}."
        )
        with gr.Tab("Delivery Fleet"):
            _build_delivery_tab(delivery_controller)
        with gr.Tab("CoolRoute"):
            _build_cool_route_tab(cool_route_controller)
        with gr.Tab("Construction Demo"):
            _build_construction_demo_tab(construction_controller)
        with gr.Tab("About / Architecture"):
            _build_about_tab()
    return app


def _build_delivery_tab(controller: DeliveryFleetController | None) -> None:
    gr.Markdown(
        "Demo scenario — delivery orders, traffic assumptions, route geometry, and modeled results "
        "are simulated unless clearly labelled otherwise."
    )
    gr.Markdown(
        "HeatFlow compares modeled environmental thermal exposure for operational planning. "
        "It is not "
        "medical advice, does not predict heat illness, and does not guarantee safety."
    )
    if controller is None:
        gr.Markdown(
            "Delivery workflow is unavailable because application services are not configured."
        )
        return

    session_state = gr.State(value=None)
    with gr.Row():
        run_button = gr.Button("Run demo", variant="primary")
        change_button = gr.Button("Simulate material thermal change", interactive=False)
        reset_button = gr.Button("Reset demo")
    error = gr.Markdown(visible=False)
    summary = gr.Markdown("Run the demo to view constrained delivery alternatives.")
    provenance = gr.Markdown()
    decision = gr.Markdown()
    kpis = gr.Dataframe(
        headers=[
            "Comparison role",
            "Plan",
            "Constraint status",
            "Distance",
            "Travel time",
            "Modeled exposure",
            "High-heat minutes",
            "Delivery delay",
            "Baseline exposure delta",
            "Reference exposure delta",
        ],
        interactive=False,
        label="Baseline, active/reference, and recommendation KPIs",
    )
    route = gr.Markdown()
    candidates = gr.Dataframe(
        headers=[
            "Plan",
            "Constraint status",
            "Reasons",
            "Distance",
            "Travel time",
            "Modeled exposure",
            "High-heat minutes",
            "Delivery delay",
            "Weighted cost",
            "Rank",
            "Baseline exposure delta",
            "Reference exposure delta",
            "Metric snapshot",
        ],
        interactive=False,
        label="Validated candidate comparison",
    )
    timeline = gr.Markdown()

    async def run(session: DeliveryTabSession | None):
        try:
            updated = await controller.run_demo(session)
            return _outputs(updated, controller, "")
        except Exception:
            return _error_outputs(session, _safe_workflow_error("Delivery"))

    async def change(session: DeliveryTabSession | None):
        if session is None:
            return _error_outputs(
                session, "Run the delivery demo before simulating a thermal change."
            )
        try:
            updated = await controller.simulate_thermal_change(session)
            return _outputs(updated, controller, "")
        except Exception:
            return _error_outputs(session, _safe_workflow_error("Delivery"))

    def reset():
        return (
            None,
            gr.Markdown("Run the demo to view constrained delivery alternatives."),
            gr.Markdown(),
            gr.Markdown(),
            [],
            gr.Markdown(),
            [],
            gr.Markdown(),
            gr.Button(interactive=True),
            gr.Button(interactive=False),
            gr.Markdown(visible=False),
        )

    output_components = [
        session_state,
        summary,
        provenance,
        decision,
        kpis,
        route,
        candidates,
        timeline,
        run_button,
        change_button,
        error,
    ]
    run_button.click(run, inputs=session_state, outputs=output_components)
    change_button.click(change, inputs=session_state, outputs=output_components)
    reset_button.click(reset, outputs=output_components)


def _outputs(session: DeliveryTabSession, controller: DeliveryFleetController, message: str):
    assert session.result is not None
    view = controller.view(session.result, session.decision)
    return (
        session,
        view.summary_markdown,
        view.provenance_markdown,
        view.decision_markdown,
        view.kpi_rows,
        view.route_markdown,
        view.candidate_rows,
        view.timeline_markdown,
        gr.Button(interactive=False),
        gr.Button(interactive=True),
        gr.Markdown(message, visible=bool(message)),
    )


def _error_outputs(session: DeliveryTabSession | None, message: str):
    return (
        session,
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.Button(interactive=session is not None),
        gr.Markdown(message, visible=True),
    )


def _build_cool_route_tab(controller: CoolRouteController | None) -> None:
    gr.Markdown(
        "Demo journey — route geometry and modeled thermal results are simulated unless clearly "
        "labelled otherwise."
    )
    gr.Markdown(
        "CoolRoute compares modeled environmental thermal exposure for walking alternatives. "
        "It is not medical advice, does not predict heat illness, and does not guarantee safety."
    )
    if controller is None:
        gr.Markdown(
            "CoolRoute workflow is unavailable because application services are not configured."
        )
        return

    journey = controller.journey
    gr.Markdown(
        f"**Origin:** {_coordinate(journey.origin)}  \n"
        f"**Destination:** {_coordinate(journey.destination)}"
    )
    session_state = gr.State(value=None)
    preference = gr.Dropdown(
        choices=[("Balanced", "balanced"), ("Cooler", "cooler"), ("Faster", "faster")],
        value="balanced",
        label="Walking preference",
        interactive=True,
    )
    with gr.Row():
        run_button = gr.Button("Run demo", variant="primary")
        hotspot_button = gr.Button("Simulate hotspot change", interactive=False)
        reset_button = gr.Button("Reset demo")
    error = gr.Markdown(visible=False)
    summary = gr.Markdown("Run the demo to compare pedestrian alternatives.")
    provenance = gr.Markdown()
    decision = gr.Markdown()
    kpis = gr.Dataframe(
        headers=[
            "Comparison role",
            "Route",
            "Eligibility",
            "Walking time",
            "Distance",
            "Modeled exposure",
            "High-heat minutes",
            "Fastest walking-time delta",
            "Fastest distance delta",
            "Fastest exposure delta",
            "Fastest high-heat delta",
            "Reference walking-time delta",
            "Reference distance delta",
            "Reference exposure delta",
            "Reference high-heat delta",
        ],
        interactive=False,
        label="Fastest, coolest, reference, and recommendation KPIs",
    )
    route = gr.Markdown()
    candidates = gr.Dataframe(
        headers=[
            "Route ID",
            "Label",
            "Role",
            "Eligibility",
            "Reasons",
            "Walking time",
            "Distance",
            "Modeled exposure",
            "High-heat minutes",
            "Normalized terms",
            "Weighted cost",
            "Rank",
            "Fastest exposure delta",
            "Coolest exposure delta",
            "Reference exposure delta",
            "Metric snapshot",
        ],
        interactive=False,
        label="Validated pedestrian route comparison",
    )
    timeline = gr.Markdown()

    async def run(selected: str, session: CoolRouteTabSession | None):
        try:
            updated = await controller.run_demo(JourneyPreference(selected), session)
            return _cool_route_outputs(updated, controller, "")
        except Exception:
            return _cool_route_error_outputs(session, _safe_workflow_error("CoolRoute"))

    async def hotspot(session: CoolRouteTabSession | None):
        if session is None:
            return _cool_route_error_outputs(
                session, "Run the CoolRoute demo before simulating a hotspot change."
            )
        try:
            updated = await controller.simulate_hotspot_change(session)
            return _cool_route_outputs(updated, controller, "")
        except Exception:
            return _cool_route_error_outputs(session, _safe_workflow_error("CoolRoute"))

    def reset():
        return (
            None,
            gr.Markdown("Run the demo to compare pedestrian alternatives."),
            gr.Markdown(),
            gr.Markdown(),
            [],
            gr.Markdown(),
            [],
            gr.Markdown(),
            gr.Button(interactive=True),
            gr.Button(interactive=False),
            gr.Markdown(visible=False),
        )

    outputs = [
        session_state,
        summary,
        provenance,
        decision,
        kpis,
        route,
        candidates,
        timeline,
        run_button,
        hotspot_button,
        error,
    ]
    run_button.click(run, inputs=[preference, session_state], outputs=outputs)
    hotspot_button.click(hotspot, inputs=session_state, outputs=outputs)
    reset_button.click(reset, outputs=outputs)


def _cool_route_outputs(
    session: CoolRouteTabSession, controller: CoolRouteController, message: str
):
    assert session.result is not None
    view = controller.view(session.result, session.decision)
    return (
        session,
        view.summary_markdown,
        view.provenance_markdown,
        view.decision_markdown,
        view.kpi_rows,
        view.route_markdown,
        view.candidate_rows,
        view.timeline_markdown,
        gr.Button(interactive=False),
        gr.Button(interactive=True),
        gr.Markdown(message, visible=bool(message)),
    )


def _cool_route_error_outputs(session: CoolRouteTabSession | None, message: str):
    return (
        session,
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.Button(interactive=session is not None),
        gr.Markdown(message, visible=True),
    )


def _build_construction_demo_tab(controller: ConstructionDemoController | None) -> None:
    gr.Markdown(
        "Demonstration scenario — not integrated with a live construction-management system."
    )
    gr.Markdown(
        "HeatFlow compares modeled environmental thermal exposure for fixed work schedules. "
        "It is not medical advice, does not predict heat illness, and does not guarantee safety."
    )
    if controller is None:
        gr.Markdown(
            "Construction demo is unavailable because application services are not configured."
        )
        return

    session_state = gr.State(value=None)
    with gr.Row():
        run_button = gr.Button("Run demo", variant="primary")
        reset_button = gr.Button("Reset demo")
    error = gr.Markdown(visible=False)
    summary = gr.Markdown("Run the demo to compare the fixed construction schedules.")
    provenance = gr.Markdown()
    decision = gr.Markdown()
    high_risk = gr.Markdown()
    kpis = gr.Dataframe(
        headers=[
            "Comparison role",
            "Schedule",
            "Eligibility",
            "Reasons",
            "High-risk conflicts",
            "Modeled exposure",
            "Priority penalty",
            "Shifted tasks",
            "Total shift",
            "Weighted cost",
            "Rank",
            "Exposure delta (vs original)",
            "Shift delta (vs original)",
        ],
        interactive=False,
        label="Original, alternative, and recommendation KPIs",
    )
    schedule = gr.Dataframe(
        headers=[
            "Schedule",
            "Role",
            "Task ID",
            "Task",
            "Type",
            "Indoor/outdoor",
            "Priority",
            "Planned start (UTC)",
            "Duration (min)",
            "Modeled risk",
            "High-risk conflict",
            "Exposure (risk-min)",
            "Shift (min)",
        ],
        interactive=False,
        label="Fixed schedule comparison",
    )
    timeline = gr.Markdown()

    async def run(session: ConstructionDemoTabSession | None):
        try:
            updated = await controller.run_demo(session)
            return _construction_outputs(updated, controller, "")
        except Exception:
            return _construction_error_outputs(session, _safe_workflow_error("Construction"))

    def reset():
        return (
            None,
            gr.Markdown("Run the demo to compare the fixed construction schedules."),
            gr.Markdown(),
            gr.Markdown(),
            gr.Markdown(),
            [],
            [],
            gr.Markdown(),
            gr.Button(interactive=True),
            gr.Markdown(visible=False),
        )

    output_components = [
        session_state,
        summary,
        provenance,
        decision,
        high_risk,
        kpis,
        schedule,
        timeline,
        run_button,
        error,
    ]
    run_button.click(run, inputs=session_state, outputs=output_components)
    reset_button.click(reset, outputs=output_components)


def _build_about_tab() -> None:
    """Render the implemented architecture and product boundaries without workflow logic."""
    gr.Markdown(
        """## About HeatFlow AI

HeatFlow compares **modeled environmental thermal exposure** to support
operational comparisons. It is not medical advice, does not predict heat
illness, and does not guarantee safety.

### Implemented decision flow

```text
Normalized provider or repository data
  → deterministic thermal-risk, exposure, and optimization calculations
  → bounded CrewAI selection or deterministic fallback selection
  → policy validation against the current snapshot and candidate set
  → authorized in-memory session-state update
```

Providers supply normalized inputs. Deterministic Python calculates metrics,
constraints, and rankings. An agent can select only from validated candidates;
when that path is unavailable, the deterministic fallback follows the same
policy validation. The UI displays the resulting metrics, provenance, and safe
high-level events—it does not calculate or authorize decisions.

### Demo boundaries

- Delivery Fleet and CoolRoute are the functional MVP workflows.
- Construction Demo uses fixed scenario data only; it is not integrated with a
  live construction-management system.
- The application is a single Gradio/Python process with session-local,
  in-memory workflow state and no database.
- Thermal source/freshness and fallback status are shown with each result.
- Raw provider payloads, credentials, prompts, and private agent reasoning are
  never displayed.
"""
    )


def _construction_outputs(
    session: ConstructionDemoTabSession, controller: ConstructionDemoController, message: str
):
    assert session.result is not None
    view = controller.view(session.result, session.decision)
    return (
        session,
        view.summary_markdown,
        view.provenance_markdown,
        view.decision_markdown,
        view.high_risk_markdown,
        view.kpi_rows,
        view.schedule_rows,
        view.timeline_markdown,
        gr.Button(interactive=False),
        gr.Markdown(message, visible=bool(message)),
    )


def _construction_error_outputs(
    session: ConstructionDemoTabSession | None, message: str
):
    return (
        session,
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.skip(),
        gr.Button(interactive=True),
        gr.Markdown(message, visible=True),
    )
