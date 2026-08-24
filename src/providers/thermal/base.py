"""Vendor-neutral thermal-provider contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict, model_validator

from src.domain.models import Coordinate, ThermalSnapshot, TimeInterval
from src.providers.status import ProviderResult


class GeoArea(BaseModel):
    """Validated geographic bounds for heatmap requests."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    south_west: Coordinate
    north_east: Coordinate

    @model_validator(mode="after")
    def validate_bounds(self) -> GeoArea:
        if self.south_west.latitude > self.north_east.latitude:
            raise ValueError("south_west latitude must not exceed north_east latitude")
        if self.south_west.longitude > self.north_east.longitude:
            raise ValueError("south_west longitude must not exceed north_east longitude")
        return self


class ThermalProvider(Protocol):
    async def get_conditions(
        self, coordinates: list[Coordinate], interval: TimeInterval
    ) -> ProviderResult[ThermalSnapshot]: ...

    async def get_heatmap(self, area: GeoArea, at: datetime) -> ProviderResult[ThermalSnapshot]: ...
