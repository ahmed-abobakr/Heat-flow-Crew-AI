"""Presentation-only HF-11 CoolRoute adapter over immutable HF-10 results."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from src.domain.enums import DataFreshness, JourneyPreference
from src.domain.models import Coordinate, PedestrianJourney
from src.services.decision_executor import AppliedPedestrianDecision, DecisionExecutor
from src.services.pedestrian_service import (
    PedestrianProviderStatus,
    PedestrianService,
    PedestrianWorkflowResult,
    PedestrianWorkflowSession,
    PedestrianWorkflowState,
)

_UNAVAILABLE = "Unavailable"
_SIMULATED = "Simulated thermal data used for this demo"


@dataclass(slots=True)
class CoolRouteTabSession:
    workflow_session: PedestrianWorkflowSession
    state: PedestrianWorkflowState | None = None
    result: PedestrianWorkflowResult | None = None
    decision: AppliedPedestrianDecision | None = None


@dataclass(frozen=True, slots=True)
class CoolRouteView:
    summary_markdown: str
    provenance_markdown: str
    decision_markdown: str
    kpi_rows: list[list[str]]
    route_markdown: str
    timeline_markdown: str
    candidate_rows: list[list[str]]


class CoolRouteController:
    """Session adapter that delegates commands exclusively to HF-10."""

    def __init__(
        self,
        service: PedestrianService,
        journey: PedestrianJourney,
        timezone: str,
        executor: DecisionExecutor | None = None,
    ) -> None:
        self._service = service
        self._journey = journey
        self._timezone = timezone
        self._executor = executor

    @property
    def journey(self) -> PedestrianJourney:
        return self._journey

    def new_session(self) -> CoolRouteTabSession:
        return CoolRouteTabSession(self._service.new_session())

    async def run_demo(
        self, preference: JourneyPreference, session: CoolRouteTabSession | None
    ) -> CoolRouteTabSession:
        current = session or self.new_session()
        result = await self._service.run_initial_from_providers(
            preference, current.workflow_session
        )
        return self._after_workflow(current, result)

    async def simulate_hotspot_change(self, session: CoolRouteTabSession) -> CoolRouteTabSession:
        if session.state is None:
            raise ValueError("Run the CoolRoute demo before simulating a hotspot change.")
        result = await self._service.reevaluate_from_providers(
            session.state,
            session.workflow_session,
            fallback_snapshot_id="pedestrian_thermal_changed",
        )
        return self._after_workflow(session, result)

    def _after_workflow(
        self, current: CoolRouteTabSession, result: PedestrianWorkflowResult
    ) -> CoolRouteTabSession:
        if self._executor is None:
            return CoolRouteTabSession(
                current.workflow_session, result.state, result, current.decision
            )
        decision = self._executor.decide_pedestrian(result.state, result.optimization)
        return CoolRouteTabSession(
            current.workflow_session, decision.state, result, decision
        )

    def view(
        self, result: PedestrianWorkflowResult, decision: AppliedPedestrianDecision | None = None
    ) -> CoolRouteView:
        return cool_route_view(result, self._timezone, decision)


def cool_route_view(
    result: PedestrianWorkflowResult,
    timezone: str,
    decision: AppliedPedestrianDecision | None = None,
) -> CoolRouteView:
    """Format supplied HF-10 data only; no route/metric calculation occurs here."""
    return CoolRouteView(
        summary_markdown=_summary(result),
        provenance_markdown=_provenance(result, timezone),
        decision_markdown=_decision(result, decision),
        kpi_rows=_kpi_rows(result),
        route_markdown=_route_view(result, decision),
        timeline_markdown=_timeline(result, decision, timezone),
        candidate_rows=_candidate_rows(result),
    )


def _summary(result: PedestrianWorkflowResult) -> str:
    journey = result.journey
    optimization = result.optimization
    state = result.state
    return "\n".join(
        (
            "### CoolRoute summary",
            f"**Scenario:** `{journey.scenario_id}`  ",
            f"**Origin:** {_coordinate(journey.origin)}  ",
            f"**Destination:** {_coordinate(journey.destination)}  ",
            f"**Preference:** `{journey.preference.value}`  ",
            f"**Active snapshot:** `{state.active_snapshot_id}`  ",
            f"**Fastest:** `{optimization.fastest_route_id or _UNAVAILABLE}`  ",
            f"**Coolest eligible:** `{optimization.coolest_route_id or _UNAVAILABLE}`  ",
            f"**Reference:** `{optimization.reference_route_id or _UNAVAILABLE}`  ",
            f"**Optimizer recommendation:** `{optimization.recommended_route_id or _UNAVAILABLE}`",
        )
    )


def _provenance(result: PedestrianWorkflowResult, timezone: str) -> str:
    comparison = next(iter(result.optimization.comparisons), None)
    outcome = next(
        (status.outcome for status in result.provider_statuses if status.resource == "thermal"),
        None,
    )
    freshness = comparison.exposure_freshness if comparison else None
    if outcome in {"cached", "fallback_cached"}:
        label, displayed = "Cached thermal data", DataFreshness.CACHED.value
    elif outcome in {"fallback_simulated", "demo"}:
        label, displayed = _SIMULATED, DataFreshness.SIMULATED.value
    elif freshness is DataFreshness.LIVE:
        label, displayed = "Live thermal data", DataFreshness.LIVE.value
    elif freshness is DataFreshness.CACHED:
        label, displayed = "Cached thermal data", DataFreshness.CACHED.value
    else:
        label, displayed = _SIMULATED, DataFreshness.SIMULATED.value
    lines = [
        "### Thermal source and provider status",
        f"**{label}** from `{comparison.exposure_source if comparison else _UNAVAILABLE}`.  ",
        f"Observation time: {_timestamp(comparison.exposure_observation_time, timezone)}.  ",
        f"Retrieved: {_timestamp(comparison.exposure_retrieved_at, timezone)}.  ",
        f"Snapshot: `{result.state.active_snapshot_id}`; display freshness: `{displayed}`.",
    ]
    lines.extend(_provider_line(status) for status in result.provider_statuses)
    return "\n".join(lines)


def _decision(
    result: PedestrianWorkflowResult, decision: AppliedPedestrianDecision | None = None
) -> str:
    if decision is not None:
        return _decision_outcome(decision)
    recommendation = result.optimization.recommended_route_id
    if recommendation is None:
        return "### Outcome\nNo eligible route recommendation is available."
    before_after = ""
    if result.state.previous_snapshot_id:
        before_after = (
            f" Previous snapshot: `{result.state.previous_snapshot_id}`; "
            "prior comparisons remain display-only."
        )
    return (
        "### Outcome\n"
        "Optimizer recommendation: "
        f"`{recommendation}` (pending validation — not selected or applied)."
        + before_after
    )


def _decision_outcome(decision: AppliedPedestrianDecision) -> str:
    policy_result = decision.decision.policy_result
    source = decision.decision.source.value
    reason_codes = tuple(code.value for code in policy_result.reason_codes)
    if not policy_result.accepted:
        code_list = ", ".join(reason_codes) if reason_codes else "no reason code"
        return (
            "### Outcome\n"
            f"**Rejected by policy** (`{source}`): no route was changed."
            f"\nReason(s): `{code_list}`."
        )
    action = policy_result.decision.action.value
    if not decision.applied:
        return (
            "### Outcome\n"
            f"**Accepted `{action}`** but not applied: the decision context is no longer current "
            f"(`{source}`)."
        )
    selected = policy_result.decision.selected_option_id
    if action in {"REPLAN_PEDESTRIAN_ROUTE", "SELECT_ALTERNATIVE_ROUTE"} and selected:
        return (
            "### Outcome\n"
            f"**Applied `{action}`** (`{source}`): active pedestrian route set to "
            f"`{selected}`."
        )
    return (
        "### Outcome\n"
        f"**Applied `{action}`** (`{source}`): the current pedestrian route was kept "
        "(no material improvement)."
    )


def _kpi_rows(result: PedestrianWorkflowResult) -> list[list[str]]:
    comparisons = {item.route_id: item for item in result.optimization.comparisons}
    roles = (
        ("Fastest", result.optimization.fastest_route_id),
        ("Coolest eligible", result.optimization.coolest_route_id),
        ("Reference", result.optimization.reference_route_id),
        ("Optimizer recommendation (pending validation)", result.optimization.recommended_route_id),
    )
    rows: list[list[str]] = []
    for role, route_id in roles:
        if route_id is None or (comparison := comparisons.get(route_id)) is None:
            continue
        rows.append(
            [
                role,
                route_id,
                "Eligible" if comparison.eligible else "Not eligible",
                _number(comparison.raw_metrics.walking_time, "min"),
                _number(comparison.raw_metrics.distance, "km"),
                _number(comparison.raw_metrics.thermal_exposure, "risk-min"),
                _number(comparison.raw_metrics.high_heat_minutes, "min"),
                _number(comparison.fastest_deltas.get("walking_time"), "min"),
                _number(comparison.fastest_deltas.get("distance"), "km"),
                _number(comparison.fastest_deltas.get("thermal_exposure"), "risk-min"),
                _number(comparison.fastest_deltas.get("high_heat_minutes"), "min"),
                _number(comparison.reference_deltas.get("walking_time"), "min"),
                _number(comparison.reference_deltas.get("distance"), "km"),
                _number(comparison.reference_deltas.get("thermal_exposure"), "risk-min"),
                _number(comparison.reference_deltas.get("high_heat_minutes"), "min"),
            ]
        )
    return rows


def _candidate_rows(result: PedestrianWorkflowResult) -> list[list[str]]:
    optimization = result.optimization
    route_labels = {route.id: route.label or route.id for route in result.journey.candidate_routes}
    rows: list[list[str]] = []
    for item in optimization.comparisons:
        roles = [
            label
            for label, route_id in (
                ("Fastest", optimization.fastest_route_id),
                ("Coolest", optimization.coolest_route_id),
                ("Reference", optimization.reference_route_id),
                ("Recommended (pending)", optimization.recommended_route_id),
            )
            if route_id == item.route_id
        ]
        rows.append(
            [
                item.route_id,
                route_labels.get(item.route_id, item.route_id),
                ", ".join(roles) or "Alternative",
                "Eligible" if item.eligible else "Not eligible",
                "; ".join(code.value for code in item.reason_codes) or "—",
                _number(item.raw_metrics.walking_time, "min"),
                _number(item.raw_metrics.distance, "km"),
                _number(item.raw_metrics.thermal_exposure, "risk-min"),
                _number(item.raw_metrics.high_heat_minutes, "min"),
                _normalized_terms(item.normalized_terms),
                _number(item.weighted_cost),
                str(item.rank) if item.rank is not None else _UNAVAILABLE,
                _number(item.fastest_deltas.get("thermal_exposure"), "risk-min"),
                _number(item.coolest_deltas.get("thermal_exposure"), "risk-min"),
                _number(item.reference_deltas.get("thermal_exposure"), "risk-min"),
                item.input_snapshot_id or _UNAVAILABLE,
            ]
        )
    return rows


def _route_view(
    result: PedestrianWorkflowResult, decision: AppliedPedestrianDecision | None = None
) -> str:
    applied_id = None
    if decision is not None and decision.applied:
        applied_id = decision.decision.policy_result.decision.selected_option_id
    preferred_id = (
        applied_id
        or result.optimization.recommended_route_id
        or result.optimization.fastest_route_id
    )
    route = next(
        (route for route in result.journey.candidate_routes if route.id == preferred_id),
        None,
    )
    if route is None:
        return "### Route view\nMap unavailable; metrics remain available."
    lines = [
        "### Route view",
        f"**Displayed route:** `{route.id}`"
        + (" (applied)" if applied_id == route.id else " (recommended/pending)"),
        "**Route-segment fallback:**",
    ]
    lines.extend(
        f"- `{segment.id}`: {_coordinate(segment.start)} → {_coordinate(segment.end)} "
        f"({segment.distance_km:.2f} km, {segment.duration_minutes:.0f} min)"
        for segment in route.segments
    )
    return "\n".join(lines)


def _timeline(
    result: PedestrianWorkflowResult,
    decision: AppliedPedestrianDecision | None,
    timezone: str,
) -> str:
    events = result.events
    lines = ["### Activity timeline"]
    lines.extend(
        f"- {_timestamp(event.timestamp, timezone)} — **{event.stage} / {event.status}:** "
        f"{event.summary} (`{event.snapshot_id}`)"
        for event in events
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


def _provider_line(status: PedestrianProviderStatus) -> str:
    fallback = f" Fallback: `{status.fallback_reason}`." if status.fallback_reason else ""
    return f"- `{status.resource}` / `{status.outcome}` — {status.summary}.{fallback}"


def _number(value: float | None, suffix: str = "") -> str:
    if value is None:
        return _UNAVAILABLE
    return f"{value:.2f}{f' {suffix}' if suffix else ''}"


def _normalized_terms(terms: dict[str, float] | None) -> str:
    if not terms:
        return _UNAVAILABLE
    return " | ".join(f"{term}:{value:.2f}" for term, value in terms.items())


def _timestamp(value: datetime | None, timezone: str) -> str:
    if value is None:
        return _UNAVAILABLE
    return value.astimezone(ZoneInfo(timezone)).strftime("%Y-%m-%d %H:%M %Z")


def _coordinate(value: Coordinate) -> str:
    return f"{value.name or 'Coordinate'} ({value.latitude:.5f}, {value.longitude:.5f})"
