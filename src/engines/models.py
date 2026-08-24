"""Immutable result models for deterministic thermal calculations."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from math import isclose, isfinite

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.domain.enums import DataFreshness, RouteMode
from src.domain.models import Coordinate


class ScoreStatus(StrEnum):
    SCORED = "scored"
    INCOMPLETE = "incomplete"
    INSUFFICIENT_THERMAL_DATA = "insufficient_thermal_data"
    NO_SPATIAL_TIME_MATCH = "no_spatial_time_match"


class MatchReason(StrEnum):
    NEAREST_ELIGIBLE_SAMPLE = "nearest_eligible_sample"
    NO_SPATIAL_TIME_MATCH = "no_spatial_time_match"


class EngineModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ThermalRiskBreakdown(EngineModel):
    normalized_risk: float = Field(ge=0, le=1)
    component_scores: dict[str, float]
    active_weights: dict[str, float]
    snapshot_id: str
    condition_coordinate: Coordinate
    condition_timestamp: datetime
    source: str
    freshness: DataFreshness
    observation_time: datetime
    retrieved_at: datetime
    configuration_version: str

    @model_validator(mode="after")
    def validate_components_and_weights(self) -> ThermalRiskBreakdown:
        if set(self.component_scores) != set(self.active_weights):
            raise ValueError("component scores and active weights must have identical measures")
        if not self.component_scores:
            raise ValueError("at least one active thermal component is required")
        if any(
            not isfinite(score) or score < 0 or score > 1
            for score in self.component_scores.values()
        ):
            raise ValueError("component scores must be finite values in [0, 1]")
        if any(not isfinite(weight) or weight <= 0 for weight in self.active_weights.values()):
            raise ValueError("active weights must be finite positive values")
        if not isclose(sum(self.active_weights.values()), 1.0, abs_tol=1e-9):
            raise ValueError("active weights must sum to one within 1e-9")
        return self


class SegmentThermalMatch(EngineModel):
    segment_id: str
    midpoint: Coordinate
    midpoint_time: datetime
    status: ScoreStatus
    reason: MatchReason
    condition_coordinate: Coordinate | None = None
    condition_timestamp: datetime | None = None
    spatial_distance_km: float | None = Field(default=None, ge=0)
    temporal_distance_minutes: float | None = Field(default=None, ge=0)


class SegmentExposureBreakdown(EngineModel):
    segment_id: str
    duration_minutes: float = Field(gt=0)
    match: SegmentThermalMatch
    status: ScoreStatus
    risk: ThermalRiskBreakdown | None = None
    exposure_risk_minutes: float | None = Field(default=None, ge=0)
    high_heat_minutes: float = Field(ge=0)
    reason: ScoreStatus | None = None


class RouteExposureResult(EngineModel):
    route_id: str
    mode: RouteMode
    snapshot_id: str
    source: str
    freshness: DataFreshness
    observation_time: datetime
    retrieved_at: datetime
    configuration_version: str
    status: ScoreStatus
    segments: tuple[SegmentExposureBreakdown, ...]
    scored_exposure_risk_minutes: float = Field(ge=0)
    total_exposure_risk_minutes: float | None = Field(default=None, ge=0)
    scored_high_heat_minutes: float = Field(ge=0)
    high_heat_minutes: float | None = Field(default=None, ge=0)
    unscored_segment_ids: tuple[str, ...] = ()
