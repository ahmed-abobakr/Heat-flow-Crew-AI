from __future__ import annotations

import logging

import pytest
from pydantic import ValidationError

from src.config import SecretRedactionFilter, Settings, _policy_defaults, configure_logging


def settings_with(**overrides: object) -> Settings:
    defaults = _policy_defaults()
    defaults.update(overrides)
    return Settings(**defaults)


def test_defaults_are_offline_safe_without_credentials() -> None:
    settings = settings_with()
    assert settings.resolved_thermal_data_mode == "demo"
    assert settings.using_demo_fallback is True
    assert settings.fortyguard_api_key is None


def test_thermal_reference_ranges_are_retained_from_the_approved_policy() -> None:
    settings = settings_with()
    apparent_temperature = settings.thermal_risk.reference_ranges["apparent_temperature_c"]

    assert apparent_temperature.lower == 31.0
    assert apparent_temperature.upper == 48.0


def test_secret_values_are_redacted_in_settings_representation() -> None:
    settings = settings_with(fortyguard_api_key="not-for-logs")
    assert "not-for-logs" not in repr(settings)
    assert "**********" in repr(settings)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("cache_ttl_seconds", 0),
        ("route_alternative_count", 7),
        ("thermal_risk", {"spatial_match_tolerance_km": 0}),
    ],
)
def test_invalid_runtime_limits_are_rejected(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        settings_with(**{field: value})


def test_live_thermal_mode_requires_a_key() -> None:
    with pytest.raises(ValidationError, match="FORTYGUARD_API_KEY"):
        settings_with(thermal_data_mode="live")


def test_live_thermal_mode_requires_an_endpoint() -> None:
    with pytest.raises(ValidationError, match="FORTYGUARD_BASE_URL"):
        settings_with(thermal_data_mode="live", fortyguard_api_key="configured-key")


@pytest.mark.parametrize("url", ["http://fortyguard.example", "not-a-url"])
def test_fortyguard_endpoint_must_be_an_absolute_https_url(url: str) -> None:
    with pytest.raises(ValidationError, match="absolute HTTPS URL"):
        settings_with(fortyguard_base_url=url)


def test_live_thermal_mode_requires_an_approved_integration_contract() -> None:
    with pytest.raises(ValidationError, match="FORTYGUARD_INTEGRATION_ENABLED"):
        settings_with(
            thermal_data_mode="live",
            fortyguard_api_key="configured-key",
            fortyguard_base_url="https://fortyguard.example/thermal",
        )


def test_nested_environment_override_updates_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DELIVERY__MAX_DELIVERY_EXTRA_TRAVEL_MINUTES", "10")
    settings = Settings(_env_file=None)
    assert settings.delivery.max_delivery_extra_travel_minutes == 10


@pytest.mark.parametrize(
    ("section", "field", "invalid_weights"),
    [
        ("delivery", "cost_weights", {"time": -0.1, "exposure": 1.1}),
        (
            "delivery",
            "cost_weights",
            {
                "travel_time": 0,
                "thermal_exposure": 0,
                "delivery_delay": 0,
                "distance": 0,
                "priority_penalty": 0,
            },
        ),
        (
            "pedestrian",
            "profiles",
            {"balanced": {"walking_time": 0, "thermal_exposure": 0, "distance": 0}},
        ),
        ("pedestrian", "profiles", {"balanced": {"time": -0.1, "exposure": 1.1}}),
        (
            "construction",
            "cost_weights",
            {
                "outdoor_task_exposure": 0,
                "priority_penalty": 0,
                "schedule_shift_penalty": 0,
            },
        ),
        (
            "construction",
            "cost_weights",
            {"outdoor_task_exposure": -0.1, "priority_penalty": 1.5, "schedule_shift_penalty": 0.2},
        ),
    ],
)
def test_invalid_policy_weights_are_rejected(
    section: str, field: str, invalid_weights: dict[str, object]
) -> None:
    defaults = _policy_defaults()
    defaults[section][field] = invalid_weights
    with pytest.raises(ValidationError):
        Settings(**defaults)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("spatial_match_tolerance_km",), float("nan")),
        (("temporal_match_tolerance_minutes",), float("inf")),
        (("reference_ranges", "temperature_c", "upper"), float("nan")),
        (("component_weights", "temperature_c"), float("inf")),
    ],
)
def test_non_finite_thermal_risk_configuration_is_rejected(
    path: tuple[str, ...], value: float
) -> None:
    defaults = _policy_defaults()
    target: object = defaults["thermal_risk"]
    for key in path[:-1]:
        target = target[key]  # type: ignore[index]
    target[path[-1]] = value  # type: ignore[index]

    with pytest.raises(ValidationError):
        Settings(**defaults)


def test_logging_redacts_secrets_on_each_root_handler() -> None:
    settings = settings_with(fortyguard_api_key="must-not-appear")
    configure_logging(settings)
    handlers = logging.getLogger().handlers
    assert handlers
    for handler in handlers:
        assert any(isinstance(item, SecretRedactionFilter) for item in handler.filters)
        record = logging.LogRecord(
            name="heatflow.child",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="credential=must-not-appear",
            args=(),
            exc_info=None,
        )
        assert handler.filter(record)
        assert record.getMessage() == "credential=[REDACTED]"
