"""Typed HF-08 delivery workflow entry point, without agent or policy side effects."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict

from src.engines.delivery_optimizer import DeliveryCandidateComparison, DeliveryOptimizationResult
from src.engines.models import RouteExposureResult
from src.services.delivery_optimization_service import DeliveryOptimizationService


class DeliveryDecisionContext(BaseModel):
    """Validated optimizer output safe to hand to a later agent/policy adapter."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    input_snapshot_id: str | None
    configuration_version: str
    baseline_plan_id: str
    reference_plan_id: str
    recommended_plan_id: str | None
    keep_current: bool
    eligible_comparisons: tuple[DeliveryCandidateComparison, ...]


class DeliveryService:
    """Run HF-06/HF-07 and expose only validated comparisons to downstream layers."""

    def __init__(self, optimization_service: DeliveryOptimizationService) -> None:
        self._optimization_service = optimization_service

    def plan(
        self,
        exposures_by_plan_id: Mapping[str, RouteExposureResult],
        active_plan_id: str | None = None,
    ) -> DeliveryDecisionContext:
        _, optimization = self._optimization_service.optimize(
            exposures_by_plan_id, active_plan_id
        )
        return self._decision_context(optimization)

    @staticmethod
    def _decision_context(optimization: DeliveryOptimizationResult) -> DeliveryDecisionContext:
        return DeliveryDecisionContext(
            input_snapshot_id=optimization.input_snapshot_id,
            configuration_version=optimization.configuration_version,
            baseline_plan_id=optimization.baseline_plan_id,
            reference_plan_id=optimization.reference_plan_id,
            recommended_plan_id=optimization.recommended_plan_id,
            keep_current=optimization.keep_current,
            eligible_comparisons=tuple(
                comparison for comparison in optimization.comparisons if comparison.eligible
            ),
        )
