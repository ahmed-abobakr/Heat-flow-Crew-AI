# HeatFlow AI — MVP Contract

**Contract version:** 1.1.0
**Policy configuration version:** 1.1.0
**Scenario manifest:** `data/scenario_manifest.json`  
**Status:** Approved and frozen (HF-01)  
**Prepared date:** 2026-08-22  
**Approval date:** 2026-08-23

## Product objective

HeatFlow AI compares operational alternatives using deterministic, modeled relative thermal exposure alongside time, distance, delays, and configured constraints. It uses thermal intelligence to recommend an authorized operational action, then can re-evaluate that action after a material thermal change.

The MVP has two functional modes:

1. Delivery Fleet: one driver, fixed depot, 4–6 stops, baseline and heat-aware alternatives.
2. Pedestrian / CoolRoute: one fixed journey with three walking alternatives and fixed preferences.

Construction is a fixed-data demonstration only. It exists to show that the shared heat-aware decision architecture can apply to outdoor schedules.

## Scope freeze

### Included

- Deterministic thermal risk and duration-weighted exposure calculation.
- Delivery and pedestrian route comparisons with fixed demo scenarios.
- Validated candidate selection, no-action outcomes, and material-change replanning.
- FortyGuard-ready thermal provider interface with simulated/cached fallback data.
- Routing-provider interface with stored demo route fallback.
- CrewAI structured decision adapter with deterministic fallback policy.
- Gradio presentation of KPIs, source/freshness, decisions, and limitations.

### Excluded from the four-day MVP

- Multi-driver fleet management, live GPS, turn-by-turn navigation, mobile applications, customer orders, payroll, billing, or ERP integration.
- Databases, authentication, multi-tenant SaaS, queues, microservices, Kubernetes, Redis, Celery, or Kafka.
- Medical advice, heat-illness prediction, personal health profiles, or claims of guaranteed safety.
- Live construction-management, worker, attendance, task-dependency, or Primavera integrations.

## Architecture commitments

- Providers retrieve/normalize data; they do not rank plans.
- Python engines calculate thermal risk, route exposure, constraints, and cost deterministically.
- CrewAI may select among supplied validated alternatives but cannot calculate, override constraints, or mutate state.
- Pydantic/schema validation and the policy layer authorize all actions before they are applied.
- The application must run from repository fixture data when all live providers are unavailable.
- Every thermal result is labelled with source, observation time, retrieval time, and freshness.

## Approved policy inputs

The binding numerical values are stored in `data/mvp_policy_config.json`. These are configuration, not UI constants or LLM prompt instructions.

| Area | Approved rule |
|---|---|
| Delivery | A candidate must meet every delivery window, have no critical-priority violation, add no more than 12 travel minutes, and detour no more than 20%. |
| Delivery replan | Replace the active plan only when an eligible alternative improves the configured objective by at least 8%. |
| Pedestrian | A candidate may not exceed a 35% walking-distance detour from the fastest route. |
| Pedestrian replan | Replace the active route only when an eligible alternative improves the configured objective by at least 6%. |
| High heat | A segment counts toward high-heat minutes at normalized thermal risk `>= 0.70`. |
| Material thermal change | Re-evaluation is requested only when a route-relevant normalized-risk change is `>= 0.15`. |
| Thermal matching | Segment midpoint matching permits samples within 2.0 km and 30 minutes; the nearest deterministic spatial/time sample wins. |
| Preferences | `Cooler` gives exposure greater influence than `Faster`; `Faster` gives time greater influence than `Cooler`; `Balanced` remains between them. |

## Fixed scenarios and approved expectations

| Outcome ID | Scenario | Snapshot | Input | Expected selected ID | Expected action | Expected KPI direction | Constraint expectation |
|---|---|---|---|---|---|---|---|
| `delivery_initial` | `delivery_cairo_morning` | `delivery_thermal_initial` | Default delivery run | `delivery_plan_cooler` | `REPLAN_DELIVERIES` | exposure `decrease`; travel time/distance `increase within limit`; delivery delay `unchanged` | valid |
| `delivery_after_change` | `delivery_cairo_morning` | `delivery_thermal_changed` | Current plan: `delivery_plan_cooler` | `delivery_plan_replanned` | `REPLAN_DELIVERIES` | exposure `decrease`; delivery delay `unchanged` | valid |
| `delivery_no_improvement` | `delivery_cairo_morning` | `delivery_thermal_minor_change` | Current plan: `delivery_plan_replanned` | `delivery_plan_replanned` | `KEEP_CURRENT_PLAN` | exposure `no action` | valid |
| `pedestrian_balanced` | `pedestrian_cairo_walk` | `pedestrian_thermal_initial` | `Balanced` | `walk_route_balanced` | `SELECT_ALTERNATIVE_ROUTE` | exposure `decrease`; walking time `increase within limit` | valid |
| `pedestrian_cooler` | `pedestrian_cairo_walk` | `pedestrian_thermal_initial` | `Cooler` | `walk_route_coolest` | `SELECT_ALTERNATIVE_ROUTE` | exposure `decrease` | valid |
| `pedestrian_faster` | `pedestrian_cairo_walk` | `pedestrian_thermal_initial` | `Faster` | `walk_route_fastest` | `SELECT_ALTERNATIVE_ROUTE` | walking time `decrease` | valid |
| `pedestrian_after_change` | `pedestrian_cairo_walk` | `pedestrian_thermal_changed` | `Balanced`, current: `walk_route_balanced` | `walk_route_coolest` | `REPLAN_PEDESTRIAN_ROUTE` | exposure `decrease` | valid |
| `construction_demo` | `construction_site_a` | `construction_thermal_forecast` | Fixed Site A schedule | `construction_schedule_optimized` | `RESCHEDULE_CONSTRUCTION_DEMO` | outdoor high-exposure conflicts `decrease` | valid |

These expected results are the binding scenario contract. They are not LLM answers; engines and policy validation must calculate/verify them from fixtures and configuration.

## Data and reproducibility rules

- All data in `data/` is simulated and safe to commit.
- All timestamps are UTC ISO-8601 with `Z`; `Africa/Cairo` is the presentation time zone.
- The geographic boundary for all route, stop, and thermal coordinates is declared in `scenario_manifest.json.geographic_bounds`.
- All scenario/route/plan/stop/task/snapshot IDs are stable, unique, lowercase `snake_case` values.
- Every fixture is listed in `data/scenario_manifest.json` and must load without network access or credentials.
- Fixture changes require a new scenario/configuration version, updated expected outcomes, and passing offline tests.

## Canonical policy configuration paths

The approved concepts in the HF-01 specification are represented by these versioned JSON paths: `thermal_risk.high_heat_risk_threshold`, `thermal_risk.thermal_change_threshold`, `thermal_risk.spatial_match_tolerance_km`, `thermal_risk.temporal_match_tolerance_minutes`, `thermal_risk.component_weights`, `delivery.max_delivery_delay_minutes`, `delivery.max_delivery_extra_travel_minutes`, `delivery.max_delivery_detour_percent`, `delivery.material_improvement_percent`, `delivery.cost_weights`, `pedestrian.max_detour_percent`, `pedestrian.material_improvement_percent`, `pedestrian.profiles`, and `providers.{thermal,routing,llm}_timeout_seconds`. These paths are the configuration contract for HF-02 onward; they must not be duplicated as UI or prompt constants.

## Thermal normalization strategy

Each thermal component is normalized against the fixed, versioned lower and upper reference range in `thermal_risk.reference_ranges`; component scores are then combined with `thermal_risk.component_weights`. Thermal components are never normalized against the candidate set. Candidate-set normalization is used only when comparing already-calculated route-level metrics (duration, distance, and modeled thermal exposure) for the pedestrian preference score. This separation keeps thermal risk stable when candidates are added or removed.

## Assumptions and owners

| Assumption | Owner | Decision / control |
|---|---|---|
| All HF-01 fixtures are simulated, offline-safe Cairo demonstrations. | Technical Lead | `data_kind: simulated`; no live-provider dependency is required. |
| `Africa/Cairo` is the presentation time zone; persisted fixture timestamps are UTC ISO-8601. | Senior Backend | Enforced by fixture validation. |
| One driver and one fixed depot serve the five approved delivery stops. | Business Owner | Candidate plans must include every stop exactly once and satisfy approved time windows. |
| Delivery itineraries include any required pre-departure or waiting time; every recorded arrival falls within its approved time window. | Senior Backend | Fixture timestamps and offline tests enforce the window and service sequence. |
| Initial thresholds and weights are approved configuration values, even if later tuning is needed. | Business Owner | Controlled version change to `mvp_policy_config.json` and this contract. |
| Construction remains a fixed-data demonstration and excludes worker, payroll, attendance, dependency, and integration data. | Product Manager | Enforced by fixture validation and scope freeze. |

## Approved terminology

Use: “modeled thermal exposure,” “relative thermal risk,” “simulated thermal data,” “cached thermal data,” “material thermal change,” and “validated alternative.”

Do not use: “safe route,” “prevents heat stroke,” “reduces health risk by X%,” “real-time” for cached/simulated data, or claims that an LLM calculated thermal metrics.

The exact user-facing strings are in `docs/approved-ui-copy.md`.

## Approval record

| Approval | Role | Name | Status | Date/time | Notes |
|---|---|---|---|---|---|
| Scope and copy | Product Manager | Ahmed | Approved | 2026-08-23T13:00:00+03:00 | Scope and approved UI copy accepted |
| Constraints, weights, and scenarios | Business Owner | Ahmed | Approved | 2026-08-23T13:05:00+03:00 | Policy configuration v1.0.0 and scenario outcomes accepted |
| HF-05 spatial/time matching policy | Business Owner / Technical Lead | Ahmed | Approved | 2026-08-24T10:48:52+03:00 | Policy configuration v1.1.0 adds 2.0 km / 30-minute deterministic segment matching. |
| Data contract and reproducibility | Technical Lead | Ahmed | Approved | 2026-08-23T13:10:00+03:00 | Offline fixture contract accepted |
| Fixture test plan | Senior QA Developer | Ahmed | Approved | 2026-08-23T13:15:00+03:00 | Local-only validation evidence accepted |
