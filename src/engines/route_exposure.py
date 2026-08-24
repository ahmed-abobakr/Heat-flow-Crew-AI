"""Pure deterministic route exposure calculation and sample matching."""

from __future__ import annotations

from datetime import datetime
from math import asin, cos, isclose, radians, sin, sqrt

from src.config import ThermalRiskSettings
from src.domain.models import Coordinate, RoutePlan, RouteSegment, ThermalCondition, ThermalSnapshot
from src.engines.models import (
    MatchReason,
    RouteExposureResult,
    ScoreStatus,
    SegmentExposureBreakdown,
    SegmentThermalMatch,
)
from src.engines.thermal_risk import ThermalRiskEngine


class RouteExposureEngine:
    def __init__(self, settings: ThermalRiskSettings, configuration_version: str) -> None:
        self._settings = settings
        self._risk = ThermalRiskEngine(settings, configuration_version)
        self._configuration_version = configuration_version

    def score_route(self, route: RoutePlan, snapshot: ThermalSnapshot) -> RouteExposureResult:
        segments = tuple(self._score_segment(segment, snapshot) for segment in route.segments)
        unscored = tuple(item.segment_id for item in segments if item.status != ScoreStatus.SCORED)
        scored_exposure = sum(item.exposure_risk_minutes or 0 for item in segments)
        scored_high_heat = sum(item.high_heat_minutes for item in segments)
        return RouteExposureResult(
            route_id=route.id,
            mode=route.mode,
            snapshot_id=snapshot.id,
            source=snapshot.source,
            freshness=snapshot.freshness,
            observation_time=snapshot.observation_time,
            retrieved_at=snapshot.retrieved_at,
            configuration_version=self._configuration_version,
            status=ScoreStatus.INCOMPLETE if unscored else ScoreStatus.SCORED,
            segments=segments,
            scored_exposure_risk_minutes=scored_exposure,
            total_exposure_risk_minutes=None if unscored else scored_exposure,
            scored_high_heat_minutes=scored_high_heat,
            high_heat_minutes=None if unscored else scored_high_heat,
            unscored_segment_ids=unscored,
        )

    def _score_segment(
        self, segment: RouteSegment, snapshot: ThermalSnapshot
    ) -> SegmentExposureBreakdown:
        midpoint = Coordinate(
            latitude=(segment.start.latitude + segment.end.latitude) / 2,
            longitude=(segment.start.longitude + segment.end.longitude) / 2,
        )
        midpoint_time = (
            segment.estimated_start + (segment.estimated_end - segment.estimated_start) / 2
        )
        match = self._match(segment.id, midpoint, midpoint_time, snapshot.conditions)
        if match.status != ScoreStatus.SCORED:
            return SegmentExposureBreakdown(
                segment_id=segment.id,
                duration_minutes=segment.duration_minutes,
                match=match,
                status=ScoreStatus.NO_SPATIAL_TIME_MATCH,
                high_heat_minutes=0,
                reason=MatchReason.NO_SPATIAL_TIME_MATCH,
            )
        condition = next(
            condition
            for condition in snapshot.conditions
            if (
                condition.coordinate == match.condition_coordinate
                and condition.timestamp == match.condition_timestamp
            )
        )
        try:
            risk = self._risk.score_condition(condition, snapshot)
        except ValueError:
            return SegmentExposureBreakdown(
                segment_id=segment.id,
                duration_minutes=segment.duration_minutes,
                match=match,
                status=ScoreStatus.INSUFFICIENT_THERMAL_DATA,
                high_heat_minutes=0,
                reason=ScoreStatus.INSUFFICIENT_THERMAL_DATA,
            )
        exposure = risk.normalized_risk * segment.duration_minutes
        return SegmentExposureBreakdown(
            segment_id=segment.id,
            duration_minutes=segment.duration_minutes,
            match=match,
            status=ScoreStatus.SCORED,
            risk=risk,
            exposure_risk_minutes=exposure,
            high_heat_minutes=(
                segment.duration_minutes
                if (
                    risk.normalized_risk >= self._settings.high_heat_risk_threshold
                    or isclose(
                        risk.normalized_risk,
                        self._settings.high_heat_risk_threshold,
                        abs_tol=1e-12,
                    )
                )
                else 0
            ),
        )

    def _match(
        self,
        segment_id: str,
        midpoint: Coordinate,
        midpoint_time: datetime,
        conditions: tuple[ThermalCondition, ...],
    ) -> SegmentThermalMatch:
        candidates: list[tuple[float, float, float, datetime, int, ThermalCondition]] = []
        for index, condition in enumerate(conditions):
            spatial = _haversine_km(midpoint, condition.coordinate)
            temporal = abs((condition.timestamp - midpoint_time).total_seconds()) / 60
            if (
                spatial <= self._settings.spatial_match_tolerance_km
                and temporal <= self._settings.temporal_match_tolerance_minutes
            ):
                normalized_distance = (
                    spatial / self._settings.spatial_match_tolerance_km
                    + temporal / self._settings.temporal_match_tolerance_minutes
                )
                candidates.append(
                    (
                        normalized_distance,
                        spatial,
                        temporal,
                        condition.timestamp,
                        index,
                        condition,
                    )
                )
        if not candidates:
            return SegmentThermalMatch(
                segment_id=segment_id,
                midpoint=midpoint,
                midpoint_time=midpoint_time,
                status=ScoreStatus.NO_SPATIAL_TIME_MATCH,
                reason=ScoreStatus.NO_SPATIAL_TIME_MATCH,
            )
        _, spatial, temporal, _, _, condition = min(candidates, key=lambda item: item[:5])
        return SegmentThermalMatch(
            segment_id=segment_id,
            midpoint=midpoint,
            midpoint_time=midpoint_time,
            status=ScoreStatus.SCORED,
            reason=MatchReason.NEAREST_ELIGIBLE_SAMPLE,
            condition_coordinate=condition.coordinate,
            condition_timestamp=condition.timestamp,
            spatial_distance_km=spatial,
            temporal_distance_minutes=temporal,
        )


def _haversine_km(first: Coordinate, second: Coordinate) -> float:
    latitude_delta = radians(second.latitude - first.latitude)
    longitude_delta = radians(second.longitude - first.longitude)
    value = (
        sin(latitude_delta / 2) ** 2
        + cos(radians(first.latitude))
        * cos(radians(second.latitude))
        * sin(longitude_delta / 2) ** 2
    )
    return 6371.0088 * 2 * asin(sqrt(value))
