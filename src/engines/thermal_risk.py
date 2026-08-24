"""Pure relative thermal-risk calculation."""

from __future__ import annotations

from math import isfinite

from src.config import ThermalRiskSettings
from src.domain.models import ThermalCondition, ThermalSnapshot
from src.engines.models import ThermalRiskBreakdown

_MEASURES = (
    "temperature_c",
    "apparent_temperature_c",
    "heat_index_c",
    "wet_bulb_temperature_c",
)


class ThermalRiskEngine:
    def __init__(self, settings: ThermalRiskSettings, configuration_version: str) -> None:
        self._settings = settings
        self._configuration_version = configuration_version

    def score_condition(
        self, condition: ThermalCondition, snapshot: ThermalSnapshot
    ) -> ThermalRiskBreakdown:
        components: dict[str, float] = {}
        weights: dict[str, float] = {}
        for name in _MEASURES:
            value = getattr(condition, name)
            reference = self._settings.reference_ranges.get(name)
            weight = self._settings.component_weights.get(name, 0.0)
            if value is not None and reference is not None and weight > 0:
                if not isfinite(value):
                    raise ValueError("thermal measure must be finite")
                normalized = (value - reference.lower) / (reference.upper - reference.lower)
                components[name] = min(1.0, max(0.0, normalized))
                weights[name] = weight
        total_weight = sum(weights.values())
        if total_weight <= 0:
            raise ValueError("insufficient supported thermal data")
        active_weights = {name: value / total_weight for name, value in weights.items()}
        return ThermalRiskBreakdown(
            normalized_risk=sum(components[name] * active_weights[name] for name in components),
            component_scores=components,
            active_weights=active_weights,
            snapshot_id=snapshot.id,
            condition_coordinate=condition.coordinate,
            condition_timestamp=condition.timestamp,
            source=snapshot.source,
            freshness=snapshot.freshness,
            observation_time=snapshot.observation_time,
            retrieved_at=snapshot.retrieved_at,
            configuration_version=self._configuration_version,
        )
