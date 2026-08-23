"""Safe exceptions for domain and repository validation failures."""

from __future__ import annotations


class DomainValidationError(ValueError):
    """Raised when a project-level domain validation rule is violated."""


class ScenarioLoadError(DomainValidationError):
    """Raised when a static scenario fixture cannot be read."""


class ScenarioValidationError(DomainValidationError):
    """Raised when a static scenario fixture fails typed or relationship validation."""
