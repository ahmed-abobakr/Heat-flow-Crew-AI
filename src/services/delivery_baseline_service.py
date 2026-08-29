"""Repository-backed entry point for deterministic HF-06 baseline validation."""

from __future__ import annotations

from collections.abc import Mapping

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
        scenario = self._repository.load_delivery_scenario()
        return self._validator.evaluate(scenario, exposures_by_plan_id)
