"""Repository-backed entry point for deterministic HF-06 baseline validation."""

from __future__ import annotations

from collections.abc import Mapping

from src.domain.models import DeliveryScenario, ThermalSnapshot
from src.domain.scenario_repository import ScenarioRepository
from src.engines.delivery_constraints import DeliveryConstraintValidator, DeliveryValidationSet
from src.engines.models import RouteExposureResult


class DeliveryBaselineService:
    """Load the approved delivery fixture before passing it to the pure validator."""

    def __init__(
        self,
        repository: ScenarioRepository,
        validator: DeliveryConstraintValidator,
    ) -> None:
        self._repository = repository
        self._validator = validator

    def validate(
        self, exposures_by_plan_id: Mapping[str, RouteExposureResult]
    ) -> DeliveryValidationSet:
        return self.validate_scenario(self.load_scenario(), exposures_by_plan_id)

    def load_scenario(self) -> DeliveryScenario:
        """Load the approved scenario for orchestration outside the pure validator."""
        return self._repository.load_delivery_scenario()

    def load_thermal_snapshot(self, snapshot_id: str) -> ThermalSnapshot:
        """Load a validated deterministic thermal fallback for the delivery scenario."""
        return self._repository.load_thermal_snapshot(snapshot_id)

    def validate_scenario(
        self,
        scenario: DeliveryScenario,
        exposures_by_plan_id: Mapping[str, RouteExposureResult],
    ) -> DeliveryValidationSet:
        """Validate a repository scenario or provider-routed candidate extension."""
        return self._validator.evaluate(scenario, exposures_by_plan_id)
