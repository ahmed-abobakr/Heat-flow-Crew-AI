"""Presentation-only Gradio shell for the incremental HeatFlow workflows."""

from __future__ import annotations

import gradio as gr

from src.config import Settings
from src.ui.delivery_fleet import DeliveryFleetController, DeliveryTabSession


def build_app(
    settings: Settings, delivery_controller: DeliveryFleetController | None = None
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
            gr.Markdown("Pedestrian route comparison will be available here in HF-10 and HF-11.")
        with gr.Tab("Construction demo"):
            gr.Markdown("Fixed construction demonstration will be available in HF-14.")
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
        except ValueError as exc:
            return _error_outputs(session, str(exc))

    async def change(session: DeliveryTabSession | None):
        if session is None:
            return _error_outputs(
                session, "Run the delivery demo before simulating a thermal change."
            )
        try:
            updated = await controller.simulate_thermal_change(session)
            return _outputs(updated, controller, "")
        except ValueError as exc:
            return _error_outputs(session, str(exc))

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
    view = controller.view(session.result)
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
