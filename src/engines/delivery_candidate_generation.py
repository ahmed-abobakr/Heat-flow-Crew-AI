"""Provider-backed, bounded delivery-order candidate generation.

This module deliberately proposes stop orders but never invents route geometry.
Each proposed order is sent to a routing provider, and its returned ``DeliveryPlan``
is subsequently scored and validated by the application service before HF-07 sees it.
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import islice, permutations
from typing import Protocol

from src.domain.models import DeliveryPlan, DeliveryScenario


class DeliveryRouteProvider(Protocol):
    """Boundary for a routing implementation that owns route geometry and timing."""

    def route_delivery_order(
        self,
        scenario: DeliveryScenario,
        ordered_stop_ids: tuple[str, ...],
        plan_id: str,
    ) -> DeliveryPlan:
        """Return a route-backed delivery plan for exactly the supplied stop order."""


class RoutedDeliveryCandidateGenerator:
    """Request a small deterministic set of new stop orders from a route provider."""

    def __init__(
        self,
        route_provider: DeliveryRouteProvider,
        *,
        max_candidates: int = 2,
        max_route_requests: int = 12,
    ) -> None:
        if max_candidates < 1 or max_route_requests < max_candidates:
            raise ValueError("candidate and route-request limits must be positive and compatible")
        self._route_provider = route_provider
        self._max_candidates = max_candidates
        self._max_route_requests = max_route_requests

    def generate(self, scenario: DeliveryScenario) -> tuple[DeliveryPlan, ...]:
        """Route up to ``max_candidates`` new orders; do not construct geometry locally."""
        existing_orders = {plan.ordered_stop_ids for plan in scenario.candidate_plans}
        generated: list[DeliveryPlan] = []
        orders = self._proposed_orders(scenario, existing_orders)
        for request_number, order in enumerate(orders, start=1):
            if request_number > self._max_route_requests or len(generated) >= self._max_candidates:
                break
            plan_id = f"delivery_plan_generated_{len(generated) + 1:02d}"
            plan = self._route_provider.route_delivery_order(scenario, order, plan_id)
            self._validate_provider_plan(plan, plan_id, order)
            generated.append(plan)
        return tuple(generated)

    def _proposed_orders(
        self,
        scenario: DeliveryScenario,
        existing_orders: set[tuple[str, ...]],
    ) -> Iterable[tuple[str, ...]]:
        # Lexical permutation order makes the bounded search reproducible. Existing
        # fixture orders are deliberately excluded: this path is for new alternatives.
        return (
            order
            for order in islice(
                permutations(sorted(stop.id for stop in scenario.stops)),
                self._max_route_requests,
            )
            if order not in existing_orders
        )

    @staticmethod
    def _validate_provider_plan(
        plan: DeliveryPlan,
        expected_plan_id: str,
        expected_order: tuple[str, ...],
    ) -> None:
        if plan.id != expected_plan_id:
            raise ValueError("routing provider returned an unexpected delivery plan ID")
        if plan.route.id != plan.id:
            raise ValueError("routing provider route ID must match its delivery plan ID")
        if plan.ordered_stop_ids != expected_order:
            raise ValueError("routing provider returned a delivery plan for a different stop order")
