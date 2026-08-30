"""Validated, secret-safe runtime configuration for the HeatFlow MVP."""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from math import isfinite
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
POLICY_CONFIG_PATH = PROJECT_ROOT / "data" / "mvp_policy_config.json"


def _validate_weight_mapping(value: dict[str, float], label: str) -> dict[str, float]:
    if (
        not value
        or any(not isfinite(weight) or weight < 0 for weight in value.values())
        or sum(value.values()) <= 0
    ):
        raise ValueError(f"{label} must contain finite, non-negative values with a positive total")
    return value


class ThermalReferenceRangeSettings(BaseModel):
    lower: float
    upper: float

    @model_validator(mode="after")
    def validate_bounds(self) -> ThermalReferenceRangeSettings:
        if not isfinite(self.lower) or not isfinite(self.upper) or self.lower >= self.upper:
            raise ValueError(
                "reference range bounds must be finite and lower must be less than upper"
            )
        return self


class ThermalRiskSettings(BaseModel):
    high_heat_risk_threshold: float = Field(ge=0, le=1)
    thermal_change_threshold: float = Field(gt=0, le=1)
    spatial_match_tolerance_km: float = Field(gt=0, le=100)
    temporal_match_tolerance_minutes: float = Field(gt=0, le=1440)
    reference_ranges: dict[str, ThermalReferenceRangeSettings]
    component_weights: dict[str, float]

    @field_validator("reference_ranges")
    @classmethod
    def validate_reference_ranges(
        cls, value: dict[str, ThermalReferenceRangeSettings]
    ) -> dict[str, ThermalReferenceRangeSettings]:
        if not value:
            raise ValueError("reference_ranges must contain at least one thermal component")
        return value

    @field_validator("component_weights")
    @classmethod
    def validate_weights(cls, value: dict[str, float]) -> dict[str, float]:
        return _validate_weight_mapping(value, "component_weights")


class DeliveryPolicySettings(BaseModel):
    max_delivery_delay_minutes: int = Field(ge=0)
    max_delivery_extra_travel_minutes: int = Field(ge=0)
    max_delivery_detour_percent: float = Field(ge=0, le=100)
    material_improvement_percent: float = Field(ge=0, le=100)
    cost_weights: dict[str, float]

    @field_validator("cost_weights")
    @classmethod
    def validate_cost_weights(cls, value: dict[str, float]) -> dict[str, float]:
        return _validate_weight_mapping(value, "cost_weights")


class PedestrianPolicySettings(BaseModel):
    max_detour_percent: float = Field(ge=0, le=100)
    material_improvement_percent: float = Field(ge=0, le=100)
    profiles: dict[str, dict[str, float]]

    @field_validator("profiles")
    @classmethod
    def validate_profiles(cls, value: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
        if not value:
            raise ValueError("profiles must contain at least one preference profile")
        for profile_name, weights in value.items():
            _validate_weight_mapping(weights, f"profiles.{profile_name}")
        return value


class ConstructionPolicySettings(BaseModel):
    material_improvement_percent: float = Field(ge=0, le=100)
    cost_weights: dict[str, float]

    @field_validator("cost_weights")
    @classmethod
    def validate_cost_weights(cls, value: dict[str, float]) -> dict[str, float]:
        return _validate_weight_mapping(value, "cost_weights")


class ProviderTimeoutSettings(BaseModel):
    thermal_timeout_seconds: int = Field(gt=0, le=60)
    routing_timeout_seconds: int = Field(gt=0, le=60)
    llm_timeout_seconds: int = Field(gt=0, le=60)


def _policy_defaults() -> dict[str, object]:
    """Read the HF-01 approved, versioned defaults without exposing credentials."""
    try:
        with POLICY_CONFIG_PATH.open(encoding="utf-8") as policy_file:
            return json.load(policy_file)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            f"Cannot load approved policy configuration: {POLICY_CONFIG_PATH}"
        ) from exc


def _policy_section(name: str) -> object:
    return _policy_defaults()[name]


class Settings(BaseSettings):
    """Environment settings; nested policy values may use `DELIVERY__...` overrides."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        nested_model_default_partial_update=True,
        extra="ignore",
    )

    demo_mode: bool = True
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    thermal_data_mode: Literal["auto", "demo", "live"] = "auto"
    routing_provider: Literal["demo", "external"] = "demo"
    configuration_version: str = "1.1.0"
    timezone: str = "Africa/Cairo"
    cache_ttl_seconds: int = Field(default=300, gt=0, le=86_400)
    route_alternative_count: int = Field(default=3, ge=1, le=6)

    fortyguard_api_key: SecretStr | None = None
    fortyguard_base_url: str | None = Field(default=None, max_length=500)
    fortyguard_integration_enabled: bool = False
    routing_api_key: SecretStr | None = None
    llm_enabled: bool = False
    llm_model: str | None = Field(default=None, max_length=200)
    llm_api_key: SecretStr | None = None
    llm_base_url: str | None = Field(default=None, max_length=500)

    thermal_risk: ThermalRiskSettings = ThermalRiskSettings(**_policy_section("thermal_risk"))
    delivery: DeliveryPolicySettings = DeliveryPolicySettings(**_policy_section("delivery"))
    pedestrian: PedestrianPolicySettings = PedestrianPolicySettings(**_policy_section("pedestrian"))
    construction: ConstructionPolicySettings = ConstructionPolicySettings(
        **_policy_section("construction")
    )
    providers: ProviderTimeoutSettings = ProviderTimeoutSettings(**_policy_section("providers"))

    @model_validator(mode="after")
    def validate_live_configuration(self) -> Settings:
        if self.thermal_data_mode == "live" and not self.fortyguard_api_key:
            raise ValueError("THERMAL_DATA_MODE=live requires FORTYGUARD_API_KEY")
        if self.thermal_data_mode == "live" and not self.fortyguard_base_url:
            raise ValueError("THERMAL_DATA_MODE=live requires FORTYGUARD_BASE_URL")
        if self.thermal_data_mode == "live" and not self.fortyguard_integration_enabled:
            raise ValueError("THERMAL_DATA_MODE=live requires FORTYGUARD_INTEGRATION_ENABLED=true")
        if self.routing_provider == "external" and not self.routing_api_key:
            raise ValueError("ROUTING_PROVIDER=external requires ROUTING_API_KEY")
        if self.llm_enabled and (not self.llm_api_key or not self.llm_model):
            raise ValueError("LLM_ENABLED=true requires LLM_API_KEY and LLM_MODEL")
        return self

    @property
    def resolved_thermal_data_mode(self) -> Literal["demo", "live"]:
        """Auto mode uses live data only with credentials, HTTPS endpoint, and approved mapping."""
        if self.thermal_data_mode == "live":
            return "live"
        if (
            self.thermal_data_mode == "auto"
            and self.fortyguard_api_key
            and self.fortyguard_base_url
            and self.fortyguard_integration_enabled
            and not self.demo_mode
        ):
            return "live"
        return "demo"

    @property
    def using_demo_fallback(self) -> bool:
        return self.demo_mode or self.resolved_thermal_data_mode == "demo"

    @field_validator("fortyguard_base_url")
    @classmethod
    def validate_fortyguard_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return value
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("FORTYGUARD_BASE_URL must be an absolute HTTPS URL")
        return value


@lru_cache
def get_settings() -> Settings:
    """Return cached startup settings; never log or serialize this object."""
    return Settings()


class SecretRedactionFilter(logging.Filter):
    """Avoid accidental secret values in plain-text log messages."""

    def __init__(self, secrets: tuple[str, ...]) -> None:
        super().__init__()
        self.secrets = tuple(secret for secret in secrets if secret)

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for secret in self.secrets:
            message = message.replace(secret, "[REDACTED]")
        record.msg, record.args = message, ()
        return True


def configure_logging(settings: Settings) -> None:
    """Configure application logging without printing settings or credentials."""
    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        force=True,
    )
    secrets = tuple(
        item.get_secret_value()
        for item in (settings.fortyguard_api_key, settings.routing_api_key, settings.llm_api_key)
        if item is not None
    )
    for handler in logging.getLogger().handlers:
        handler.addFilter(SecretRedactionFilter(secrets))
