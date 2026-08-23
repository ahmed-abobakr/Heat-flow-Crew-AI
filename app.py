"""Hugging Face Spaces entry point for HeatFlow AI."""

from src.config import configure_logging, get_settings
from src.ui.app_ui import build_app


def create_app():
    settings = get_settings()
    configure_logging(settings)
    return build_app(settings)


demo = create_app()

if __name__ == "__main__":
    demo.launch()
