"""Typed tool adapter for thermal-change summaries.

Thin, deterministic adapter over application capabilities for the Heat
Intelligence Analyst role (ADR-008). It receives already-calculated thermal
summaries and repackages them as a typed, validated output. It never computes
exposure, invents thermal data, or touches application state.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from src.engines.models import RouteExposureResult
from src.providers.thermal.base import ThermalSnapshot  # noqa: F401  (re-export for callers)
from src.services.delivery_service import MaterialThermalChange


class ThermalChangeSummary(BaseModel):
    """Structured, deterministic thermal-change context for an agent."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    previous_snapshot_id: str | None = None
    current_snapshot_id: str
    requires_replan: bool
    maximum_absolute_risk_delta: float | None = Field(default=None, ge=0, le=1)
    affected_segment_ids: tuple[str, ...] = ()
    status: str = "no_change"


def _from_material_change(change: MaterialThermalChange) -> ThermalChangeSummary:
    return ThermalChangeSummary(
        previous_snapshot_id=change.previous_snapshot_id,
        current_snapshot_id=change.current_snapshot_id,
        requires_replan=change.requires_replan,
        maximum_absolute_risk_delta=change.maximum_absolute_risk_delta,
        affected_segment_ids=change.affected_segment_ids,
        status=change.status.value,
    )


def _from_exposure_summary(
    current_snapshot_id: str,
    exposure: RouteExposureResult,
    previous_snapshot_id: str | None = None,
) -> ThermalChangeSummary:
    return ThermalChangeSummary(
        previous_snapshot_id=previous_snapshot_id,
        current_snapshot_id=current_snapshot_id,
        requires_replan=False,
        maximum_absolute_risk_delta=None,
        affected_segment_ids=tuple(segment.segment_id for segment in exposure.segments),
        status="scored",
    )


class ThermalChangeSummaryTool:
    """Repackage a deterministic thermal summary into validated structured output."""

    def run(self, change: MaterialThermalChange) -> ThermalChangeSummary:
        return _from_material_change(change)

    def run_from_exposure(
        self,
        current_snapshot_id: str,
        exposure: RouteExposureResult,
        previous_snapshot_id: str | None = None,
    ) -> ThermalChangeSummary:
        return _from_exposure_summary(current_snapshot_id, exposure, previous_snapshot_id)
