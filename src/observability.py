"""Safe, structured workflow audit logging for the offline MVP.

This module deliberately accepts only bounded operational facts. It must never
be used to log provider payloads, exception messages, settings, prompts, or
other untrusted/free-form content.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

_LOGGER = logging.getLogger("heatflow.audit")
_SAFE_TEXT = re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")
_ALLOWED_FACTS = frozenset(
    {
        "accepted",
        "action",
        "applied",
        "attempts",
        "candidate_count",
        "configuration_version",
        "correlation_id",
        "decision_id",
        "elapsed_ms",
        "eligible_count",
        "error_category",
        "fallback",
        "mode",
        "outcome",
        "resource",
        "scenario_id",
        "selected_option_id",
        "snapshot_id",
        "source",
        "policy_reason_codes",
    }
)


def log_audit_event(event_type: str, **facts: Any) -> None:
    """Emit one redacted JSON log record containing allow-listed workflow facts."""
    event = {"event_type": _safe_text(event_type)}
    event.update({key: _safe_value(value) for key, value in facts.items() if key in _ALLOWED_FACTS})
    _LOGGER.info("heatflow_audit %s", json.dumps(event, sort_keys=True, separators=(",", ":")))


def _safe_value(value: Any) -> bool | int | float | str:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return value
    if isinstance(value, str):
        return _safe_text(value)
    return "[REDACTED]"


def _safe_text(value: str) -> str:
    return value if _SAFE_TEXT.fullmatch(value) else "[REDACTED]"
