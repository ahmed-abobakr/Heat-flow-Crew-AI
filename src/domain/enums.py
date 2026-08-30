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


class PolicyReasonCode(StrEnum):
    """Stable, ordered rejection reasons from the action policy validator."""

    UNKNOWN_ACTION = "unknown_action"
    ACTION_NOT_ALLOWED_FOR_MODE = "action_not_allowed_for_mode"
    STALE_SNAPSHOT = "stale_snapshot"
    UNKNOWN_OPTION = "unknown_option"
    OPTION_NOT_CONSIDERED = "option_not_considered"
    CONSTRAINT_FAILURE = "constraint_failure"
    BELOW_MATERIAL_IMPROVEMENT = "below_material_improvement"
    MISSING_SELECTION = "missing_selection"
