"""Pure deterministic comparison and ranking of HF-06 delivery results."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from math import isclose, isfinite

from pydantic import Field

from src.config import DeliveryPolicySettings
from src.domain.enums import DataFreshness
from src.engines.delivery_constraints import (
    DeliveryConstraintCode,
    DeliveryConstraintModel,
    DeliveryConstraintReason,
    DeliveryConstraintSeverity,
    DeliveryPlanValidation,
    DeliveryValidationSet,
)

_COST_TERMS = (
    "travel_time",
    "thermal_exposure",
    "delivery_delay",
    "distance",
    "priority_penalty",
)
_MAX_STORED_CANDIDATES = 3


class DeliveryOptimizationReasonCode(StrEnum):
    STORED_BASELINE_NOT_ELIGIBLE = "stored_baseline_not_eligible"
    REFERENCE_NOT_ELIGIBLE = "reference_not_eligible"
    OUTSIDE_BOUNDED_CANDIDATE_SET = "outside_bounded_candidate_set"
    CONSTRAINTS_INELIGIBLE = "constraints_ineligible"
    CONTEXT_MISMATCH = "context_mismatch"
    INCOMPLETE_METRICS = "incomplete_metrics"
    NO_ELIGIBLE_REPLACEMENT = "no_eligible_replacement"
    ZERO_BASELINE_COST = "zero_baseline_cost"
    BELOW_MATERIAL_IMPROVEMENT = "below_material_improvement"


class DeliveryExclusionSource(StrEnum):
    HF06_CONSTRAINT = "hf06_constraint"
    OPTIMIZER = "optimizer"


class DeliveryCandidateGenerator:
    """Bound the route-backed, stored MVP candidate set without fabricating geometry."""

    def generate(self, validation_set: DeliveryValidationSet) -> tuple[DeliveryPlanValidation, ...]:
        """Return route-backed plans for the bounded search in deterministic order.

        The committed demo fixture is the route-generation source: every returned
        plan already has geometry/timing that HF-06 can validate.  New stop orders
        must first be routed and validated upstream before entering this boundary.
        """
        plans_by_id = {plan.plan_id: plan for plan in validation_set.plans}
        baseline = plans_by_id.get(validation_set.baseline_plan_id)
        if baseline is None:
            return ()
        alternatives = sorted(
            (plan for plan in validation_set.plans if plan.plan_id != baseline.plan_id),
            key=lambda plan: plan.plan_id,
        )
        return (baseline, *alternatives[: _MAX_STORED_CANDIDATES - 1])


class DeliveryExclusionReason(DeliveryConstraintModel):
    source: DeliveryExclusionSource
    code: DeliveryConstraintCode | DeliveryOptimizationReasonCode
    detail: str


class DeliveryRawMetrics(DeliveryConstraintModel):
    travel_time: float = Field(ge=0)
    thermal_exposure: float | None = Field(default=None, ge=0)
    delivery_delay: float = Field(ge=0)
    distance: float = Field(ge=0)
    priority_penalty: float = Field(ge=0)
    high_heat_minutes: float | None = Field(default=None, ge=0)
    scored_thermal_exposure: float | None = Field(default=None, ge=0)
    scored_high_heat_minutes: float | None = Field(default=None, ge=0)
    unscored_segment_ids: tuple[str, ...] = ()


class DeliveryConstraintEligibilityDelta(DeliveryConstraintModel):
    """HF-06 constraint and eligibility change relative to the stored baseline."""

    baseline_hf06_eligible: bool | None = None
    candidate_hf06_eligible: bool
    hf06_eligibility_changed: bool | None = None
    added_constraint_reasons: tuple[DeliveryConstraintReason, ...] = ()
    resolved_constraint_reasons: tuple[DeliveryConstraintReason, ...] = ()


class DeliveryCandidateComparison(DeliveryConstraintModel):
    plan_id: str
    eligible: bool
    constraint_reasons: tuple[DeliveryConstraintReason, ...]
    optimizer_reason_codes: tuple[DeliveryOptimizationReasonCode, ...]
    exclusion_reasons: tuple[DeliveryExclusionReason, ...]
    raw_metrics: DeliveryRawMetrics
    normalized_terms: dict[str, float] | None = None
    weighted_cost: float | None = Field(default=None, ge=0)
    rank: int | None = Field(default=None, ge=1)
    baseline_deltas: dict[str, float | None]
    baseline_constraint_eligibility_delta: DeliveryConstraintEligibilityDelta
    reference_deltas: dict[str, float | None]
    material_improvement_percent: float | None = None
    input_snapshot_id: str | None = None
    configuration_version: str | None = None
    exposure_source: str | None = None
    exposure_freshness: DataFreshness | None = None
    exposure_observation_time: datetime | None = None
    exposure_retrieved_at: datetime | None = None


class DeliveryOptimizationResult(DeliveryConstraintModel):
    baseline_plan_id: str
    reference_plan_id: str
    input_snapshot_id: str | None = None
    configuration_version: str
    comparisons: tuple[DeliveryCandidateComparison, ...]
    candidate_plan_ids: tuple[str, ...]
    recommended_plan_id: str | None = None
    material_improvement_met: bool
    keep_current: bool
    reason_codes: tuple[DeliveryOptimizationReasonCode, ...]


class DeliveryOptimizer:
    """Rank complete, HF-06-eligible plans with a configured weighted cost."""

    def __init__(self, settings: DeliveryPolicySettings, configuration_version: str) -> None:
        self._settings = settings
        self._configuration_version = configuration_version
        self._weights = self._validated_weights(settings.cost_weights)
        self._generator = DeliveryCandidateGenerator()

    @property
    def configuration_version(self) -> str:
        """Version carried through every comparison result."""
        return self._configuration_version

    def optimize(
        self,
        validation_set: DeliveryValidationSet,
        active_plan_id: str | None = None,
        candidate_plan_ids: tuple[str, ...] | None = None,
    ) -> DeliveryOptimizationResult:
        """Return every plan comparison and a deterministic replacement recommendation."""
        candidate_plan_ids = self._candidate_plan_ids(validation_set, candidate_plan_ids)
        reference_plan_id = active_plan_id or validation_set.baseline_plan_id
        stored_baseline = next(
            (
                plan
                for plan in validation_set.plans
                if plan.plan_id == validation_set.baseline_plan_id
            ),
            None,
        )
        reference = next(
            (
                plan
                for plan in validation_set.plans
                if plan.plan_id == reference_plan_id
            ),
            None,
        )
        raw_by_plan_id = {plan.plan_id: self._raw_metrics(plan) for plan in validation_set.plans}
        candidate_reasons = {
            plan.plan_id: self._candidate_reasons(plan, validation_set, candidate_plan_ids)
            for plan in validation_set.plans
        }
        stored_baseline_is_eligible = (
            stored_baseline is not None
            and not candidate_reasons[stored_baseline.plan_id]
        )
        if not stored_baseline_is_eligible:
            candidate_reasons = {
                plan_id: reasons
                if DeliveryOptimizationReasonCode.STORED_BASELINE_NOT_ELIGIBLE in reasons
                else (*reasons, DeliveryOptimizationReasonCode.STORED_BASELINE_NOT_ELIGIBLE)
                for plan_id, reasons in candidate_reasons.items()
            }
        eligible_ids = tuple(
            plan.plan_id
            for plan in validation_set.plans
            if stored_baseline_is_eligible and not candidate_reasons[plan.plan_id]
        )
        normalized_by_plan_id = self._normalized_terms(eligible_ids, raw_by_plan_id)
        cost_by_plan_id = {
            plan_id: sum(
                self._weights[term] * normalized_by_plan_id[plan_id][term]
                for term in _COST_TERMS
            )
            for plan_id in eligible_ids
        }
        rank_by_plan_id = {
            plan_id: rank
            for rank, plan_id in enumerate(
                sorted(eligible_ids, key=lambda value: (cost_by_plan_id[value], value)), start=1
            )
        }

        reference_cost = (
            cost_by_plan_id.get(reference_plan_id)
            if reference is not None
            else None
        )
        comparisons = tuple(
            self._comparison(
                plan,
                raw_by_plan_id[plan.plan_id],
                candidate_reasons[plan.plan_id],
                normalized_by_plan_id.get(plan.plan_id),
                cost_by_plan_id.get(plan.plan_id),
                rank_by_plan_id.get(plan.plan_id),
                stored_baseline,
                reference,
                reference_cost,
            )
            for plan in validation_set.plans
        )
        recommended_plan_id, improvement_met, result_reasons = self._recommendation(
            validation_set,
            stored_baseline_is_eligible,
            reference,
            reference_cost,
            comparisons,
        )
        return DeliveryOptimizationResult(
            baseline_plan_id=validation_set.baseline_plan_id,
            reference_plan_id=reference_plan_id,
            input_snapshot_id=validation_set.input_snapshot_id,
            configuration_version=self._configuration_version,
            comparisons=comparisons,
            candidate_plan_ids=candidate_plan_ids,
            recommended_plan_id=recommended_plan_id,
            material_improvement_met=improvement_met,
            keep_current=not improvement_met,
            reason_codes=result_reasons,
        )

    def _candidate_plan_ids(
        self,
        validation_set: DeliveryValidationSet,
        requested_ids: tuple[str, ...] | None,
    ) -> tuple[str, ...]:
        if requested_ids is None:
            return tuple(plan.plan_id for plan in self._generator.generate(validation_set))
        if len(requested_ids) != len(set(requested_ids)):
            raise ValueError("candidate_plan_ids must not contain duplicates")
        if len(requested_ids) > _MAX_STORED_CANDIDATES:
            raise ValueError("candidate_plan_ids exceeds the bounded delivery candidate limit")
        known_ids = {plan.plan_id for plan in validation_set.plans}
        if set(requested_ids) - known_ids:
            raise ValueError("candidate_plan_ids must refer to HF-06 validation results")
        if validation_set.baseline_plan_id not in requested_ids:
            raise ValueError("candidate_plan_ids must include the stored baseline")
        return requested_ids

    def _candidate_reasons(
        self,
        plan: DeliveryPlanValidation,
        validation_set: DeliveryValidationSet,
        candidate_plan_ids: tuple[str, ...],
    ) -> tuple[DeliveryOptimizationReasonCode, ...]:
        reasons: list[DeliveryOptimizationReasonCode] = []
        if not plan.eligible:
            reasons.append(DeliveryOptimizationReasonCode.CONSTRAINTS_INELIGIBLE)
        if plan.plan_id not in candidate_plan_ids:
            reasons.append(DeliveryOptimizationReasonCode.OUTSIDE_BOUNDED_CANDIDATE_SET)
        if (
            validation_set.input_snapshot_id is None
            or plan.exposure_snapshot_id != validation_set.input_snapshot_id
            or plan.configuration_version != validation_set.configuration_version
            or plan.configuration_version != self._configuration_version
        ):
            reasons.append(DeliveryOptimizationReasonCode.CONTEXT_MISMATCH)
        if plan.total_exposure_risk_minutes is None or plan.high_heat_minutes is None:
            if DeliveryOptimizationReasonCode.INCOMPLETE_METRICS not in reasons:
                reasons.append(DeliveryOptimizationReasonCode.INCOMPLETE_METRICS)
        return tuple(reasons)

    @staticmethod
    def _raw_metrics(plan: DeliveryPlanValidation) -> DeliveryRawMetrics:
        return DeliveryRawMetrics(
            travel_time=plan.travel_duration_minutes,
            thermal_exposure=plan.total_exposure_risk_minutes,
            delivery_delay=sum(stop.lateness_minutes for stop in plan.stop_timings),
            distance=plan.total_distance_km,
            priority_penalty=plan.priority_penalty,
            high_heat_minutes=plan.high_heat_minutes,
            scored_thermal_exposure=plan.scored_exposure_risk_minutes,
            scored_high_heat_minutes=plan.scored_high_heat_minutes,
            unscored_segment_ids=plan.unscored_segment_ids,
        )

    def _normalized_terms(
        self,
        eligible_ids: tuple[str, ...],
        raw_by_plan_id: dict[str, DeliveryRawMetrics],
    ) -> dict[str, dict[str, float]]:
        if not eligible_ids:
            return {}
        values = {
            term: [self._metric(raw_by_plan_id[plan_id], term) for plan_id in eligible_ids]
            for term in _COST_TERMS
        }
        return {
            plan_id: {
                term: self._normalize(self._metric(raw_by_plan_id[plan_id], term), values[term])
                for term in _COST_TERMS
            }
            for plan_id in eligible_ids
        }

    def _comparison(
        self,
        plan: DeliveryPlanValidation,
        raw: DeliveryRawMetrics,
        optimizer_reasons: tuple[DeliveryOptimizationReasonCode, ...],
        normalized_terms: dict[str, float] | None,
        weighted_cost: float | None,
        rank: int | None,
        stored_baseline: DeliveryPlanValidation | None,
        reference: DeliveryPlanValidation | None,
        reference_cost: float | None,
    ) -> DeliveryCandidateComparison:
        improvement = self._improvement_percent(
            plan.plan_id, weighted_cost, reference, reference_cost
        )
        return DeliveryCandidateComparison(
            plan_id=plan.plan_id,
            eligible=not optimizer_reasons,
            constraint_reasons=plan.reasons,
            optimizer_reason_codes=optimizer_reasons,
            exclusion_reasons=self._exclusion_reasons(plan, optimizer_reasons),
            raw_metrics=raw,
            normalized_terms=normalized_terms,
            weighted_cost=weighted_cost,
            rank=rank,
            baseline_deltas=self._deltas(
                raw, self._raw_metrics(stored_baseline) if stored_baseline else None
            ),
            baseline_constraint_eligibility_delta=self._constraint_eligibility_delta(
                plan, stored_baseline
            ),
            reference_deltas=self._deltas(
                raw, self._raw_metrics(reference) if reference else None
            ),
            material_improvement_percent=improvement,
            input_snapshot_id=plan.exposure_snapshot_id,
            configuration_version=plan.configuration_version,
            exposure_source=plan.exposure_source,
            exposure_freshness=plan.exposure_freshness,
            exposure_observation_time=plan.exposure_observation_time,
            exposure_retrieved_at=plan.exposure_retrieved_at,
        )

    @staticmethod
    def _exclusion_reasons(
        plan: DeliveryPlanValidation,
        optimizer_reasons: tuple[DeliveryOptimizationReasonCode, ...],
    ) -> tuple[DeliveryExclusionReason, ...]:
        constraint_reasons = tuple(
            DeliveryExclusionReason(
                source=DeliveryExclusionSource.HF06_CONSTRAINT,
                code=reason.code,
                detail=reason.detail,
            )
            for reason in plan.reasons
            if reason.severity == DeliveryConstraintSeverity.ERROR
        )
        engine_reasons = tuple(
            DeliveryExclusionReason(
                source=DeliveryExclusionSource.OPTIMIZER,
                code=reason,
                detail=reason.value.replace("_", " "),
            )
            for reason in optimizer_reasons
        )
        return constraint_reasons + engine_reasons

    def _recommendation(
        self,
        validation_set: DeliveryValidationSet,
        stored_baseline_is_eligible: bool,
        reference: DeliveryPlanValidation | None,
        reference_cost: float | None,
        comparisons: tuple[DeliveryCandidateComparison, ...],
    ) -> tuple[str | None, bool, tuple[DeliveryOptimizationReasonCode, ...]]:
        if not stored_baseline_is_eligible:
            return (
                None,
                False,
                (DeliveryOptimizationReasonCode.STORED_BASELINE_NOT_ELIGIBLE,),
            )
        if reference is None or reference_cost is None:
            return None, False, (DeliveryOptimizationReasonCode.REFERENCE_NOT_ELIGIBLE,)
        if reference_cost == 0:
            return (
                reference.plan_id,
                False,
                (DeliveryOptimizationReasonCode.ZERO_BASELINE_COST,),
            )
        replacements = [
            comparison
            for comparison in comparisons
            if comparison.eligible and comparison.plan_id != reference.plan_id
        ]
        if not replacements:
            return (
                reference.plan_id,
                False,
                (DeliveryOptimizationReasonCode.NO_ELIGIBLE_REPLACEMENT,),
            )
        best = min(replacements, key=lambda value: (value.weighted_cost, value.plan_id))
        if best.weighted_cost is not None and self.meets_material_improvement(
            reference_cost, best.weighted_cost
        ):
            return best.plan_id, True, ()
        return (
            reference.plan_id,
            False,
            (DeliveryOptimizationReasonCode.BELOW_MATERIAL_IMPROVEMENT,),
        )

    @staticmethod
    def _metric(raw: DeliveryRawMetrics, term: str) -> float:
        value = getattr(raw, term)
        if value is None:
            raise ValueError(f"eligible candidate is missing {term}")
        return value

    @staticmethod
    def _normalize(value: float, values: list[float]) -> float:
        lower, upper = min(values), max(values)
        return 0.0 if lower == upper else (value - lower) / (upper - lower)

    @staticmethod
    def _deltas(
        raw: DeliveryRawMetrics, baseline: DeliveryRawMetrics | None
    ) -> dict[str, float | None]:
        if baseline is None:
            return {term: None for term in (*_COST_TERMS, "high_heat_minutes")}
        return {
            term: (
                None
                if getattr(raw, term) is None or getattr(baseline, term) is None
                else getattr(raw, term) - getattr(baseline, term)
            )
            for term in (*_COST_TERMS, "high_heat_minutes")
        }

    @staticmethod
    def _constraint_eligibility_delta(
        plan: DeliveryPlanValidation,
        baseline: DeliveryPlanValidation | None,
    ) -> DeliveryConstraintEligibilityDelta:
        if baseline is None:
            return DeliveryConstraintEligibilityDelta(candidate_hf06_eligible=plan.eligible)
        baseline_reason_keys = {
            DeliveryOptimizer._reason_key(reason) for reason in baseline.reasons
        }
        plan_reason_keys = {DeliveryOptimizer._reason_key(reason) for reason in plan.reasons}
        return DeliveryConstraintEligibilityDelta(
            baseline_hf06_eligible=baseline.eligible,
            candidate_hf06_eligible=plan.eligible,
            hf06_eligibility_changed=plan.eligible != baseline.eligible,
            added_constraint_reasons=tuple(
                reason
                for reason in plan.reasons
                if DeliveryOptimizer._reason_key(reason) not in baseline_reason_keys
            ),
            resolved_constraint_reasons=tuple(
                reason
                for reason in baseline.reasons
                if DeliveryOptimizer._reason_key(reason) not in plan_reason_keys
            ),
        )

    @staticmethod
    def _reason_key(reason: DeliveryConstraintReason) -> tuple[object, ...]:
        return reason.code, reason.severity, reason.stop_id, reason.segment_id

    @staticmethod
    def _improvement_percent(
        plan_id: str,
        cost: float | None,
        baseline: DeliveryPlanValidation | None,
        baseline_cost: float | None,
    ) -> float | None:
        if (
            baseline is None
            or plan_id == baseline.plan_id
            or cost is None
            or baseline_cost is None
            or baseline_cost == 0
        ):
            return None
        return DeliveryOptimizer.material_improvement_percent(baseline_cost, cost)

    @staticmethod
    def material_improvement_percent(reference_cost: float, candidate_cost: float) -> float | None:
        """Return lower-is-better objective improvement, or ``None`` for zero reference cost."""
        if reference_cost == 0:
            return None
        return ((reference_cost - candidate_cost) / reference_cost) * 100

    def meets_material_improvement(self, reference_cost: float, candidate_cost: float) -> bool:
        """Apply the versioned delivery replacement threshold without rounding."""
        improvement = self.material_improvement_percent(reference_cost, candidate_cost)
        return (
            improvement is not None
            and (
                improvement > self._settings.material_improvement_percent
                or isclose(
                    improvement,
                    self._settings.material_improvement_percent,
                    abs_tol=1e-12,
                )
            )
        )

    @staticmethod
    def _validated_weights(weights: dict[str, float]) -> dict[str, float]:
        if set(weights) != set(_COST_TERMS):
            expected = ", ".join(_COST_TERMS)
            raise ValueError(f"delivery cost weights must contain exactly: {expected}")
        if (
            any(not isfinite(value) or value < 0 for value in weights.values())
            or sum(weights.values()) <= 0
        ):
            raise ValueError("delivery cost weights must be finite, non-negative, and sum to > 0")
        return dict(weights)
