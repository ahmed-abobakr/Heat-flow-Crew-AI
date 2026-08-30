"""Presentation-only Delivery Fleet tab built on immutable HF-08 results."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from src.domain.enums import DataFreshness
from src.domain.models import DeliveryScenario
from src.services.delivery_service import (
    ComparisonDataStatus,
    DeliveryService,
    DeliveryWorkflowResult,
    DeliveryWorkflowSession,
    DeliveryWorkflowState,
    ReplanStatus,
)

_UNAVAILABLE = "Unavailable"


@dataclass(slots=True)
class DeliveryTabSession:
    """Browser-owned UI state; the service instance remains application scoped."""

    workflow_session: DeliveryWorkflowSession
    state: DeliveryWorkflowState | None = None
    result: DeliveryWorkflowResult | None = None


@dataclass(frozen=True, slots=True)
class DeliveryFleetView:
    """Formatted values ready for Gradio; no delivery calculation occurs here."""

    summary_markdown: str
    provenance_markdown: str
    decision_markdown: str
    kpi_rows: list[list[str]]
    route_markdown: str
    timeline_markdown: str
    candidate_rows: list[list[str]]


class DeliveryFleetController:
    """Small UI adapter that delegates every workflow command to HF-08."""

    def __init__(self, service: DeliveryService, scenario: DeliveryScenario, timezone: str) -> None:
        self._service = service
        self._scenario = scenario
        self._timezone = timezone

    def new_session(self) -> DeliveryTabSession:
        return DeliveryTabSession(workflow_session=self._service.new_session())

    async def run_demo(self, session: DeliveryTabSession | None) -> DeliveryTabSession:
        current = session or self.new_session()
        result = await self._service.run_initial_from_providers(current.workflow_session)
        return DeliveryTabSession(current.workflow_session, result.state, result)

    async def simulate_thermal_change(self, session: DeliveryTabSession) -> DeliveryTabSession:
        if session.state is None:
            raise ValueError("Run the delivery demo before simulating a thermal change.")
        result = await self._service.evaluate_thermal_change_from_providers(
            session.state,
            fallback_snapshot_id="delivery_thermal_changed",
            session=session.workflow_session,
        )
        return DeliveryTabSession(session.workflow_session, result.state, result)

    def view(self, result: DeliveryWorkflowResult) -> DeliveryFleetView:
        return delivery_fleet_view(result, self._scenario, self._timezone)


def delivery_fleet_view(
    result: DeliveryWorkflowResult, scenario: DeliveryScenario, timezone: str
) -> DeliveryFleetView:
    """Map HF-08 output to display values without changing any business result."""
    state = result.state
    displayed_scenario = result.delivery_scenario or scenario
    plan_ids = {
        "Baseline": result.decision_context.baseline_plan_id
        if result.decision_context is not None
        else scenario.baseline_plan_id,
        "Active/reference": state.active_plan_id,
    }
    if result.decision_context is not None and result.decision_context.recommended_plan_id:
        plan_ids["Optimizer recommendation (pending validation)"] = (
            result.decision_context.recommended_plan_id
        )
    summary = "\n".join(
        (
            "### Delivery operation summary",
            f"**Scenario:** `{state.scenario_id}`  ",
            f"**Driver:** {scenario.driver.name}  ",
            f"**Depot:** {_coordinate(scenario.depot)}  ",
            f"**Active snapshot:** `{state.active_snapshot.id}`  ",
            "**Stops:** "
            + ", ".join(f"{stop.id} ({stop.priority.value})" for stop in scenario.stops),
            "  ",
            "  ".join(f"**{label}:** `{plan_id}`" for label, plan_id in plan_ids.items()),
        )
    )
    return DeliveryFleetView(
        summary_markdown=summary,
        provenance_markdown=_provenance(result, timezone),
        decision_markdown=_decision(result),
        kpi_rows=_kpi_rows(result, plan_ids),
        route_markdown=_route_sequence(displayed_scenario, state.active_plan_id),
        timeline_markdown=_timeline(result, timezone),
        candidate_rows=_candidate_rows(result),
    )


def _provenance(result: DeliveryWorkflowResult, timezone: str) -> str:
    snapshot = result.state.active_snapshot
    thermal_outcome = next(
        (status.outcome for status in result.provider_statuses if status.resource == "thermal"),
        None,
    )
    # The delivery outcome describes what was actually served to this request.
    # A cached response may preserve a live observation's source freshness, but
    # it must never be presented as a live fetch.
    if thermal_outcome in {"cached", "fallback_cached"}:
        label = "Cached thermal data"
        displayed_freshness = DataFreshness.CACHED.value
    elif thermal_outcome in {"fallback_simulated", "demo"}:
        label = "Simulated thermal data used for this demo"
        displayed_freshness = DataFreshness.SIMULATED.value
    elif snapshot.freshness is DataFreshness.LIVE:
        label = "Live thermal data"
        displayed_freshness = DataFreshness.LIVE.value
    elif snapshot.freshness is DataFreshness.CACHED:
        label = "Cached thermal data"
        displayed_freshness = DataFreshness.CACHED.value
    else:
        label = "Simulated thermal data used for this demo"
        displayed_freshness = DataFreshness.SIMULATED.value
    lines = [
        "### Thermal source and provider status",
        f"**{label}** from `{snapshot.source}`.  ",
        f"Observation time: {_timestamp(snapshot.observation_time, timezone)}.  ",
        f"Retrieved: {_timestamp(snapshot.retrieved_at, timezone)}.  ",
        f"Snapshot: `{snapshot.id}`; delivery freshness: `{displayed_freshness}`.",
    ]
    for status in result.provider_statuses:
        fallback = f" Fallback: `{status.fallback_reason}`." if status.fallback_reason else ""
        lines.append(
            f"- `{status.resource}` / `{status.outcome}` — {status.summary}.{fallback}"
        )
    return "\n".join(lines)


def _decision(result: DeliveryWorkflowResult) -> str:
    if result.replan_status is ReplanStatus.NO_REPLAN_REQUIRED:
        carried = (
            " Candidate comparison metrics are carried forward from their last-scored snapshot."
            if result.state.comparison_data_status is ComparisonDataStatus.CARRIED_FORWARD
            else ""
        )
        return "### Outcome\nNo action: no material thermal change requires re-planning." + carried
    if result.replan_status is ReplanStatus.INSUFFICIENT_THERMAL_DATA:
        return (
            "### Outcome\n"
            "Insufficient thermal data to calculate modeled exposure for this route."
        )
    if result.decision_context is None:
        return "### Outcome\nNo delivery decision context is available."
    recommendation = result.decision_context.recommended_plan_id
    if recommendation is None:
        return (
            "### Outcome\nNo valid alternative provided material improvement under the "
            "configured operational constraints."
        )
    heading = (
        "Material thermal change detected; alternatives were re-evaluated."
        if result.replan_status is ReplanStatus.PENDING_REPLAN_DECISION
        else "Initial delivery alternatives evaluated."
    )
    return (
        f"### Outcome\n{heading} Optimizer recommendation: `{recommendation}` "
        "(pending validation; not selected or applied)."
    )


def _route_sequence(scenario: DeliveryScenario, active_plan_id: str) -> str:
    plan = next((item for item in scenario.candidate_plans if item.id == active_plan_id), None)
    if plan is None:
        return "### Route view\nMap unavailable; metrics remain available."
    sequence = " → ".join(("depot", *plan.ordered_stop_ids))
    lines = [
        "### Route view",
        f"**Stop sequence:** `{sequence}`",
        "**Validated route geometry:**",
    ]
    lines.extend(
        f"- `{segment.id}`: {_coordinate(segment.start)} → {_coordinate(segment.end)} "
        f"({segment.distance_km:.2f} km, {segment.duration_minutes:.0f} min)"
        for segment in plan.route.segments
    )
    return "\n".join(lines)


def _timeline(result: DeliveryWorkflowResult, timezone: str) -> str:
    lines = ["### Activity timeline"]
    lines.extend(
        f"- {_timestamp(event.timestamp, timezone)} — **{event.stage} / {event.status}:** "
        f"{event.summary} (`{event.snapshot_id}`)"
        for event in result.events
    )
    return "\n".join(lines)


def _candidate_rows(result: DeliveryWorkflowResult) -> list[list[str]]:
    state = result.state
    rows: list[list[str]] = []
    for item in state.active_comparisons:
        reasons = tuple(
            f"{reason.code.value}: {reason.detail}" for reason in item.constraint_reasons
        ) + tuple(
            f"{reason.source.value}/{reason.code.value}: {reason.detail}"
            for reason in item.exclusion_reasons
        ) + tuple(reason.code.value for reason in item.optimizer_reason_codes)
        rows.append(
            [
                item.plan_id,
                "Eligible" if item.eligible else "Not eligible",
                "; ".join(reasons) or "—",
                _number(item.raw_metrics.distance, "km"),
                _number(item.raw_metrics.travel_time, "min"),
                _number(item.raw_metrics.thermal_exposure, "risk-min"),
                _number(item.raw_metrics.high_heat_minutes, "min"),
                _number(item.raw_metrics.delivery_delay, "min"),
                _number(item.weighted_cost),
                str(item.rank) if item.rank is not None else _UNAVAILABLE,
                _number(item.baseline_deltas.get("thermal_exposure"), "risk-min"),
                _number(item.reference_deltas.get("thermal_exposure"), "risk-min"),
                item.input_snapshot_id or _UNAVAILABLE,
            ]
        )
    return rows


def _kpi_rows(
    result: DeliveryWorkflowResult, plan_ids: dict[str, str]
) -> list[list[str]]:
    """Present already-computed baseline/reference/recommendation KPIs side by side."""
    comparisons = {item.plan_id: item for item in result.state.active_comparisons}
    rows: list[list[str]] = []
    for role, plan_id in plan_ids.items():
        item = comparisons.get(plan_id)
        if item is None:
            rows.append([role, plan_id, _UNAVAILABLE] + [_UNAVAILABLE] * 7)
            continue
        rows.append(
            [
                role,
                plan_id,
                "Eligible" if item.eligible else "Not eligible",
                _number(item.raw_metrics.distance, "km"),
                _number(item.raw_metrics.travel_time, "min"),
                _number(item.raw_metrics.thermal_exposure, "risk-min"),
                _number(item.raw_metrics.high_heat_minutes, "min"),
                _number(item.raw_metrics.delivery_delay, "min"),
                _number(item.baseline_deltas.get("thermal_exposure"), "risk-min"),
                _number(item.reference_deltas.get("thermal_exposure"), "risk-min"),
            ]
        )
    return rows


def _number(value: float | None, suffix: str = "") -> str:
    if value is None:
        return _UNAVAILABLE
    return f"{value:.2f}{f' {suffix}' if suffix else ''}"


def _timestamp(value: datetime, timezone: str) -> str:
    return value.astimezone(ZoneInfo(timezone)).strftime("%Y-%m-%d %H:%M %Z")


def _coordinate(value) -> str:
    return f"{value.latitude:.5f}, {value.longitude:.5f}"
