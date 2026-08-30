"""HF-10 deterministic pedestrian workflow over validated fixtures and HF-05."""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from src.domain.enums import ActionType, JourneyPreference, RouteMode
from src.domain.models import PedestrianJourney, RoutePlan, ThermalSnapshot, TimeInterval
from src.domain.scenario_repository import ScenarioRepository
from src.engines.pedestrian_optimizer import (
    PedestrianOptimizationResult,
    PedestrianOptimizer,
    PedestrianRouteComparison,
)
from src.engines.route_exposure import RouteExposureEngine
from src.observability import log_audit_event
from src.providers.routing.base import RoutingProvider
from src.providers.status import ProviderOutcome, ProviderResource, ProviderResult, ProviderStatus
from src.providers.thermal.base import ThermalProvider


class PedestrianWorkflowSession:
    """Bounded, caller-owned cache with no cross-browser state sharing."""

    def __init__(self, max_entries: int = 32) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be positive")
        self._max_entries = max_entries
        self._values: OrderedDict[tuple[object, ...], object] = OrderedDict()

    def get(self, key: tuple[object, ...]) -> object | None:
        value = self._values.get(key)
        if value is not None:
            self._values.move_to_end(key)
        return value

    def put(self, key: tuple[object, ...], value: object) -> None:
        self._values[key] = value
        self._values.move_to_end(key)
        while len(self._values) > self._max_entries:
            self._values.popitem(last=False)


class PedestrianProviderStatus(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    resource: str
    outcome: str
    summary: str
    attempts: int = Field(ge=1)
    elapsed_ms: int = Field(ge=0)
    fallback_reason: str | None = None

    @classmethod
    def from_status(cls, status: ProviderStatus) -> PedestrianProviderStatus:
        return cls(
            provider=status.provider,
            resource=status.resource.value,
            outcome=status.outcome.value,
            summary=status.summary,
            attempts=status.attempts,
            elapsed_ms=status.elapsed_ms,
            fallback_reason=status.fallback_reason,
        )


class PedestrianOperationalEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    timestamp: datetime
    correlation_id: str
    scenario_id: str
    snapshot_id: str
    stage: str
    status: str
    summary: str


class PedestrianWorkflowState(BaseModel):
    """Caller-owned state; recommendation is deliberately not an applied route."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    scenario_id: str
    preference: JourneyPreference
    active_snapshot_id: str
    active_snapshot_retrieved_at: datetime | None = None
    reference_route_id: str | None = None
    candidate_context_id: str
    previous_snapshot_id: str | None = None
    active_comparisons: tuple[PedestrianRouteComparison, ...] = ()
    previous_comparisons: tuple[PedestrianRouteComparison, ...] = ()
    applied_decision_ids: tuple[str, ...] = ()


class AuthorizedRouteApplication(BaseModel):
    """Minimal HF-13 authorization handoff; policy owns how it is created."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    decision_id: str
    accepted: bool
    action: ActionType
    input_snapshot_id: str
    candidate_context_id: str
    selected_route_id: str | None = None


class RouteApplicationResult(BaseModel):
    """Result of applying a current, accepted policy decision to session state."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: PedestrianWorkflowState
    applied: bool
    events: tuple[PedestrianOperationalEvent, ...] = ()


class PedestrianWorkflowResult(BaseModel):
    """Immutable, unauthorised HF-10 handoff for HF-11/HF-12."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: PedestrianWorkflowState
    journey: PedestrianJourney
    optimization: PedestrianOptimizationResult
    provider_statuses: tuple[PedestrianProviderStatus, ...] = ()
    events: tuple[PedestrianOperationalEvent, ...] = ()


class PedestrianService:
    """Score all fixture routes against one snapshot before deterministic ranking."""

    def __init__(
        self,
        repository: ScenarioRepository,
        exposure_engine: RouteExposureEngine,
        optimizer: PedestrianOptimizer,
        thermal_provider: ThermalProvider | None = None,
        routing_provider: RoutingProvider | None = None,
        session_cache_size: int = 32,
    ) -> None:
        self._repository = repository
        self._exposure_engine = exposure_engine
        self._optimizer = optimizer
        self._thermal_provider = thermal_provider
        self._routing_provider = routing_provider
        self._session_cache_size = session_cache_size

    def new_session(self) -> PedestrianWorkflowSession:
        return PedestrianWorkflowSession(self._session_cache_size)

    def run_initial(
        self, preference: JourneyPreference, snapshot: ThermalSnapshot | None = None
    ) -> PedestrianWorkflowResult:
        journey = self._repository.load_pedestrian_journey(preference)
        current = snapshot or self._repository.load_thermal_snapshot("pedestrian_thermal_initial")
        return self._evaluate(journey, current)

    async def run_initial_from_providers(
        self,
        preference: JourneyPreference,
        session: PedestrianWorkflowSession | None = None,
        fallback_snapshot_id: str = "pedestrian_thermal_initial",
    ) -> PedestrianWorkflowResult:
        """Retrieve bounded route/snapshot inputs with safe fixture fallbacks."""
        if self._thermal_provider is None or self._routing_provider is None:
            raise ValueError("pedestrian_provider_orchestration_not_configured")
        workflow_session = session or self.new_session()
        fixture = self._repository.load_pedestrian_journey(preference)
        route_result = await self._routes_with_fallback(fixture, workflow_session)
        journey = fixture.model_copy(update={"candidate_routes": tuple(route_result.value)})
        thermal_result = await self._thermal_with_fallback(
            journey, fallback_snapshot_id, workflow_session
        )
        snapshot = thermal_result.value.model_copy(update={"scenario_id": journey.scenario_id})
        statuses = (
            PedestrianProviderStatus.from_status(route_result.status),
            PedestrianProviderStatus.from_status(thermal_result.status),
        )
        return self._evaluate(
            journey, snapshot, provider_statuses=statuses, session=workflow_session
        )

    def reevaluate(
        self, state: PedestrianWorkflowState, snapshot: ThermalSnapshot
    ) -> PedestrianWorkflowResult:
        journey = self._repository.load_pedestrian_journey(state.preference)
        if state.scenario_id != journey.scenario_id or snapshot.scenario_id != journey.scenario_id:
            raise ValueError("unknown_or_mismatched_pedestrian_scenario")
        return self._evaluate(journey, snapshot, state.reference_route_id, state)

    async def reevaluate_from_providers(
        self,
        state: PedestrianWorkflowState,
        session: PedestrianWorkflowSession,
        fallback_snapshot_id: str = "pedestrian_thermal_changed",
    ) -> PedestrianWorkflowResult:
        if self._thermal_provider is None or self._routing_provider is None:
            raise ValueError("pedestrian_provider_orchestration_not_configured")
        fixture = self._repository.load_pedestrian_journey(state.preference)
        route_result = await self._routes_with_fallback(fixture, session)
        journey = fixture.model_copy(update={"candidate_routes": tuple(route_result.value)})
        thermal_result = await self._thermal_with_fallback(journey, fallback_snapshot_id, session)
        snapshot = thermal_result.value.model_copy(update={"scenario_id": journey.scenario_id})
        if journey.scenario_id != state.scenario_id:
            raise ValueError("unknown_or_mismatched_pedestrian_scenario")
        return self._evaluate(
            journey,
            snapshot,
            state.reference_route_id,
            state,
            (
                PedestrianProviderStatus.from_status(route_result.status),
                PedestrianProviderStatus.from_status(thermal_result.status),
            ),
            session,
        )

    def apply_authorized_route(
        self,
        state: PedestrianWorkflowState,
        optimization: PedestrianOptimizationResult,
        authorization: AuthorizedRouteApplication,
    ) -> RouteApplicationResult:
        """Apply only a current accepted selection; duplicate decisions are no-ops."""
        if not authorization.accepted:
            raise ValueError("pedestrian_route_application_not_authorized")
        if (
            authorization.input_snapshot_id != state.active_snapshot_id
            or authorization.candidate_context_id != state.candidate_context_id
        ):
            raise ValueError("stale_pedestrian_decision_context")
        if authorization.decision_id in state.applied_decision_ids:
            return RouteApplicationResult(state=state, applied=False)
        if authorization.action not in {
            ActionType.REPLAN_PEDESTRIAN_ROUTE,
            ActionType.SELECT_ALTERNATIVE_ROUTE,
            ActionType.KEEP_CURRENT_PLAN,
            ActionType.NO_ACTION,
        }:
            raise ValueError("unsupported_pedestrian_application_action")
        eligible_ids = {item.route_id for item in optimization.comparisons if item.eligible}
        if authorization.action in {
            ActionType.REPLAN_PEDESTRIAN_ROUTE,
            ActionType.SELECT_ALTERNATIVE_ROUTE,
        }:
            if (
                authorization.selected_route_id is None
                or authorization.selected_route_id not in eligible_ids
            ):
                raise ValueError("unauthorized_or_ineligible_pedestrian_route")
        else:
            if authorization.selected_route_id not in {None, state.reference_route_id}:
                raise ValueError("pedestrian_no_action_must_keep_active_route")
        selected_route_id = authorization.selected_route_id or state.reference_route_id
        if selected_route_id is not None and selected_route_id not in eligible_ids:
            raise ValueError("active_pedestrian_route_is_not_eligible")
        applied_state = state.model_copy(
            update={
                "reference_route_id": selected_route_id,
                "applied_decision_ids": (*state.applied_decision_ids, authorization.decision_id),
            }
        )
        changed = authorization.action in {
            ActionType.REPLAN_PEDESTRIAN_ROUTE,
            ActionType.SELECT_ALTERNATIVE_ROUTE,
        }
        event_timestamp = state.active_snapshot_retrieved_at or next(
            (c.exposure_retrieved_at for c in optimization.comparisons if c.exposure_retrieved_at),
            None,
        )
        event = PedestrianOperationalEvent(
            timestamp=event_timestamp or datetime.now(),
            correlation_id=state.candidate_context_id,
            scenario_id=state.scenario_id,
            snapshot_id=state.active_snapshot_id,
            stage="route_application",
            status="applied" if changed else "no_action",
            summary=(
                f"Authorized pedestrian route applied: {selected_route_id}."
                if changed
                else "Authorized decision kept the current pedestrian route."
            ),
        )
        return RouteApplicationResult(state=applied_state, applied=True, events=(event,))

    def _evaluate(
        self,
        journey: PedestrianJourney,
        snapshot: ThermalSnapshot,
        reference_route_id: str | None = None,
        previous: PedestrianWorkflowState | None = None,
        provider_statuses: tuple[PedestrianProviderStatus, ...] = (),
        session: PedestrianWorkflowSession | None = None,
    ) -> PedestrianWorkflowResult:
        if snapshot.scenario_id != journey.scenario_id:
            raise ValueError("unknown_or_mismatched_pedestrian_scenario")
        exposures = {
            route.id: self._score(route, snapshot, session) for route in journey.candidate_routes
        }
        optimization = self._optimizer.optimize(journey, exposures, reference_route_id)
        context_id = (
            f"{journey.scenario_id}_{snapshot.id}_"
            f"{self._optimizer.configuration_version.replace('.', '_')}"
        )
        state = PedestrianWorkflowState(
            scenario_id=journey.scenario_id,
            preference=journey.preference,
            active_snapshot_id=snapshot.id,
            active_snapshot_retrieved_at=snapshot.retrieved_at,
            # A recommendation is a pending context, never an implicit route
            # application.  Only a later policy/application boundary may set a
            # different active reference for a subsequent re-evaluation.
            reference_route_id=reference_route_id,
            candidate_context_id=context_id,
            previous_snapshot_id=previous.active_snapshot_id if previous else None,
            active_comparisons=optimization.comparisons,
            previous_comparisons=previous.active_comparisons if previous else (),
            applied_decision_ids=previous.applied_decision_ids if previous else (),
        )
        events = (
            PedestrianOperationalEvent(
                timestamp=snapshot.retrieved_at,
                correlation_id=context_id,
                scenario_id=journey.scenario_id,
                snapshot_id=snapshot.id,
                stage="scenario",
                status="validated",
                summary="Pedestrian scenario and candidate routes validated.",
            ),
            *(
                PedestrianOperationalEvent(
                    timestamp=snapshot.retrieved_at,
                    correlation_id=context_id,
                    scenario_id=journey.scenario_id,
                    snapshot_id=snapshot.id,
                    stage="provider",
                    status=status.outcome,
                    summary=f"{status.resource}: {status.summary}",
                )
                for status in provider_statuses
            ),
            PedestrianOperationalEvent(
                timestamp=snapshot.retrieved_at,
                correlation_id=context_id,
                scenario_id=journey.scenario_id,
                snapshot_id=snapshot.id,
                stage="route_admission",
                status="completed",
                summary=f"{len(journey.candidate_routes)} pedestrian routes admitted.",
            ),
            PedestrianOperationalEvent(
                timestamp=snapshot.retrieved_at,
                correlation_id=context_id,
                scenario_id=journey.scenario_id,
                snapshot_id=snapshot.id,
                stage="scoring",
                status="completed",
                summary="Pedestrian routes scored against one thermal snapshot.",
            ),
            PedestrianOperationalEvent(
                timestamp=snapshot.retrieved_at,
                correlation_id=context_id,
                scenario_id=journey.scenario_id,
                snapshot_id=snapshot.id,
                stage="optimization",
                status="pending_recommendation",
                summary="Pedestrian preference comparison completed.",
            ),
        )
        if previous is not None:
            events += (
                PedestrianOperationalEvent(
                    timestamp=snapshot.retrieved_at,
                    correlation_id=context_id,
                    scenario_id=journey.scenario_id,
                    snapshot_id=snapshot.id,
                    stage="re_evaluation",
                    status="completed",
                    summary=f"Re-evaluated after snapshot `{previous.active_snapshot_id}`.",
                ),
            )
        for status in provider_statuses:
            log_audit_event(
                "provider_result",
                correlation_id=context_id,
                scenario_id=journey.scenario_id,
                snapshot_id=snapshot.id,
                resource=status.resource,
                outcome=status.outcome,
                attempts=status.attempts,
                elapsed_ms=status.elapsed_ms,
                fallback=status.fallback_reason is not None,
            )
        log_audit_event(
            "optimization",
            correlation_id=context_id,
            scenario_id=journey.scenario_id,
            snapshot_id=snapshot.id,
            configuration_version=optimization.configuration_version,
            candidate_count=len(optimization.comparisons),
            eligible_count=sum(item.eligible for item in optimization.comparisons),
        )
        return PedestrianWorkflowResult(
            state=state,
            journey=journey,
            optimization=optimization,
            provider_statuses=provider_statuses,
            events=events,
        )

    def _score(
        self,
        route: RoutePlan,
        snapshot: ThermalSnapshot,
        session: PedestrianWorkflowSession | None,
    ):
        key = (
            "exposure",
            route.id,
            tuple(
                (
                    segment.id,
                    segment.start.latitude,
                    segment.start.longitude,
                    segment.end.latitude,
                    segment.end.longitude,
                    segment.duration_minutes,
                )
                for segment in route.segments
            ),
            snapshot.id,
            self._optimizer.configuration_version,
        )
        cached = session.get(key) if session else None
        if cached is not None:
            return cached
        result = self._exposure_engine.score_route(route, snapshot)
        if session:
            session.put(key, result)
        return result

    async def _routes_with_fallback(
        self, fixture: PedestrianJourney, session: PedestrianWorkflowSession
    ) -> ProviderResult[list[RoutePlan]]:
        assert self._routing_provider is not None
        key = (
            "routes",
            self._provider_identity(self._routing_provider),
            fixture.scenario_id,
            fixture.origin.latitude,
            fixture.origin.longitude,
            fixture.destination.latitude,
            fixture.destination.longitude,
            RouteMode.PEDESTRIAN.value,
            3,
            self._optimizer.configuration_version,
        )
        cached = session.get(key)
        if isinstance(cached, ProviderResult):
            return self._cached(cached)
        try:
            result = await self._routing_provider.get_routes(
                fixture.origin, fixture.destination, RouteMode.PEDESTRIAN, 3
            )
            if (
                not isinstance(result, ProviderResult)
                or result.status.resource is not ProviderResource.ROUTING
            ):
                raise ValueError("routing_provider_returned_invalid_result")
            self._validate_routes(fixture, result.value)
        except Exception as exc:
            result = ProviderResult(
                list(fixture.candidate_routes), self._fallback(ProviderResource.ROUTING, exc)
            )
        session.put(key, result)
        return result

    async def _thermal_with_fallback(
        self,
        journey: PedestrianJourney,
        fallback_snapshot_id: str,
        session: PedestrianWorkflowSession,
    ) -> ProviderResult[ThermalSnapshot]:
        assert self._thermal_provider is not None
        interval = TimeInterval(
            start=min(
                segment.estimated_start
                for route in journey.candidate_routes
                for segment in route.segments
            ),
            end=max(
                segment.estimated_end
                for route in journey.candidate_routes
                for segment in route.segments
            ),
        )
        coordinates = [
            # Ask the provider for the same spatial samples HF-05 will use
            # when matching each segment's exposure.
            type(segment.start)(
                latitude=(segment.start.latitude + segment.end.latitude) / 2,
                longitude=(segment.start.longitude + segment.end.longitude) / 2,
            )
            for route in journey.candidate_routes
            for segment in route.segments
        ]
        key = (
            "thermal",
            self._provider_identity(self._thermal_provider),
            journey.scenario_id,
            tuple((item.latitude, item.longitude) for item in coordinates),
            interval.start.replace(minute=0, second=0, microsecond=0).isoformat(),
            interval.start.isoformat(),
            interval.end.isoformat(),
            fallback_snapshot_id,
            self._optimizer.configuration_version,
        )
        cached = session.get(key)
        if isinstance(cached, ProviderResult):
            return self._cached(cached)
        try:
            selector = getattr(self._thermal_provider, "get_snapshot", None)
            result = (
                await selector(fallback_snapshot_id)
                if callable(selector) and fallback_snapshot_id != "pedestrian_thermal_initial"
                else await self._thermal_provider.get_conditions(coordinates, interval)
            )
            if (
                not isinstance(result, ProviderResult)
                or not isinstance(result.value, ThermalSnapshot)
                or result.status.resource is not ProviderResource.THERMAL
            ):
                raise ValueError("thermal_provider_returned_invalid_snapshot")
        except Exception as exc:
            result = ProviderResult(
                self._repository.load_thermal_snapshot(fallback_snapshot_id),
                self._fallback(ProviderResource.THERMAL, exc),
            )
        session.put(key, result)
        return result

    @staticmethod
    def _validate_routes(fixture: PedestrianJourney, routes: list[RoutePlan]) -> None:
        if len(routes) < 3 or len(routes) > 3 or len({route.id for route in routes}) != len(routes):
            raise ValueError("pedestrian_provider_route_count_or_ids_invalid")
        if any(
            route.mode is not RouteMode.PEDESTRIAN
            or not PedestrianService._same_coordinate(route.segments[0].start, fixture.origin)
            or not PedestrianService._same_coordinate(route.segments[-1].end, fixture.destination)
            for route in routes
        ):
            raise ValueError("pedestrian_provider_route_geometry_invalid")

    @staticmethod
    def _same_coordinate(first, second) -> bool:
        """Compare geographic position, ignoring optional display metadata."""
        return first.latitude == second.latitude and first.longitude == second.longitude

    @staticmethod
    def _provider_identity(provider: object) -> str:
        return f"{type(provider).__module__}.{type(provider).__qualname__}:{id(provider):x}"

    @staticmethod
    def _cached(result: ProviderResult[object]) -> ProviderResult[object]:
        return ProviderResult(
            result.value,
            ProviderStatus(
                provider=result.status.provider,
                resource=result.status.resource,
                outcome=ProviderOutcome.CACHED,
                summary="Cached thermal data"
                if result.status.resource is ProviderResource.THERMAL
                else "Cached route geometry",
                attempts=result.status.attempts,
                elapsed_ms=result.status.elapsed_ms,
            ),
        )

    @staticmethod
    def _fallback(resource: ProviderResource, error: Exception) -> ProviderStatus:
        return ProviderStatus(
            provider="pedestrian_fixture_fallback",
            resource=resource,
            outcome=ProviderOutcome.FALLBACK_SIMULATED,
            summary="Simulated thermal data"
            if resource is ProviderResource.THERMAL
            else "Demo route geometry",
            attempts=1,
            elapsed_ms=0,
            fallback_reason=type(error).__name__,
        )
