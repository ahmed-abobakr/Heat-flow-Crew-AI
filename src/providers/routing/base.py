"""Vendor-neutral routing-provider contract."""

from __future__ import annotations

from typing import Protocol

from src.domain.enums import RouteMode
from src.domain.models import Coordinate, RoutePlan
from src.providers.status import ProviderResult


class RoutingProvider(Protocol):
    async def get_routes(
        self,
        origin: Coordinate,
        destination: Coordinate,
        mode: RouteMode,
        alternatives: int,
        waypoints: list[Coordinate] | None = None,
    ) -> ProviderResult[list[RoutePlan]]: ...
