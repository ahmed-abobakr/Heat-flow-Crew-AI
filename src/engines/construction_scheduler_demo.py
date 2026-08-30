"""Deterministic HF-14 construction-demo scheduling over the fixed scenario.

Pure, side-effect-free engine (ADR-018). It scores the predefined original and
alternative schedules against one thermal snapshot, detects outdoor tasks that
overlap high-risk sampled intervals, and ranks the two candidates with the
section 9.6 cost formula:

    cost = outdoor_task_exposure + priority_penalty + schedule_shift_penalty

Each term is normalized across the eligible candidates and combined through the
versioned ``construction`` policy weights (ADR-020). The engine never mutates
state and never imports UI, CrewAI, or provider code.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.config import ConstructionPolicySettings, ThermalRiskSettings
from src.domain.enums import IndoorOutdoor, Priority
from src.domain.models import ConstructionScenario, ConstructionTask, ThermalSnapshot
from src.engines.thermal_risk import ThermalRiskEngine

_COST_TERMS = ("outdoor_task_exposure", "priority_penalty", "schedule_shift_penalty")

_PRIORITY_WEIGHT = {
    Priority.CRITICAL: 1.0,
    Priority.HIGH: 0.6,
    Priority.NORMAL: 0.3,
    Priority.LOW: 0.1,
}


class ConstructionReasonCode(StrEnum):
    NO_ELIGIBLE_SCHEDULE = "no_eligible_schedule"
    OUTDOOR_TASK_UNSCORED = "outdoor_task_unscored"
    BELOW_MATERIAL_IMPROVEMENT = "below_material_improvement"


class ConstructionModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ConstructionTaskScore(ConstructionModel):
    """Per-task scoring for one schedule candidate; never mutates domain state."""

    task_id: str
    name: str
    task_type: str
    indoor_outdoor: IndoorOutdoor
    priority: Priority
    planned_start: datetime
    duration_minutes: int = Field(ge=0)
    risk: float | None = Field(default=None, ge=0, le=1)
    high_risk_conflict: bool = False
    exposure_risk_minutes: float = Field(ge=0)
    shifted_minutes: int = Field(ge=0)
    priority_weight: float = Field(ge=0)


class HighRiskInterval(ConstructionModel):
    """A sampled forecast condition whose modeled risk is at or above threshold."""

    condition_timestamp: datetime
    normalized_risk: float = Field(ge=0, le=1)


class ConstructionRawMetrics(ConstructionModel):
    outdoor_high_heat_conflicts: int = Field(ge=0)
    exposure_risk_minutes: float = Field(ge=0)
    priority_penalty: float = Field(ge=0)
    shifted_tasks: int = Field(ge=0)
    total_shift_minutes: int = Field(ge=0)


class ConstructionScheduleComparison(ConstructionModel):
    schedule_id: str
    role: Literal["original", "alternative"]
    eligible: bool
    reason_codes: tuple[ConstructionReasonCode, ...] = ()
    raw_metrics: ConstructionRawMetrics
    task_scores: tuple[ConstructionTaskScore, ...]
    normalized_terms: dict[str, float] | None = None
    weighted_cost: float | None = Field(default=None, ge=0)
    rank: int | None = Field(default=None, ge=1)
    deltas_to_original: dict[str, float | None] | None = None
    input_snapshot_id: str | None = None
    configuration_version: str | None = None


class ConstructionSchedulingResult(ConstructionModel):
    scenario_id: str
    input_snapshot_id: str | None
    configuration_version: str
    original_schedule_id: str
    alternative_schedule_id: str
    recommended_schedule_id: str
    material_improvement_met: bool = False
    material_improvement_percent: float | None = Field(default=None, ge=0)
    high_risk_intervals: tuple[HighRiskInterval, ...] = ()
    conflict_task_ids: tuple[str, ...] = ()
    comparisons: tuple[ConstructionScheduleComparison, ...]
    reason_codes: tuple[ConstructionReasonCode, ...] = ()


class ConstructionScheduler:
    """Score and rank the fixed construction-demo schedules (section 9.6)."""

    def __init__(
        self,
        settings: ConstructionPolicySettings,
        thermal_settings: ThermalRiskSettings,
        configuration_version: str,
        risk_engine: ThermalRiskEngine,
    ) -> None:
        self._settings = settings
        self._thermal_settings = thermal_settings
        self._configuration_version = configuration_version
        self._risk_engine = risk_engine

    @property
    def configuration_version(self) -> str:
        return self._configuration_version

    def schedule(
        self, scenario: ConstructionScenario, snapshot: ThermalSnapshot
    ) -> ConstructionSchedulingResult:
        self._validate(scenario, snapshot)
        risks_by_timestamp = {
            condition.timestamp: self._risk(condition, snapshot)
            for condition in snapshot.conditions
        }
        original_starts = {task.id: task.planned_start for task in scenario.tasks}
        alternative_starts = {
            entry.task_id: entry.planned_start for entry in scenario.optimized_schedule
        }
        original = self._score(
            scenario,
            original_starts,
            snapshot,
            risks_by_timestamp,
            scenario.original_schedule_id,
            "original",
        )
        alternative = self._score(
            scenario,
            alternative_starts,
            snapshot,
            risks_by_timestamp,
            scenario.optimized_schedule_id,
            "alternative",
        )
        comparisons = self._rank(original, alternative)
        by_id = {comparison.schedule_id: comparison for comparison in comparisons}
        original = by_id[scenario.original_schedule_id]
        alternative = by_id[scenario.optimized_schedule_id]
        eligible_ids = {item.schedule_id for item in comparisons if item.eligible}
        reason_codes: tuple[ConstructionReasonCode, ...] = ()
        recommended = scenario.original_schedule_id
        material = False
        improvement: float | None = None
        if scenario.original_schedule_id not in eligible_ids:
            reason_codes = (ConstructionReasonCode.NO_ELIGIBLE_SCHEDULE,)
        elif scenario.optimized_schedule_id not in eligible_ids:
            reason_codes = (ConstructionReasonCode.NO_ELIGIBLE_SCHEDULE,)
        elif alternative.weighted_cost is None or original.weighted_cost is None:
            reason_codes = (ConstructionReasonCode.NO_ELIGIBLE_SCHEDULE,)
        else:
            improvement = self._improvement(original.weighted_cost, alternative.weighted_cost)
            if (
                alternative.weighted_cost < original.weighted_cost
                and improvement is not None
                and improvement >= self._settings.material_improvement_percent
            ):
                recommended, material = scenario.optimized_schedule_id, True
            else:
                reason_codes = (ConstructionReasonCode.BELOW_MATERIAL_IMPROVEMENT,)
        return ConstructionSchedulingResult(
            scenario_id=scenario.scenario_id,
            input_snapshot_id=snapshot.id,
            configuration_version=self._configuration_version,
            original_schedule_id=scenario.original_schedule_id,
            alternative_schedule_id=scenario.optimized_schedule_id,
            recommended_schedule_id=recommended,
            material_improvement_met=material,
            material_improvement_percent=improvement,
            high_risk_intervals=self._high_risk_intervals(risks_by_timestamp),
            conflict_task_ids=tuple(
                score.task_id for score in original.task_scores if score.high_risk_conflict
            ),
            comparisons=comparisons,
            reason_codes=reason_codes,
        )

    @staticmethod
    def _validate(scenario: ConstructionScenario, snapshot: ThermalSnapshot) -> None:
        if snapshot.scenario_id != scenario.scenario_id:
            raise ValueError("thermal snapshot not declared for the construction scenario")

    def _risk(self, condition, snapshot: ThermalSnapshot) -> float:
        return self._risk_engine.score_condition(condition, snapshot).normalized_risk

    def _score(
        self,
        scenario: ConstructionScenario,
        starts: dict[str, datetime],
        snapshot: ThermalSnapshot,
        risks_by_timestamp: dict[datetime, float],
        schedule_id: str,
        role: Literal["original", "alternative"],
    ) -> ConstructionScheduleComparison:
        task_scores = [
            self._score_task(task, starts[task.id], risks_by_timestamp) for task in scenario.tasks
        ]
        unscored = tuple(
            score.task_id
            for score in task_scores
            if score.indoor_outdoor is IndoorOutdoor.OUTDOOR and score.risk is None
        )
        reasons: tuple[ConstructionReasonCode, ...] = ()
        if unscored:
            reasons = (ConstructionReasonCode.OUTDOOR_TASK_UNSCORED,)
        conflicts = tuple(score for score in task_scores if score.high_risk_conflict)
        raw = ConstructionRawMetrics(
            outdoor_high_heat_conflicts=len(conflicts),
            exposure_risk_minutes=sum(score.exposure_risk_minutes for score in task_scores),
            priority_penalty=sum(score.priority_weight for score in conflicts),
            shifted_tasks=sum(score.shifted_minutes > 0 for score in task_scores),
            total_shift_minutes=sum(score.shifted_minutes for score in task_scores),
        )
        return ConstructionScheduleComparison(
            schedule_id=schedule_id,
            role=role,
            eligible=not reasons,
            reason_codes=reasons,
            raw_metrics=raw,
            task_scores=tuple(task_scores),
            input_snapshot_id=snapshot.id if not reasons else None,
            configuration_version=self._configuration_version,
        )

    def _score_task(
        self,
        task: ConstructionTask,
        start: datetime,
        risks_by_timestamp: dict[datetime, float],
    ) -> ConstructionTaskScore:
        shifted_minutes = self._shifted_minutes(start, task.planned_start)
        if task.indoor_outdoor is IndoorOutdoor.INDOOR:
            return ConstructionTaskScore(
                task_id=task.id,
                name=task.name,
                task_type=task.task_type,
                indoor_outdoor=task.indoor_outdoor,
                priority=task.priority,
                planned_start=start,
                duration_minutes=task.duration_minutes,
                exposure_risk_minutes=0.0,
                shifted_minutes=shifted_minutes,
                priority_weight=_PRIORITY_WEIGHT[task.priority],
            )
        overlapping = [
            (timestamp, risk)
            for timestamp, risk in risks_by_timestamp.items()
            if start <= timestamp < start + timedelta(minutes=task.duration_minutes)
        ]
        representative: float | None
        if overlapping:
            representative = max(risk for _, risk in overlapping)
        elif risks_by_timestamp:
            nearest = min(
                risks_by_timestamp.items(),
                key=lambda item: (self._minutes_between(start, item[0]), item[0]),
            )
            representative = nearest[1]
        else:
            representative = None
        high_risk_conflict = any(
            risk >= self._thermal_settings.high_heat_risk_threshold for _, risk in overlapping
        )
        return ConstructionTaskScore(
            task_id=task.id,
            name=task.name,
            task_type=task.task_type,
            indoor_outdoor=task.indoor_outdoor,
            priority=task.priority,
            planned_start=start,
            duration_minutes=task.duration_minutes,
            risk=representative,
            high_risk_conflict=high_risk_conflict,
            exposure_risk_minutes=(
                representative * task.duration_minutes if representative is not None else 0.0
            ),
            shifted_minutes=shifted_minutes,
            priority_weight=_PRIORITY_WEIGHT[task.priority],
        )

    def _rank(
        self,
        original: ConstructionScheduleComparison,
        alternative: ConstructionScheduleComparison,
    ) -> tuple[ConstructionScheduleComparison, ...]:
        eligible = [comparison for comparison in (original, alternative) if comparison.eligible]
        normalized = self._normalized(eligible)
        costs = {
            item.schedule_id: sum(
                self._settings.cost_weights[term] * normalized[item.schedule_id][term]
                for term in _COST_TERMS
            )
            for item in eligible
        }
        ranked = sorted(eligible, key=lambda item: (costs[item.schedule_id], item.schedule_id))
        ranks = {item.schedule_id: index for index, item in enumerate(ranked, start=1)}
        comparisons: list[ConstructionScheduleComparison] = []
        for item in (original, alternative):
            if item.schedule_id not in costs:
                comparisons.append(item)
                continue
            deltas = (
                self._deltas(original.raw_metrics, item.raw_metrics, costs, original, item)
                if item.schedule_id == alternative.schedule_id
                else None
            )
            comparisons.append(
                item.model_copy(
                    update={
                        "normalized_terms": normalized[item.schedule_id],
                        "weighted_cost": costs[item.schedule_id],
                        "rank": ranks[item.schedule_id],
                        "deltas_to_original": deltas,
                    }
                )
            )
        return tuple(sorted(comparisons, key=lambda item: item.schedule_id))

    def _normalized(
        self, eligible: list[ConstructionScheduleComparison]
    ) -> dict[str, dict[str, float]]:
        if not eligible:
            return {}
        raw_by_id = {item.schedule_id: item.raw_metrics for item in eligible}
        result: dict[str, dict[str, float]] = {}
        for item in eligible:
            result[item.schedule_id] = {
                "outdoor_task_exposure": self._normalize(
                    raw_by_id[item.schedule_id].exposure_risk_minutes,
                    [raw_by_id[key].exposure_risk_minutes for key in raw_by_id],
                ),
                "priority_penalty": self._normalize(
                    raw_by_id[item.schedule_id].priority_penalty,
                    [raw_by_id[key].priority_penalty for key in raw_by_id],
                ),
                "schedule_shift_penalty": self._normalize(
                    raw_by_id[item.schedule_id].total_shift_minutes,
                    [raw_by_id[key].total_shift_minutes for key in raw_by_id],
                ),
            }
        return result

    @staticmethod
    def _normalize(value: float, values: list[float]) -> float:
        low, high = min(values), max(values)
        return 0.0 if low == high else (value - low) / (high - low)

    @staticmethod
    def _improvement(reference: float, candidate: float) -> float | None:
        return None if reference == 0 else (reference - candidate) / reference * 100

    @staticmethod
    def _deltas(
        reference_metrics: ConstructionRawMetrics,
        candidate_metrics: ConstructionRawMetrics,
        costs: dict[str, float],
        reference: ConstructionScheduleComparison,
        candidate: ConstructionScheduleComparison,
    ) -> dict[str, float | None]:
        return {
            "outdoor_high_heat_conflicts": float(
                candidate_metrics.outdoor_high_heat_conflicts
                - reference_metrics.outdoor_high_heat_conflicts
            ),
            "exposure_risk_minutes": candidate_metrics.exposure_risk_minutes
            - reference_metrics.exposure_risk_minutes,
            "total_shift_minutes": float(
                candidate_metrics.total_shift_minutes - reference_metrics.total_shift_minutes
            ),
            "weighted_cost": (
                (costs[candidate.schedule_id] - costs[reference.schedule_id])
                if candidate.schedule_id in costs and reference.schedule_id in costs
                else None
            ),
        }

    def _high_risk_intervals(
        self, risks_by_timestamp: dict[datetime, float]
    ) -> tuple[HighRiskInterval, ...]:
        return tuple(
            HighRiskInterval(
                condition_timestamp=timestamp, normalized_risk=risk
            )
            for timestamp, risk in sorted(risks_by_timestamp.items())
            if risk >= self._thermal_settings.high_heat_risk_threshold
        )

    @staticmethod
    def _shifted_minutes(start: datetime, original_start: datetime) -> int:
        delta = (start - original_start).total_seconds() / 60
        return int(round(abs(delta)))

    @staticmethod
    def _minutes_between(reference: datetime, candidate: datetime) -> float:
        return abs((candidate - reference).total_seconds()) / 60