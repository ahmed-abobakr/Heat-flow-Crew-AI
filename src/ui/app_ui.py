"""Presentation-only Gradio shell for the incremental HeatFlow workflows."""

from __future__ import annotations

import gradio as gr

from src.config import Settings


def build_app(settings: Settings) -> gr.Blocks:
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
            gr.Markdown("Delivery planning will be available here in HF-08 and HF-09.")
        with gr.Tab("CoolRoute"):
            gr.Markdown("Pedestrian route comparison will be available here in HF-10 and HF-11.")
        with gr.Tab("Construction demo"):
            gr.Markdown("Fixed construction demonstration will be available in HF-14.")
    return app
