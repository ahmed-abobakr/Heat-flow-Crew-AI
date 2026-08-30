"""Presentation-only HF-14 Construction Demo adapter over immutable results."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from src.domain.enums import DataFreshness
from src.services.construction_demo_service import (
    ConstructionDemoService,
    ConstructionWorkflowResult,
    ConstructionWorkflowState,
)
from src.services.decision_executor import AppliedConstructionDecision, DecisionExecutor

_UNAVAILABLE = "Unavailable"


@dataclass(slots=True)
class ConstructionDemoTabSession:
    state: ConstructionWorkflowState | None = None
    result: ConstructionWorkflowResult | None = None
    decision: AppliedConstructionDecision | None = None


@dataclass(frozen=True, slots=True)
class ConstructionDemoView:
    summary_markdown: str
    provenance_markdown: str
    decision_markdown: str
    high_risk_markdown: str
    kpi_rows: list[list[str]]
    schedule_rows: list[list[str]]
    timeline_markdown: str


class ConstructionDemoController:
    """Session adapter that delegates commands exclusively to HF-14 service."""

    def __init__(
        self,
        service: ConstructionDemoService,
        timezone: str,
        executor: DecisionExecutor | None = None,
    ) -> None:
        self._service = service
        self._timezone = timezone
        self._executor = executor

    def new_session(self) -> ConstructionDemoTabSession:
        result = self._service.run_initial()
        if self._executor is None or result.decision_context is None:
            return ConstructionDemoTabSession(result.state, result, None)
        decision = self._executor.decide_construction(result.state, result.decision_context)
        return ConstructionDemoTabSession(decision.state, result, decision)

    async def run_demo(
        self, session: ConstructionDemoTabSession | None = None
    ) -> ConstructionDemoTabSession:
        return self.new_session() if session is None or session.result is None else session

    def view(
        self,
        result: ConstructionWorkflowResult,
        decision: AppliedConstructionDecision | None = None,
    ) -> ConstructionDemoView:
        return construction_demo_view(result, self._timezone, decision)


def construction_demo_view(
    result: ConstructionWorkflowResult,
    timezone: str,
    decision: AppliedConstructionDecision | None = None,
) -> ConstructionDemoView:
    """Format supplied HF-14 data only; no schedule/metric calculation occurs here."""
    return ConstructionDemoView(
        summary_markdown=_summary(result),
        provenance_markdown=_provenance(result, timezone),
        decision_markdown=_decision(result, decision),
        high_risk_markdown=_high_risk(result),
        kpi_rows=_kpi_rows(result),
        schedule_rows=_schedule_rows(result),
        timeline_markdown=_timeline(result, decision, timezone),
    )


def _summary(result: ConstructionWorkflowResult) -> str:
    scheduling = result.schedule_result
    reason = (
        f" Reason(s): `{', '.join(code.value for code in scheduling.reason_codes)}`."
        if scheduling.reason_codes
        else ""
    )
    recommended = (
        scheduling.recommended_schedule_id
        if scheduling.material_improvement_met
        else scheduling.original_schedule_id
    )
    return (
        "### Schedule comparison\n"
        f"**Recommended:** `{recommended}` "
        f"(material improvement {'met' if scheduling.material_improvement_met else 'not met'})."
        + reason
        + _before_after(scheduling)
    )


def _before_after(scheduling) -> str:
    original = next(
        (c for c in scheduling.comparisons if c.schedule_id == scheduling.original_schedule_id),
        None,
    )
    alt = next(
        (c for c in scheduling.comparisons if c.schedule_id == scheduling.alternative_schedule_id),
        None,
    )
    if original is None or alt is None:
        return ""
    return (
        "  \n**Original:** "
        f"{original.raw_metrics.outdoor_high_heat_conflicts} high-risk conflict(s), "
        f"{_number(original.raw_metrics.exposure_risk_minutes, 'risk-min')} exposure."
        "  \n**Alternative:** "
        f"{alt.raw_metrics.outdoor_high_heat_conflicts} high-risk conflict(s), "
        f"{_number(alt.raw_metrics.exposure_risk_minutes, 'risk-min')} exposure."
    )


def _provenance(result: ConstructionWorkflowResult, timezone: str) -> str:
    scenario = result.scenario
    scheduling = result.schedule_result
    snapshot = result.thermal_snapshot
    if snapshot.freshness is DataFreshness.LIVE:
        label, freshness = "Live thermal data", DataFreshness.LIVE.value
    elif snapshot.freshness is DataFreshness.CACHED:
        label, freshness = "Cached thermal data", DataFreshness.CACHED.value
    else:
        label, freshness = (
            "Simulated thermal data used for this demo",
            DataFreshness.SIMULATED.value,
        )
    return (
        "### Data provenance\n"
        f"- **Scenario:** `{scenario.scenario_id}` — {len(scenario.tasks)} fixed task(s)."
        f"\n- **Original schedule:** `{scheduling.original_schedule_id}`."
        f"\n- **Alternative schedule:** `{scheduling.alternative_schedule_id}`."
        f"\n- **Thermal source:** **{label}** from `{snapshot.source}`."
        f"\n- **Observation/forecast time:** `{_timestamp(snapshot.observation_time, timezone)}`."
        f"\n- **Retrieved:** `{_timestamp(snapshot.retrieved_at, timezone)}`."
        f"\n- **Metric snapshot:** `{scheduling.input_snapshot_id or _UNAVAILABLE}`; "
        f"freshness: `{freshness}`."
        f"\n- **Configuration version:** `{scheduling.configuration_version}`."
    )


def _decision(
    result: ConstructionWorkflowResult, decision: AppliedConstructionDecision | None
) -> str:
    if decision is None:
        return "### Outcome\nPending validation — no schedule change applied."
    policy_result = decision.decision.policy_result
    source = decision.decision.source.value
    reason_codes = tuple(code.value for code in policy_result.reason_codes)
    if not policy_result.accepted:
        code_list = ", ".join(reason_codes) if reason_codes else "no reason code"
        return (
            "### Outcome\n"
            f"**Rejected by policy** (`{source}`): no schedule was changed."
            f"\nReason(s): `{code_list}`."
        )
    action = policy_result.decision.action.value
    if not decision.applied:
        return (
            "### Outcome\n"
            f"**Accepted `{action}`** but not applied: the decision context is no longer "
            f"current (`{source}`)."
        )
    selected = policy_result.decision.selected_option_id
    if action in {"RESCHEDULE_CONSTRUCTION_DEMO", "NO_ACTION"}:
        kept = (
            "original schedule was kept"
            if action == "NO_ACTION"
            else f"active schedule set to `{selected}`"
        )
        return f"### Outcome\n**Applied `{action}`** (`{source}`): {kept}."
    return (
        "### Outcome\n"
        f"**Applied `{action}`** (`{source}`): the current construction schedule was kept."
    )


def _high_risk(result: ConstructionWorkflowResult) -> str:
    intervals = result.schedule_result.high_risk_intervals
    if not intervals:
        return "### High-risk intervals\nNo sampled forecast intervals reached the risk threshold."
    lines = ["### High-risk intervals"]
    lines.extend(
        f"- `{timestamp(interval.condition_timestamp)}` — risk {interval.normalized_risk:.3f}"
        for interval in intervals
    )
    return "\n".join(lines)


def _kpi_rows(result: ConstructionWorkflowResult) -> list[list[str]]:
    scheduling = result.schedule_result
    by_id = {c.schedule_id: c for c in scheduling.comparisons}
    rows: list[list[str]] = []
    for role, schedule_id in (
        ("Original", scheduling.original_schedule_id),
        ("Alternative", scheduling.alternative_schedule_id),
        ("Recommendation (pending)", scheduling.recommended_schedule_id),
    ):
        item = by_id.get(schedule_id)
        if item is None:
            continue
        rows.append(
            [
                role,
                schedule_id,
                "Eligible" if item.eligible else "Not eligible",
                "; ".join(code.value for code in item.reason_codes) or "—",
                str(item.raw_metrics.outdoor_high_heat_conflicts),
                _number(item.raw_metrics.exposure_risk_minutes, "risk-min"),
                _number(item.raw_metrics.priority_penalty),
                str(item.raw_metrics.shifted_tasks),
                _number(item.raw_metrics.total_shift_minutes, "min"),
                _number(item.weighted_cost),
                str(item.rank) if item.rank is not None else _UNAVAILABLE,
                _number(item.deltas_to_original.get("exposure_risk_minutes"), "risk-min")
                if item.deltas_to_original
                else _UNAVAILABLE,
                _number(item.deltas_to_original.get("total_shift_minutes"), "min")
                if item.deltas_to_original
                else _UNAVAILABLE,
            ]
        )
    return rows


def _schedule_rows(result: ConstructionWorkflowResult) -> list[list[str]]:
    rows: list[list[str]] = []
    for item in result.schedule_result.comparisons:
        for score in item.task_scores:
            rows.append(
                [
                    item.schedule_id,
                    item.role,
                    score.task_id,
                    score.name,
                    score.task_type,
                    score.indoor_outdoor.value,
                    score.priority.value,
                    timestamp(score.planned_start),
                    str(score.duration_minutes),
                    _number(score.risk),
                    "Yes" if score.high_risk_conflict else "No",
                    _number(score.exposure_risk_minutes, "risk-min"),
                    str(score.shifted_minutes),
                ]
            )
    return rows


def _timeline(
    result: ConstructionWorkflowResult,
    decision: AppliedConstructionDecision | None,
    timezone: str,
) -> str:
    lines = ["### Activity timeline"]
    lines.extend(
        f"- {_timestamp(event.timestamp, timezone)} — **{event.stage} / {event.status}:** "
        f"{event.summary} (`{event.snapshot_id}`)"
        for event in result.events
    )
    if decision is not None:
        lines.extend(
            f"- — **{event.stage} / {event.status}:** {event.summary}"
            for event in decision.decision.events
        )
        lines.extend(
            f"- — **{event.stage} / {event.status}:** {event.summary}"
            for event in decision.events
        )
    return "\n".join(lines)


def _number(value: float | None, suffix: str = "") -> str:
    if value is None:
        return _UNAVAILABLE
    return f"{value:.2f}{f' {suffix}' if suffix else ''}"


def timestamp(value: datetime | None) -> str:
    """UTC `YYYY-MM-DDTHH:MM` string; no timezone conversion for raw table values."""
    if value is None:
        return _UNAVAILABLE
    return value.strftime("%Y-%m-%dT%H:%M")


def _timestamp(value: datetime | None, timezone: str) -> str:
    if value is None:
        return _UNAVAILABLE
    return value.astimezone(ZoneInfo(timezone)).strftime("%Y-%m-%d %H:%M %Z")
