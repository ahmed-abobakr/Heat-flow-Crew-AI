from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.config import Settings, _policy_defaults
from src.domain.enums import DataFreshness
from src.domain.models import Coordinate, ThermalCondition, ThermalSnapshot
from src.engines.models import ThermalRiskBreakdown
from src.engines.thermal_risk import ThermalRiskEngine

_MEASURES = (
    "temperature_c",
    "apparent_temperature_c",
    "heat_index_c",
    "wet_bulb_temperature_c",
)


def _timestamp(hour: int = 8, minute: int = 0) -> datetime:
    return datetime(2026, 8, 22, hour, minute, tzinfo=UTC)


def _snapshot(condition: ThermalCondition) -> ThermalSnapshot:
    return ThermalSnapshot(
        id="snapshot_01",
        scenario_id="scenario_01",
        source="MockThermalProvider",
        freshness=DataFreshness.SIMULATED,
        observation_time=_timestamp(),
        retrieved_at=_timestamp(),
        affected_candidate_ids=("route_01",),
        conditions=(condition,),
    )


def _condition(**measures: float | None) -> ThermalCondition:
    return ThermalCondition(
        coordinate=Coordinate(latitude=30.0, longitude=31.0),
        timestamp=_timestamp(),
        source="MockThermalProvider",
        freshness=DataFreshness.SIMULATED,
        retrieved_at=_timestamp(),
        **measures,
    )


def _settings() -> Settings:
    return Settings(**_policy_defaults())


def _engine(settings: Settings | None = None) -> ThermalRiskEngine:
    settings = settings or _settings()
    return ThermalRiskEngine(settings.thermal_risk, settings.configuration_version)


def test_risk_is_clamped_and_uses_all_active_components() -> None:
    settings = _settings()
    ranges = settings.thermal_risk.reference_ranges
    weights = settings.thermal_risk.component_weights
    condition = _condition(
        temperature_c=ranges["temperature_c"].lower - 1,
        apparent_temperature_c=ranges["apparent_temperature_c"].upper + 1,
        heat_index_c=ranges["heat_index_c"].lower,
        wet_bulb_temperature_c=ranges["wet_bulb_temperature_c"].upper,
    )

    result = _engine(settings).score_condition(condition, _snapshot(condition))

    assert result.component_scores == {
        "temperature_c": 0.0,
        "apparent_temperature_c": 1.0,
        "heat_index_c": 0.0,
        "wet_bulb_temperature_c": 1.0,
    }
    assert result.normalized_risk == pytest.approx(
        (weights["apparent_temperature_c"] + weights["wet_bulb_temperature_c"])
        / sum(weights.values())
    )
    assert result.snapshot_id == "snapshot_01"
    assert result.condition_coordinate == condition.coordinate
    assert result.condition_timestamp == condition.timestamp
    assert result.configuration_version == settings.configuration_version


def test_risk_renormalizes_weights_over_available_supported_measures() -> None:
    settings = _settings()
    reference = settings.thermal_risk.reference_ranges["temperature_c"]
    condition = _condition(temperature_c=(reference.lower + reference.upper) / 2)

    result = _engine(settings).score_condition(condition, _snapshot(condition))

    assert result.component_scores == {"temperature_c": 0.5}
    assert result.active_weights == {"temperature_c": 1.0}
    assert result.normalized_risk == pytest.approx(0.5)


@pytest.mark.parametrize("measure", _MEASURES)
def test_each_supported_measure_is_bounded_and_monotonic(measure: str) -> None:
    settings = _settings()
    reference = settings.thermal_risk.reference_ranges[measure]
    span = reference.upper - reference.lower
    values = (reference.lower, reference.lower + span / 2, reference.upper)

    scores = []
    for value in values:
        condition = _condition(**{measure: value})
        scores.append(
            _engine(settings).score_condition(condition, _snapshot(condition)).normalized_risk
        )

    assert scores == pytest.approx((0.0, 0.5, 1.0))


def test_risk_rejects_condition_when_no_supported_measure_has_a_weight() -> None:
    defaults = _policy_defaults()
    defaults["thermal_risk"]["component_weights"] = {
        "temperature_c": 0.0,
        "apparent_temperature_c": 1.0,
        "heat_index_c": 0.0,
        "wet_bulb_temperature_c": 0.0,
    }
    settings = Settings(**defaults)
    reference = settings.thermal_risk.reference_ranges["temperature_c"]
    condition = _condition(temperature_c=(reference.lower + reference.upper) / 2)
    engine = _engine(settings)

    with pytest.raises(ValueError, match="insufficient supported thermal data"):
        engine.score_condition(condition, _snapshot(condition))


def test_risk_breakdown_validates_active_weights_sum_to_one() -> None:
    settings = _settings()
    reference = settings.thermal_risk.reference_ranges["temperature_c"]
    condition = _condition(temperature_c=(reference.lower + reference.upper) / 2)
    result = _engine(settings).score_condition(condition, _snapshot(condition))
    payload = result.model_dump()
    payload["active_weights"] = {"temperature_c": 0.9}

    with pytest.raises(ValueError, match="active weights must sum to one"):
        ThermalRiskBreakdown.model_validate(payload)
