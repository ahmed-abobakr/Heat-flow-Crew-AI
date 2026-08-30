"""HF-06 → HF-07 application seam for delivery planning workflows."""

from __future__ import annotations

from collections.abc import Mapping

from src.domain.models import DeliveryPlan, DeliveryScenario, ThermalSnapshot
from src.engines.delivery_candidate_generation import RoutedDeliveryCandidateGenerator
from src.engines.delivery_constraints import DeliveryValidationSet
from src.engines.delivery_optimizer import DeliveryOptimizationResult, DeliveryOptimizer
from src.engines.models import RouteExposureResult
from src.engines.route_exposure import RouteExposureEngine
from src.services.delivery_baseline_service import DeliveryBaselineService


class DeliveryOptimizationService:
    """Return validated comparisons ready for a later HF-08 decision/policy boundary."""

    def __init__(
        self,
        baseline_service: DeliveryBaselineService,
        optimizer: DeliveryOptimizer,
        candidate_generator: RoutedDeliveryCandidateGenerator | None = None,
        exposure_engine: RouteExposureEngine | None = None,
    ) -> None:
        self._baseline_service = baseline_service
        self._optimizer = optimizer
        self._candidate_generator = candidate_generator
        self._exposure_engine = exposure_engine

    def optimize(
        self,
        exposures_by_plan_id: Mapping[str, RouteExposureResult],
        active_plan_id: str | None = None,
    ) -> tuple[DeliveryValidationSet, DeliveryOptimizationResult]:
        validation = self._baseline_service.validate(exposures_by_plan_id)
        return validation, self._optimizer.optimize(validation, active_plan_id)

    def optimize_scenario(
        self,
        scenario: DeliveryScenario,
        exposures_by_plan_id: Mapping[str, RouteExposureResult],
        active_plan_id: str | None = None,
    ) -> tuple[DeliveryValidationSet, DeliveryOptimizationResult]:
        """Validate provider-routed fixture geometry before deterministic ranking."""
        validation = self._baseline_service.validate_scenario(scenario, exposures_by_plan_id)
        return validation, self._optimizer.optimize(validation, active_plan_id)

    def load_scenario(self) -> DeliveryScenario:
        """Expose the validated fixture to the application-service orchestration layer."""
        return self._baseline_service.load_scenario()

    def load_thermal_snapshot(self, snapshot_id: str) -> ThermalSnapshot:
        """Expose fixture snapshots for deterministic application-service fallback."""
        return self._baseline_service.load_thermal_snapshot(snapshot_id)

    @property
    def configuration_version(self) -> str:
        """Return the version carried by every optimizer result."""
        return self._optimizer.configuration_version

    def generate_and_optimize(
        self,
        snapshot: ThermalSnapshot,
        active_plan_id: str | None = None,
    ) -> tuple[DeliveryValidationSet, DeliveryOptimizationResult]:
        """Route, score, and validate new orders before admitting them to HF-07.

        Provider-backed routing and HF-05/HF-06 validation remain outside the
        optimizer; only HF-06-eligible generated plans join its candidate set.
        """
        if self._candidate_generator is None or self._exposure_engine is None:
            raise RuntimeError("provider-backed candidate generation is not configured")
        scenario = self._baseline_service.load_scenario()
        generated_plans = self._candidate_generator.generate(scenario)
        expanded_scenario = self._with_generated_plans(scenario, generated_plans)
        exposures = {
            plan.id: self._exposure_engine.score_route(plan.route, snapshot)
            for plan in expanded_scenario.candidate_plans
        }
        validation = self._baseline_service.validate_scenario(expanded_scenario, exposures)
        generated_ids = {plan.id for plan in generated_plans}
        eligible_generated_ids = tuple(
            plan.plan_id
            for plan in validation.plans
            if plan.plan_id in generated_ids and plan.eligible
        )
        admitted_ids = [validation.baseline_plan_id, *eligible_generated_ids]
        for plan in scenario.candidate_plans:
            if plan.id != validation.baseline_plan_id and len(admitted_ids) < 3:
                admitted_ids.append(plan.id)
        return validation, self._optimizer.optimize(
            validation,
            active_plan_id,
            candidate_plan_ids=tuple(admitted_ids),
        )

    @staticmethod
    def _with_generated_plans(
        scenario: DeliveryScenario,
        generated_plans: tuple[DeliveryPlan, ...],
    ) -> DeliveryScenario:
        return scenario.model_copy(
            update={"candidate_plans": (*scenario.candidate_plans, *generated_plans)}
        )
