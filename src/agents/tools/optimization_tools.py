"""Typed tool adapter for validated candidate and plan summaries.

Thin, deterministic adapter over optimizer output for the Operations
Optimization Agent role (ADR-008). It repackages already-calculated candidate
comparisons and eligibility into typed output. It never creates unvalidated
route/plan metrics or mutates state.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from src.engines.pedestrian_optimizer import PedestrianOptimizationResult
from src.services.construction_demo_service import ConstructionDecisionContext
from src.services.delivery_service import (
    DeliveryCandidateComparison,
    DeliveryDecisionContext,
)


class CandidateSummary(BaseModel):
    """A single validated candidate offered to the decision layer."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    option_id: str
    label: str
    eligible: bool
    reason_codes: tuple[str, ...] = ()
    weighted_cost: float | None = Field(default=None, ge=0)
    rank: int | None = Field(default=None, ge=1)
    snapshot_id: str | None = None


class CandidateSetSummary(BaseModel):
    """The current, calculated candidate set an agent may choose from."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: str
    current_snapshot_id: str
    candidate_context_id: str | None = None
    current_plan_id: str
    recommended_option_id: str | None = None
    material_improvement_met: bool
    candidates: tuple[CandidateSummary, ...]


def _delivery_candidate(item: DeliveryCandidateComparison) -> CandidateSummary:
    return CandidateSummary(
        option_id=item.plan_id,
        label=item.plan_id,
        eligible=item.eligible,
        reason_codes=tuple(code for code in item.optimizer_reason_codes),
        weighted_cost=item.weighted_cost,
        rank=item.rank,
        snapshot_id=item.input_snapshot_id,
    )


def _from_delivery(context: DeliveryDecisionContext) -> CandidateSetSummary:
    return CandidateSetSummary(
        mode="DELIVERY",
        current_snapshot_id=context.input_snapshot_id or "",
        candidate_context_id=context.candidate_context_id,
        current_plan_id=context.baseline_plan_id,
        recommended_option_id=context.recommended_plan_id,
        material_improvement_met=not context.keep_current,
        candidates=tuple(_delivery_candidate(item) for item in context.eligible_comparisons),
    )


def _from_pedestrian(result: PedestrianOptimizationResult) -> CandidateSetSummary:
    return CandidateSetSummary(
        mode="PEDESTRIAN",
        current_snapshot_id=result.input_snapshot_id or "",
        candidate_context_id=None,
        current_plan_id=result.reference_route_id or result.fastest_route_id or "",
        recommended_option_id=result.recommended_route_id,
        material_improvement_met=result.material_improvement_met,
        candidates=tuple(
            CandidateSummary(
                option_id=item.route_id,
                label=item.route_id,
                eligible=item.eligible,
                reason_codes=tuple(code for code in item.reason_codes),
                weighted_cost=item.weighted_cost,
                rank=item.rank,
                snapshot_id=item.input_snapshot_id,
            )
            for item in result.comparisons
        ),
    )


def _from_construction(context: ConstructionDecisionContext) -> CandidateSetSummary:
    return CandidateSetSummary(
        mode="CONSTRUCTION_DEMO",
        current_snapshot_id=context.input_snapshot_id or "",
        candidate_context_id=context.candidate_context_id,
        current_plan_id=context.original_schedule_id,
        recommended_option_id=context.recommended_schedule_id,
        material_improvement_met=not context.keep_current,
        candidates=tuple(
            CandidateSummary(
                option_id=item.schedule_id,
                label=item.schedule_id,
                eligible=item.eligible,
                reason_codes=tuple(code for code in item.reason_codes),
                weighted_cost=item.weighted_cost,
                rank=item.rank,
                snapshot_id=item.input_snapshot_id,
            )
            for item in context.eligible_comparisons
        ),
    )


class CandidateSummaryTool:
    """Repackage a deterministic optimizer result into typed candidate output."""

    def run_delivery(self, context: DeliveryDecisionContext) -> CandidateSetSummary:
        return _from_delivery(context)

    def run_pedestrian(self, result: PedestrianOptimizationResult) -> CandidateSetSummary:
        return _from_pedestrian(result)

    def run_construction(self, context: ConstructionDecisionContext) -> CandidateSetSummary:
        return _from_construction(context)
