"""HF-18 clean-environment Space packaging verification."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_hf18_space_metadata_and_runtime_manifest_are_consistent() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    assert readme.startswith("---\n")
    metadata, delimiter, remainder = readme[4:].partition("\n---\n")
    assert delimiter
    assert remainder.startswith("\n# HeatFlow AI")
    for setting in (
        "sdk: gradio",
        "sdk_version: 5.50.0",
        "python_version: 3.12",
        "app_file: app.py",
    ):
        assert setting in metadata

    runtime_requirements = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert "gradio==5.50.0" in runtime_requirements
    assert "pytest" not in runtime_requirements
    assert "ruff" not in runtime_requirements

    development_requirements = (PROJECT_ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "-r requirements.txt" in development_requirements
    assert "pytest>=8.0,<9.0" in development_requirements
    assert "ruff>=0.8,<1.0" in development_requirements


def _clean_runtime_copy(destination: Path) -> None:
    shutil.copy2(PROJECT_ROOT / "app.py", destination / "app.py")
    shutil.copytree(
        PROJECT_ROOT / "src",
        destination / "src",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copytree(PROJECT_ROOT / "data", destination / "data")
    shutil.copytree(PROJECT_ROOT / "tests", destination / "tests")
    shutil.copy2(PROJECT_ROOT / "pyproject.toml", destination / "pyproject.toml")


def _sanitized_environment() -> dict[str, str]:
    environment = {"PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1"}
    environment["PYTHONNOUSERSITE"] = "1"
    return environment


def _run_clean(command: list[str], runtime: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=runtime,
        env=_sanitized_environment(),
        capture_output=True,
        text=True,
        check=False,
    )


def test_hf18_space_entrypoint_and_demo_workflow_run_without_env_or_network(tmp_path: Path) -> None:
    """A fresh runtime builds the Space and completes the primary offline flow."""
    runtime = tmp_path / "clean-space-runtime"
    runtime.mkdir()
    _clean_runtime_copy(runtime)

    assert not (runtime / ".env").exists()
    import_probe = _run_clean(
        [
            sys.executable,
            "-c",
            "\n".join(
                (
                    "import socket",
                    "def network_forbidden(*_args, **_kwargs):",
                    "    raise AssertionError('Space startup opened a network connection')",
                    "socket.socket.connect = network_forbidden",
                    "import app",
                    "config = str(app.demo.get_config_file())",
                    "assert 'Delivery Fleet' in config",
                    "assert 'CoolRoute' in config",
                    "assert 'Construction Demo' in config",
                    "assert 'About / Architecture' in config",
                )
            ),
        ],
        runtime,
    )
    assert import_probe.returncode == 0, import_probe.stderr

    workflow_probe = _run_clean(
        [sys.executable, "-m", "pytest", "-q", "tests/unit/test_hf17_acceptance.py"], runtime
    )
    assert workflow_probe.returncode == 0, workflow_probe.stdout + workflow_probe.stderr
