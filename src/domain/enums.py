"""String enums shared by HeatFlow domain contracts."""

from __future__ import annotations

from enum import StrEnum


class DataFreshness(StrEnum):
    LIVE = "live"
    CACHED = "cached"
    SIMULATED = "simulated"


class RouteMode(StrEnum):
    DELIVERY = "delivery"
    PEDESTRIAN = "pedestrian"


class DecisionMode(StrEnum):
    DELIVERY = "delivery"
    PEDESTRIAN = "pedestrian"
    CONSTRUCTION_DEMO = "construction_demo"


class JourneyPreference(StrEnum):
    BALANCED = "balanced"
    COOLER = "cooler"
    FASTER = "faster"


class Priority(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class IndoorOutdoor(StrEnum):
    INDOOR = "indoor"
    OUTDOOR = "outdoor"


class ActionType(StrEnum):
    KEEP_CURRENT_PLAN = "KEEP_CURRENT_PLAN"
    NO_ACTION = "NO_ACTION"
    SELECT_ALTERNATIVE_ROUTE = "SELECT_ALTERNATIVE_ROUTE"
    REORDER_DELIVERIES = "REORDER_DELIVERIES"
    REPLAN_DELIVERIES = "REPLAN_DELIVERIES"
    REPLAN_PEDESTRIAN_ROUTE = "REPLAN_PEDESTRIAN_ROUTE"
    REQUEST_NEW_THERMAL_DATA = "REQUEST_NEW_THERMAL_DATA"
    RESCHEDULE_CONSTRUCTION_DEMO = "RESCHEDULE_CONSTRUCTION_DEMO"
