"""Safe, typed provider results for application-service event mapping."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Generic, TypeVar


class ProviderOutcome(StrEnum):
    LIVE = "live"
    CACHED = "cached"
    FALLBACK_CACHED = "fallback_cached"
    FALLBACK_SIMULATED = "fallback_simulated"
    DEMO = "demo"
    FAILED = "failed"


class ProviderResource(StrEnum):
    THERMAL = "thermal"
    ROUTING = "routing"


@dataclass(frozen=True, slots=True)
class ProviderStatus:
    provider: str
    resource: ProviderResource
    outcome: ProviderOutcome
    summary: str
    attempts: int
    elapsed_ms: int
    fallback_reason: str | None = None

    def __post_init__(self) -> None:
        if not self.provider.strip() or not self.summary.strip():
            raise ValueError("provider and summary must be non-empty")
        if self.attempts < 1 or self.elapsed_ms < 0:
            raise ValueError("attempts must be positive and elapsed_ms must be non-negative")
        if self.outcome in {
            ProviderOutcome.FALLBACK_CACHED,
            ProviderOutcome.FALLBACK_SIMULATED,
            ProviderOutcome.FAILED,
        }:
            if not self.fallback_reason:
                raise ValueError("fallback outcomes require a fallback_reason")


ValueT = TypeVar("ValueT")


@dataclass(frozen=True, slots=True)
class ProviderResult(Generic[ValueT]):
    value: ValueT
    status: ProviderStatus


class ProviderError(RuntimeError):
    """Safe provider-boundary error; never include vendor bodies or credentials."""

    def __init__(self, reason: str, status: ProviderStatus | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status
