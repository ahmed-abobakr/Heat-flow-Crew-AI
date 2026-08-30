"""HF-19 judge-demo package consistency checks."""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DOCS = PROJECT_ROOT / "docs"


def _document(name: str) -> str:
    return (DOCS / name).read_text(encoding="utf-8")


def test_hf19_presentation_artifacts_cover_the_required_story_and_recovery() -> None:
    script = _document("hf-19-judge-demo-script.md")
    runbook = _document("hf-19-fallback-runbook.md")
    evidence_map = _document("hf-19-claim-evidence-map.md")
    capture_manifest = _document("hf-19-capture-manifest.md")
    rehearsal_record = _document("hf-19-rehearsal-record.md")

    for phrase in (
        "4–6 minutes",
        "Delivery Fleet",
        "CoolRoute",
        "Construction Demo",
        "About / Architecture",
        "SIMULATED",
        "deterministic fallback",
        "not medical advice",
    ):
        assert phrase in script

    for condition in (
        "Remote Space or browser UI will not load",
        "FortyGuard/live thermal request unavailable",
        "Routing provider unavailable",
        "Agent unavailable or timed out",
        "Stale, failed, or safe-error interaction",
    ):
        assert condition in runbook

    assert "HF-17 test report" in evidence_map
    assert "HF-18 deployment readiness" in evidence_map
    assert "CAP-01" in capture_manifest
    assert "CAP-06" in capture_manifest
    assert "human rehearsal and PM/BO/TL approval pending" in rehearsal_record
    assert "Final result:** Pending" in rehearsal_record
