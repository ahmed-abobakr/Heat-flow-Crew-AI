"""Deterministic HF-10 pedestrian route comparison and preference ranking."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from src.config import PedestrianPolicySettings
from src.domain.enums import DataFreshness, JourneyPreference, RouteMode
from src.domain.models import PedestrianJourney
from src.engines.models import RouteExposureResult, ScoreStatus

_COST_TERMS = ("walking_time", "thermal_exposure", "distance")


class PedestrianReasonCode(StrEnum):
    INCOMPLETE_EXPOSURE = "incomplete_exposure"
    CONTEXT_MISMATCH = "context_mismatch"
    DETOUR_LIMIT_EXCEEDED = "detour_limit_exceeded"
    UNKNOWN_REFERENCE = "unknown_reference"
    REFERENCE_NOT_ELIGIBLE = "reference_not_eligible"
    NO_ELIGIBLE_ROUTE = "no_eligible_route"
    BELOW_MATERIAL_IMPROVEMENT = "below_material_improvement"


class PedestrianModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PedestrianRawMetrics(PedestrianModel):
    walking_time: float = Field(ge=0)
    thermal_exposure: float | None = Field(default=None, ge=0)
    distance: float = Field(ge=0)
    high_heat_minutes: float | None = Field(default=None, ge=0)
    unscored_segment_ids: tuple[str, ...] = ()


class PedestrianRouteComparison(PedestrianModel):
    route_id: str
    eligible: bool
    reason_codes: tuple[PedestrianReasonCode, ...] = ()
    raw_metrics: PedestrianRawMetrics
    normalized_terms: dict[str, float] | None = None
    weighted_cost: float | None = Field(default=None, ge=0)
    rank: int | None = Field(default=None, ge=1)
    fastest_deltas: dict[str, float | None]
    coolest_deltas: dict[str, float | None]
    reference_deltas: dict[str, float | None]
    input_snapshot_id: str | None = None
    configuration_version: str | None = None
    exposure_source: str | None = None
    exposure_freshness: DataFreshness | None = None
    exposure_observation_time: datetime | None = None
    exposure_retrieved_at: datetime | None = None


class PedestrianOptimizationResult(PedestrianModel):
    scenario_id: str
    preference: JourneyPreference
    input_snapshot_id: str | None
    configuration_version: str
    fastest_route_id: str | None = None
    coolest_route_id: str | None = None
    reference_route_id: str | None = None
    recommended_route_id: str | None = None
    material_improvement_met: bool = False
    comparisons: tuple[PedestrianRouteComparison, ...]
    reason_codes: tuple[PedestrianReasonCode, ...] = ()


class PedestrianOptimizer:
    """Rank complete walking routes using only the approved named profiles."""

    def __init__(self, settings: PedestrianPolicySettings, configuration_version: str) -> None:
        self._settings = settings
        self._configuration_version = configuration_version

    @property
    def configuration_version(self) -> str:
        return self._configuration_version

    def optimize(
        self,
        journey: PedestrianJourney,
        exposures_by_route_id: dict[str, RouteExposureResult],
        active_route_id: str | None = None,
    ) -> PedestrianOptimizationResult:
        self._validate_journey(journey)
        weights = self._weights(journey.preference)
        routes = {route.id: route for route in journey.candidate_routes}
        if active_route_id is not None and active_route_id not in routes:
            raise ValueError("active_route_id must refer to a pedestrian candidate route")

        raw = {
            route.id: self._raw_metrics(route, exposures_by_route_id.get(route.id))
            for route in routes.values()
        }
        snapshot_ids = {
            exposure.snapshot_id
            for exposure in exposures_by_route_id.values()
            if exposure is not None
        }
        coherent_snapshot = len(snapshot_ids) == 1
        reasons = {
            route_id: self._reasons(
                route_id,
                routes[route_id].mode,
                exposures_by_route_id.get(route_id),
                raw[route_id],
                coherent_snapshot,
            )
            for route_id in routes
        }
        complete_ids = tuple(route_id for route_id in routes if not reasons[route_id])
        fastest_id = min(
            complete_ids,
            key=lambda route_id: (raw[route_id].walking_time, route_id),
            default=None,
        )
        if fastest_id is not None:
            reasons = {
                route_id: (*codes, *self._detour_reasons(raw[route_id], raw[fastest_id]))
                for route_id, codes in reasons.items()
            }
        eligible_ids = tuple(route_id for route_id in routes if not reasons[route_id])
        coolest_id = min(
            eligible_ids,
            key=lambda route_id: (self._metric(raw[route_id], "thermal_exposure"), route_id),
            default=None,
        )
        normalized = self._normalized(eligible_ids, raw)
        costs = {
            route_id: sum(weights[term] * normalized[route_id][term] for term in _COST_TERMS)
            for route_id in eligible_ids
        }
        ranked = sorted(eligible_ids, key=lambda route_id: (costs[route_id], route_id))
        ranks = {route_id: index for index, route_id in enumerate(ranked, start=1)}
        reference_id = active_route_id or fastest_id
        result_reasons: tuple[PedestrianReasonCode, ...] = ()
        recommendation: str | None = None
        material = False
        if not eligible_ids:
            result_reasons = (PedestrianReasonCode.NO_ELIGIBLE_ROUTE,)
        elif active_route_id is None:
            recommendation = ranked[0]
            material = True
        elif active_route_id not in costs:
            result_reasons = (PedestrianReasonCode.REFERENCE_NOT_ELIGIBLE,)
        else:
            best = ranked[0]
            if best == active_route_id:
                recommendation = active_route_id
                result_reasons = (PedestrianReasonCode.BELOW_MATERIAL_IMPROVEMENT,)
            else:
                improvement = self._improvement(costs[active_route_id], costs[best])
                if (
                    improvement is not None
                    and improvement >= self._settings.material_improvement_percent
                ):
                    recommendation, material = best, True
                else:
                    recommendation = active_route_id
                    result_reasons = (PedestrianReasonCode.BELOW_MATERIAL_IMPROVEMENT,)

        comparisons = tuple(
            self._comparison(
                route_id,
                raw[route_id],
                reasons[route_id],
                normalized.get(route_id),
                costs.get(route_id),
                ranks.get(route_id),
                raw.get(fastest_id) if fastest_id else None,
                raw.get(coolest_id) if coolest_id else None,
                raw.get(reference_id) if reference_id else None,
                exposures_by_route_id.get(route_id),
            )
            for route_id in routes
        )
        return PedestrianOptimizationResult(
            scenario_id=journey.scenario_id,
            preference=journey.preference,
            input_snapshot_id=next(iter(snapshot_ids)) if coherent_snapshot else None,
            configuration_version=self._configuration_version,
            fastest_route_id=fastest_id,
            coolest_route_id=coolest_id,
            reference_route_id=reference_id,
            recommended_route_id=recommendation,
            material_improvement_met=material,
            comparisons=comparisons,
            reason_codes=result_reasons,
        )

    def _weights(self, preference: JourneyPreference) -> dict[str, float]:
        try:
            weights = self._settings.profiles[preference.value]
        except KeyError as exc:
            raise ValueError(f"missing pedestrian preference profile: {preference.value}") from exc
        if set(weights) != set(_COST_TERMS) or sum(weights.values()) <= 0:
            raise ValueError("pedestrian profile must contain the supported positive weight terms")
        return weights

    @staticmethod
    def _validate_journey(journey: PedestrianJourney) -> None:
        if len(journey.candidate_routes) < 3:
            raise ValueError("pedestrian MVP requires at least three candidate routes")
        if any(route.mode is not RouteMode.PEDESTRIAN for route in journey.candidate_routes):
            raise ValueError("pedestrian candidates must use pedestrian route mode")

    def _reasons(
        self,
        route_id: str,
        mode: RouteMode,
        exposure: RouteExposureResult | None,
        raw: PedestrianRawMetrics,
        coherent_snapshot: bool,
    ) -> tuple[PedestrianReasonCode, ...]:
        if mode is not RouteMode.PEDESTRIAN or exposure is None:
            return (PedestrianReasonCode.CONTEXT_MISMATCH,)
        reasons: list[PedestrianReasonCode] = []
        if (
            exposure.route_id != route_id
            or exposure.mode is not RouteMode.PEDESTRIAN
            or exposure.configuration_version != self._configuration_version
            or not coherent_snapshot
        ):
            reasons.append(PedestrianReasonCode.CONTEXT_MISMATCH)
        if (
            exposure.status is not ScoreStatus.SCORED
            or raw.thermal_exposure is None
            or raw.high_heat_minutes is None
        ):
            reasons.append(PedestrianReasonCode.INCOMPLETE_EXPOSURE)
        return tuple(reasons)

    def _detour_reasons(
        self, candidate: PedestrianRawMetrics, fastest: PedestrianRawMetrics
    ) -> tuple[PedestrianReasonCode, ...]:
        factor = 1 + self._settings.max_detour_percent / 100
        if candidate.distance > fastest.distance * factor:
            return (PedestrianReasonCode.DETOUR_LIMIT_EXCEEDED,)
        return ()

    @staticmethod
    def _raw_metrics(route, exposure: RouteExposureResult | None) -> PedestrianRawMetrics:
        return PedestrianRawMetrics(
            walking_time=route.total_duration_minutes,
            distance=route.total_distance_km,
            thermal_exposure=exposure.total_exposure_risk_minutes if exposure else None,
            high_heat_minutes=exposure.high_heat_minutes if exposure else None,
            unscored_segment_ids=exposure.unscored_segment_ids if exposure else (),
        )

    @staticmethod
    def _metric(raw: PedestrianRawMetrics, term: str) -> float:
        value = getattr(raw, term)
        if value is None:
            raise ValueError(f"eligible pedestrian route is missing {term}")
        return value

    def _normalized(
        self, route_ids: tuple[str, ...], raw: dict[str, PedestrianRawMetrics]
    ) -> dict[str, dict[str, float]]:
        return {
            route_id: {
                term: self._normalize(
                    self._metric(raw[route_id], term),
                    [self._metric(raw[item], term) for item in route_ids],
                )
                for term in _COST_TERMS
            }
            for route_id in route_ids
        }

    @staticmethod
    def _normalize(value: float, values: list[float]) -> float:
        low, high = min(values), max(values)
        return 0.0 if low == high else (value - low) / (high - low)

    def _comparison(
        self,
        route_id: str,
        raw: PedestrianRawMetrics,
        reasons: tuple[PedestrianReasonCode, ...],
        normalized: dict[str, float] | None,
        cost: float | None,
        rank: int | None,
        fastest: PedestrianRawMetrics | None,
        coolest: PedestrianRawMetrics | None,
        reference: PedestrianRawMetrics | None,
        exposure: RouteExposureResult | None,
    ) -> PedestrianRouteComparison:
        return PedestrianRouteComparison(
            route_id=route_id,
            eligible=not reasons,
            reason_codes=reasons,
            raw_metrics=raw,
            normalized_terms=normalized,
            weighted_cost=cost,
            rank=rank,
            fastest_deltas=self._deltas(raw, fastest),
            coolest_deltas=self._deltas(raw, coolest),
            reference_deltas=self._deltas(raw, reference),
            input_snapshot_id=exposure.snapshot_id if exposure else None,
            configuration_version=exposure.configuration_version if exposure else None,
            exposure_source=exposure.source if exposure else None,
            exposure_freshness=exposure.freshness if exposure else None,
            exposure_observation_time=exposure.observation_time if exposure else None,
            exposure_retrieved_at=exposure.retrieved_at if exposure else None,
        )

    @staticmethod
    def _deltas(
        raw: PedestrianRawMetrics, reference: PedestrianRawMetrics | None
    ) -> dict[str, float | None]:
        return {
            term: None
            if reference is None or getattr(raw, term) is None or getattr(reference, term) is None
            else getattr(raw, term) - getattr(reference, term)
            for term in (*_COST_TERMS, "high_heat_minutes")
        }

    @staticmethod
    def _improvement(reference_cost: float, candidate_cost: float) -> float | None:
        return (
            None
            if reference_cost == 0
            else (reference_cost - candidate_cost) / reference_cost * 100
        )
