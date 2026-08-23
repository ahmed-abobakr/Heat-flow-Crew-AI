# HeatFlow AI

## Business Requirements, User Stories, Technical Decisions & Architecture

**Project Type:** AI Agent / ClimateTech / Heat-Aware Operations
**Primary MVP Use Cases:** Delivery Fleet Optimization + Pedestrian Heat-Aware Routing
**Demo-Only Use Case:** Construction Team Scheduling
**Backend / Core Language:** Python
**UI Framework:** Gradio
**Agent Framework:** CrewAI
**Deployment:** Hugging Face Spaces
**Heat Intelligence Provider:** FortyGuard API

---

# 1. Executive Summary

**HeatFlow AI** is an autonomous heat-aware operations platform that uses hyperlocal temperature intelligence to reduce unnecessary environmental heat exposure while balancing real-world operational constraints such as travel time, route distance, delivery deadlines, and task schedules.

The MVP contains **two fully working use cases**:

1. **Delivery Fleet Mode**
   HeatFlow optimizes delivery routes and delivery sequences based on heat exposure and operational constraints.

2. **Pedestrian / CoolRoute Mode**
   HeatFlow compares walking routes and selects a route that balances walking time and modeled heat exposure.

A third use case will be available as a **demo-only extension**:

3. **Construction Teams Demo**
   A predefined construction schedule demonstrates how the same HeatFlow intelligence could reorganize outdoor and indoor tasks when dangerous heat conditions are expected.

The three use cases are not separate products.

They are applications of one reusable core:

> **Heat Intelligence → Risk Assessment → Optimization → Agent Decision → Action → Monitoring → Replanning**

HeatFlow therefore moves beyond traditional heat alerts.

Instead of telling the user:

> "It will be hot."

the system can decide:

> "Conditions changed enough that the current operational plan is no longer optimal, so the system should change it."

---

# 2. Product Vision

HeatFlow's long-term vision is:

> **Turn hyperlocal temperature intelligence into autonomous operational decisions for people and organizations operating in extreme heat.**

Traditional routing and scheduling systems primarily optimize:

* distance;
* travel time;
* productivity;
* deadlines;
* operational cost.

HeatFlow introduces another important optimization factor:

> **Environmental thermal exposure.**

The same core platform can eventually support:

* logistics fleets;
* pedestrians;
* construction crews;
* municipal workers;
* maintenance teams;
* field technicians;
* public-safety operations.

For the MVP, however, scope is deliberately constrained.

---

# 3. Agreed Product Scope

## 3.1 Fully Implemented MVP

### Mode 1 — Delivery Fleet

A working workflow that:

* receives a fleet delivery scenario;
* understands delivery stops;
* evaluates baseline routes;
* consumes FortyGuard heat intelligence;
* estimates thermal exposure along routes;
* generates alternative routes or delivery sequences;
* evaluates operational trade-offs;
* allows the CrewAI agent system to select an appropriate action;
* automatically replans when meaningful heat changes occur;
* compares baseline and HeatFlow outcomes.

---

### Mode 2 — Pedestrian / CoolRoute

A working workflow that:

* receives an origin;
* receives a destination;
* generates candidate walking routes;
* evaluates the thermal conditions along each route;
* calculates relative modeled heat exposure;
* balances heat exposure against walking time and distance;
* selects the most appropriate route;
* explains why the route was selected;
* can reconsider the route when thermal conditions change.

---

# 4. Demo-Only Scope

## Construction Teams

Construction is included to demonstrate that HeatFlow is a reusable **Heat-Aware Operations Engine**, not only a logistics routing application.

The demo will use predefined:

* construction tasks;
* outdoor vs indoor classification;
* planned task times;
* duration;
* heat conditions;
* operational priorities.

Example:

```text
Original Schedule

08:00 Site Inspection
10:00 Indoor Electrical Work
12:00 Heavy Outdoor Work
14:00 Equipment Inspection
```

HeatFlow receives a thermal forecast indicating high thermal exposure around midday.

The Agent can propose:

```text
Optimized Schedule

08:00 Heavy Outdoor Work
10:30 Site Inspection
12:30 Indoor Electrical Work
15:30 Equipment Inspection
```

The Construction tab demonstrates:

```text
Observe Heat
→ Evaluate Schedule
→ Detect Conflict
→ Generate Alternative
→ Agent Decision
→ Simulated Rescheduling
```

It is **not** a production construction management system.

---

# 5. Explicitly Out of Scope

The MVP must not expand into:

* a full fleet-management platform;
* turn-by-turn navigation;
* live vehicle GPS tracking;
* driver mobile application;
* customer order management;
* payroll;
* billing;
* multi-company SaaS architecture;
* ERP integration;
* Primavera integration;
* full construction planning;
* worker databases;
* workforce attendance;
* complete task-dependency scheduling;
* medical diagnosis;
* medical heat-risk prediction;
* personal health profiling;
* long-term BI platform.

Scope discipline is critical.

---

# 6. Problem Statement

Heat is usually treated as weather information rather than an **operational constraint**.

For example, a conventional delivery optimizer might choose:

```text
Route A

Distance: 17 km
Duration: 105 min
```

over:

```text
Route B

Distance: 18 km
Duration: 111 min
```

because Route A is faster.

However, suppose Route A crosses areas experiencing significantly higher thermal conditions.

HeatFlow evaluates a broader objective:

```text
Travel Time
+
Distance
+
Operational Priority
+
Deadlines
+
Thermal Exposure
```

The same issue occurs for pedestrians.

The shortest route may not always provide the best balance between:

```text
Walking Time
+
Walking Distance
+
Environmental Heat Exposure
```

HeatFlow adds thermal intelligence to these decisions.

---

# 7. Business Objective

The primary objective is:

> **Reduce modeled environmental heat exposure while maintaining acceptable operational performance.**

The product must always communicate this correctly.

HeatFlow does **not** claim to:

* guarantee physical safety;
* predict heat stroke;
* provide medical advice;
* replace occupational-safety procedures.

The system optimizes **environmental thermal exposure**, not human medical risk.

---

# 8. Business Value

HeatFlow potentially creates value through four dimensions.

## Human Impact

Reduce unnecessary exposure to high environmental temperatures.

## Operational Impact

Maintain acceptable:

* delivery performance;
* route efficiency;
* travel time;
* schedule adherence.

## Decision Automation

Replace continuous manual heat monitoring with an autonomous:

```text
Observe
→ Analyze
→ Decide
→ Act
→ Monitor
```

workflow.

## Climate Intelligence Utilization

Transform FortyGuard data from informational data into operational action.

---

# 9. Hackathon Evaluation Alignment

The system should be designed to demonstrate the hackathon criteria directly.

| Criterion           | Weight | HeatFlow Strategy                                                           |
| ------------------- | -----: | --------------------------------------------------------------------------- |
| Impact & Relevance  |    40% | Demonstrate meaningful reductions in modeled heat exposure                  |
| Technical Execution |    35% | Clean separation between data, calculations, optimization and CrewAI Agents |
| Innovation          |    15% | Treat heat as a dynamic operational optimization constraint                 |
| Communication       |    10% | Clear map-based and before/after demonstrations                             |

Every major technical feature should strengthen at least one of these criteria.

---

# 10. Primary User Personas

## Fleet Operations Manager

Wants to:

* understand current delivery operations;
* see thermal conditions;
* compare normal vs heat-aware plans;
* understand why HeatFlow changed a route.

---

## Dispatcher

Wants to:

* know the recommended delivery order;
* understand operational trade-offs;
* see replanning events;
* verify that deadlines remain acceptable.

---

## Pedestrian User

Wants to:

* enter origin and destination;
* understand available walking options;
* see which route reduces modeled thermal exposure;
* understand the extra distance/time associated with the safer thermal option.

---

## Construction Manager — Demo Persona

Wants to:

* understand whether outdoor tasks are scheduled during unfavorable thermal conditions;
* see HeatFlow reorganize a sample work schedule.

---

# 11. Core Business Requirements

# BR-01 — FortyGuard Integration

HeatFlow shall use FortyGuard as the primary source of hyperlocal thermal intelligence.

Thermal information must influence calculations and decisions.

It must not be used only as decorative information on a dashboard.

---

# BR-02 — Thermal Data Abstraction

The platform shall hide FortyGuard-specific implementation details behind a reusable interface.

Conceptually:

```python
class ThermalProvider:
    async def get_conditions(...):
        ...

    async def get_heatmap(...):
        ...
```

Primary implementation:

```text
FortyGuardThermalProvider
```

Testing/demo implementation:

```text
MockThermalProvider
```

---

# BR-03 — Thermal Data Freshness

Every thermal dataset must retain metadata indicating:

* source;
* observation/forecast time;
* retrieval time;
* whether it is live;
* cached;
* simulated.

The UI shall never represent stale or simulated data as current live data.

---

# BR-04 — Relative Thermal Exposure

The system shall calculate a deterministic **Modeled Thermal Exposure Score**.

The score must not be generated by the LLM.

Conceptually:

```text
Segment Exposure =
Thermal Risk × Exposure Duration
```

Then:

```text
Route Exposure =
Σ Segment Exposure
```

---

# BR-05 — Delivery Scenario

The Delivery Fleet mode shall support:

* depot;
* one or more drivers where practical;
* multiple stops;
* coordinates;
* priority;
* service duration;
* optional delivery deadlines;
* route sequence.

A single-driver scenario is acceptable as the primary demo if it produces a stronger and more reliable result.

---

# BR-06 — Baseline Delivery Plan

HeatFlow shall produce or load a conventional delivery plan.

This plan serves as the baseline against which HeatFlow is evaluated.

---

# BR-07 — Heat-Aware Delivery Optimization

The system shall evaluate alternative:

* route paths;
* stop sequences;
* timing choices.

The selected solution must balance:

```text
Thermal Exposure
+
Delivery Delay
+
Travel Time
+
Distance
+
Priority Penalties
```

---

# BR-08 — Delivery Constraints

The optimizer shall respect configurable constraints such as:

* latest acceptable delivery time;
* critical delivery priority;
* maximum additional travel time;
* maximum additional route distance.

Heat reduction shall not automatically override all business considerations.

---

# BR-09 — Pedestrian Route Generation

The Pedestrian mode shall accept:

```text
Origin
Destination
```

and obtain or generate multiple candidate walking routes.

---

# BR-10 — Pedestrian Thermal Comparison

For each candidate route, the platform shall calculate:

* walking time;
* distance;
* modeled thermal exposure;
* high-heat exposure duration where possible.

---

# BR-11 — Pedestrian Route Selection

HeatFlow shall choose a route based on a weighted balance of:

```text
Walking Time
+
Distance
+
Thermal Exposure
```

The fastest route does not automatically have to win.

The coolest route also does not automatically have to win.

HeatFlow should identify the best **trade-off**.

---

# BR-12 — User Preferences

Pedestrian mode may expose a simple preference selector such as:

```text
Balanced
Prioritize Cooler Route
Prioritize Faster Route
```

These options should modify predefined deterministic optimization weights.

The LLM must not freely invent optimization priorities.

---

# BR-13 — Autonomous Replanning

Both primary modes shall demonstrate Agent-driven replanning.

Examples:

### Delivery

```text
Current Delivery Plan
        ↓
Thermal Conditions Change
        ↓
Exposure Recalculated
        ↓
Agent Detects Material Change
        ↓
New Plans Generated
        ↓
Agent Selects Action
```

### Pedestrian

```text
Current Walking Route
        ↓
Hotspot Appears
        ↓
Route Exposure Changes
        ↓
Agent Requests Re-evaluation
        ↓
Alternative Route Selected
```

---

# BR-14 — Agent Explainability

Every important Agent action shall produce a clear explanation derived from actual calculated data.

Example:

> Route 2 was selected because it reduces modeled high-heat exposure by 31% while increasing estimated walking time by only four minutes.

Unsupported statements are not allowed.

---

# BR-15 — Agent Can Choose No Action

The system must support:

```text
KEEP_CURRENT_PLAN
```

or:

```text
NO_ACTION
```

If an alternative is not meaningfully better, HeatFlow should retain the existing plan.

The Agent must not replan simply to appear autonomous.

---

# BR-16 — Construction Demo

Construction mode shall operate on predefined scenarios.

It shall demonstrate:

* task schedule;
* indoor/outdoor classification;
* forecast thermal conditions;
* conflict detection;
* alternative schedule;
* Agent explanation.

No real construction integration is required.

---

# 12. User Stories — Delivery Fleet

# US-D01 — View Delivery Operation

**As a fleet manager,**
I want to view today's delivery stops and current sequence
so that I understand the operation being optimized.

### Acceptance Criteria

Display:

* depot;
* driver;
* stops;
* priorities;
* planned sequence.

---

# US-D02 — View Thermal Conditions

**As a fleet manager,**
I want to visualize thermal conditions across my delivery area
so that I can understand the environmental conditions affecting the route.

---

# US-D03 — View Baseline Route

**As a fleet manager,**
I want to see the conventional route
so that I have a baseline for comparison.

Display:

* route;
* travel time;
* distance;
* modeled thermal exposure.

---

# US-D04 — Generate HeatFlow Plan

**As a fleet manager,**
I want HeatFlow to evaluate alternatives
so that the fleet can reduce unnecessary environmental heat exposure.

---

# US-D05 — Understand Trade-Offs

**As a dispatcher,**
I want to see the operational consequences of the selected plan
so that I understand whether the change is practical.

Example:

```text
Travel Time        +5 min
Distance           +0.8 km
Heat Exposure      -34%
Deliveries Delayed 0
```

---

# US-D06 — Automatic Replanning

**As a fleet manager,**
I want HeatFlow to respond automatically when thermal conditions materially change
so that I do not need to continuously monitor heatmaps manually.

---

# US-D07 — Understand Agent Decision

**As a fleet manager,**
I want to see why HeatFlow changed the delivery sequence
so that autonomous decisions remain transparent.

---

# 13. User Stories — Pedestrian / CoolRoute

# US-P01 — Enter Journey

**As a pedestrian,**
I want to enter an origin and destination
so that HeatFlow can evaluate walking routes.

---

# US-P02 — Compare Routes

**As a pedestrian,**
I want to compare multiple routes based on:

* time;
* distance;
* modeled heat exposure;

so that I understand the trade-off.

---

# US-P03 — Choose Preference

**As a pedestrian,**
I want to choose between:

```text
Balanced
Cooler
Faster
```

so that HeatFlow can align route selection with my journey preference.

---

# US-P04 — Receive Heat-Aware Route

**As a pedestrian,**
I want HeatFlow to recommend a route that reduces avoidable thermal exposure
without creating an unreasonable detour.

---

# US-P05 — Understand Why

**As a pedestrian,**
I want a simple explanation of the route recommendation.

Example:

> This route adds approximately 3 minutes but reduces modeled high-heat exposure by approximately 28%.

---

# US-P06 — Automatic Route Re-Evaluation

**As a pedestrian,**
I want HeatFlow to reconsider my route when thermal conditions change
so that the recommendation stays relevant.

---

# 14. User Stories — Construction Demo

# US-C01 — View Daily Schedule

**As a construction manager,**
I want to see a predefined task schedule
so that I can understand the scenario.

---

# US-C02 — Identify Heat Conflict

**As a construction manager,**
I want HeatFlow to identify outdoor work scheduled during unfavorable heat conditions.

---

# US-C03 — See Optimized Schedule

**As a construction manager,**
I want to see an alternative simulated schedule
so that high-exposure outdoor activities can move to better periods where possible.

---

# 15. Core Domain Models

## ThermalCondition

```text
latitude
longitude
timestamp
temperature
apparent_temperature
heat_index
wet_bulb_temperature
source
data_type
freshness
```

Not every parameter must always exist.

Models should allow optional values.

---

## RouteSegment

```text
id
start_coordinate
end_coordinate
geometry
distance_km
duration_minutes
estimated_start_time
estimated_end_time
thermal_score
exposure_score
```

---

## RoutePlan

```text
id
mode
segments
total_distance_km
total_duration_minutes
total_exposure_score
high_heat_minutes
operational_score
```

---

## DeliveryStop

```text
id
name
latitude
longitude
priority
service_duration_minutes
earliest_time
latest_time
```

---

## DeliveryPlan

```text
id
driver_id
ordered_stops
route_plan
delivery_delay_minutes
constraint_violations
```

---

## PedestrianJourney

```text
origin
destination
preference
candidate_routes
selected_route
```

---

## ConstructionTask

```text
id
name
task_type
indoor_outdoor
planned_start
duration_minutes
priority
```

---

## AgentDecision

```text
decision_id
agent_name
timestamp
action
reason
selected_option_id
alternatives_considered
confidence
input_snapshot_id
```

---

# 16. Deterministic Thermal Risk Engine

One of the most important architecture rules is:

> **CrewAI / LLM Agents must not calculate the thermal exposure score themselves.**

Incorrect architecture:

```text
FortyGuard Data
      ↓
LLM
      ↓
"This looks dangerous."
```

Correct architecture:

```text
FortyGuard
      ↓
Thermal Risk Engine
      ↓
Numeric Exposure Metrics
      ↓
Optimization Engine
      ↓
Candidate Plans
      ↓
CrewAI Agent
```

Reasons:

* reproducibility;
* easier testing;
* lower hallucination risk;
* clearer judging explanation;
* easier debugging.

---

# 17. Thermal Exposure Model

HeatFlow should use a **relative operational exposure model**, not a medical model.

A simple MVP model:

```text
Segment Exposure =
Normalized Thermal Risk × Segment Duration
```

Route:

```text
Total Exposure =
Σ Segment Exposure
```

A configurable thermal risk calculation may consider:

```text
temperature
apparent temperature
heat index
wet-bulb temperature
```

depending on available FortyGuard data.

All weights and thresholds should be:

* explicit;
* documented;
* configurable;
* deterministic.

---

# 18. Optimization Models

# Delivery Cost Function

Conceptually:

```text
Delivery Plan Cost =

α × travel_time
+
β × thermal_exposure
+
γ × delivery_delay
+
δ × route_distance
+
ε × priority_penalty
```

---

# Pedestrian Cost Function

Conceptually:

```text
Route Cost =

α × walking_time
+
β × thermal_exposure
+
γ × distance
```

User preference modifies predefined α/β/γ configurations.

Example:

### Faster

```text
α = High
β = Medium
```

### Cooler

```text
α = Medium
β = High
```

### Balanced

```text
α ≈ β
```

---

# Construction Demo Cost Function

A simplified score may consider:

```text
Thermal exposure of outdoor task
+
Task priority penalty
+
Schedule shift penalty
```

This is demonstration logic only.

---

# 19. CrewAI Architecture Decision

CrewAI will be used as the **Agent orchestration framework**.

However, CrewAI must not become responsible for deterministic calculations.

CrewAI should orchestrate:

```text
Observe
↓
Interpret
↓
Request Tools
↓
Evaluate Alternatives
↓
Select Authorized Action
↓
Explain
↓
Re-evaluate
```

Services remain responsible for:

```text
Thermal calculations
Routing
Optimization
Constraint checking
Metrics
```

---

# 20. Recommended CrewAI Design

Avoid creating many Agents merely because CrewAI supports multi-agent workflows.

The MVP should use a small, meaningful Crew.

Recommended architecture:

```text
                    HeatFlow Crew
                         │
            ┌────────────┼────────────┐
            ↓            ↓            ↓
      Heat Analyst   Operations   Decision/
         Agent          Agent     Supervisor
```

A three-Agent structure is sufficient.

---

# 21. Agent 1 — Heat Intelligence Analyst

## Responsibility

Interpret the structured thermal situation produced by the thermal services.

Tasks:

* inspect current thermal conditions;
* inspect short-term forecast;
* detect meaningful hotspots;
* detect meaningful changes;
* summarize relevant thermal risks for operations.

The Agent does **not** calculate raw Heat Exposure Scores.

Tools may include:

```text
get_current_thermal_conditions
get_forecast_conditions
get_heat_exposure_summary
compare_thermal_snapshots
```

---

# 22. Agent 2 — Operations Optimization Agent

## Responsibility

Understand the operational state.

For Delivery:

```text
deliveries
route
deadlines
priorities
candidate plans
```

For Pedestrian:

```text
candidate routes
walking time
distance
thermal exposure
preference
```

It may request deterministic optimization tools.

Tools:

```text
generate_delivery_alternatives
generate_pedestrian_routes
calculate_route_metrics
validate_operational_constraints
```

It should not manually calculate route mathematics.

---

# 23. Agent 3 — HeatFlow Decision Supervisor

## Responsibility

Make the final autonomous decision from validated alternatives.

Inputs:

* thermal analysis;
* current operational state;
* candidate alternatives;
* business rules;
* user preferences;
* constraint validation.

Possible outputs:

```text
KEEP_CURRENT_PLAN

SELECT_ALTERNATIVE_ROUTE

REORDER_DELIVERIES

REPLAN_DELIVERIES

REPLAN_PEDESTRIAN_ROUTE

REQUEST_NEW_THERMAL_DATA

RESCHEDULE_CONSTRUCTION_DEMO

NO_ACTION
```

This Agent must use structured output.

---

# 24. Why Not More CrewAI Agents?

Avoid Agents such as:

```text
Route Agent
Weather Agent
Safety Agent
Driver Agent
Manager Agent
Optimization Agent
Analytics Agent
Communication Agent
```

unless they are genuinely required.

Too many Agents create:

* additional LLM latency;
* more cost;
* harder debugging;
* unclear responsibility;
* inconsistent outputs;
* weaker technical execution.

The Crew must demonstrate **purposeful specialization**, not agent count.

---

# 25. CrewAI Tooling Principle

CrewAI Agents should access capabilities through tools.

Example:

```text
Agent
 ↓
CrewAI Tool
 ↓
Application Service
 ↓
Deterministic Engine
```

Never:

```text
Agent
 ↓
Random direct API calls
 ↓
Business state
```

Recommended tools:

```text
GetThermalConditionsTool
GetHeatmapTool

EvaluateRouteExposureTool

GenerateDeliveryPlansTool
GenerateWalkingRoutesTool

ComparePlansTool
ValidatePlanTool

ApplyDeliveryPlanTool
ApplyPedestrianRouteTool

RunConstructionSimulationTool
```

---

# 26. Structured Agent Output

Agent outputs that trigger application actions must use Pydantic validation.

Conceptual example:

```json
{
  "action": "SELECT_ALTERNATIVE_ROUTE",
  "selected_option_id": "route_02",
  "reason": "The route reduces modeled high-heat exposure while remaining within the configured travel-time tolerance.",
  "requires_replan": true
}
```

The system must reject:

* unknown actions;
* missing required fields;
* invalid plan IDs;
* attempts to bypass constraints.

---

# 27. Agent Policy Layer

CrewAI Agents shall not directly execute unrestricted actions.

Architecture:

```text
CrewAI Decision
      ↓
Structured Result
      ↓
Pydantic Validation
      ↓
Business Policy Validator
      ↓
Authorized Action Executor
```

For example, even if an Agent selects a delivery plan:

```text
Plan increases critical delivery delay by 80 minutes.
```

The policy validator can reject it.

Agent autonomy exists **inside deterministic business boundaries**.

---

# 28. Recommended CrewAI Execution Flow

## Delivery

```text
1. Heat Analyst receives thermal snapshot.

2. Heat Analyst identifies operationally relevant changes.

3. Operations Agent obtains current fleet plan.

4. Route Optimizer generates alternatives.

5. Operations Agent compares alternatives.

6. Decision Supervisor selects or rejects replanning.

7. Policy Layer validates action.

8. New route/sequence is applied.

9. KPIs are recalculated.

10. New thermal information triggers another cycle.
```

---

## Pedestrian

```text
1. User submits origin/destination.

2. Routing provider generates routes.

3. Thermal engine calculates exposure.

4. Operations Agent compares alternatives.

5. Supervisor chooses the best route.

6. UI displays recommendation.

7. New heat event can trigger re-evaluation.
```

---

# 29. Crews vs Flows Recommendation

Use CrewAI's orchestration capabilities for Agent reasoning, but keep the overall application workflow deterministic.

Conceptually:

```text
Python Application Workflow
        ↓
CrewAI Crew
        ↓
Structured Decision
        ↓
Python Application Workflow
```

Do not allow the entire application state machine to become a free-form Agent conversation.

This keeps:

* state predictable;
* failures recoverable;
* demo reproducible.

---

# 30. High-Level Technical Architecture

```text
                        ┌───────────────────┐
                        │     Gradio UI     │
                        └─────────┬─────────┘
                                  ↓
                    ┌────────────────────────┐
                    │ Application Controller │
                    └────────────┬───────────┘
                                 │
               ┌─────────────────┼───────────────────┐
               ↓                 ↓                   ↓
        Delivery Service   Pedestrian Service  Construction Demo
               │                 │                   │
               └─────────────────┼───────────────────┘
                                 ↓
                    ┌────────────────────────┐
                    │    CrewAI Orchestrator │
                    └────────────┬───────────┘
                                 │
                   ┌─────────────┼─────────────┐
                   ↓             ↓             ↓
               Heat Agent   Operations     Supervisor
                                Agent          Agent
                   │             │             │
                   └─────────────┼─────────────┘
                                 ↓
                         CrewAI Tools
                                 │
       ┌─────────────────────────┼────────────────────────┐
       ↓                         ↓                        ↓
 Thermal Risk Engine      Route Optimizer        Policy Validator
       │                         │
       ↓                         ↓
 FortyGuard Provider       Routing Provider
```

---

# 31. Python Technology Stack

Recommended:

```text
Python 3.11+
Gradio
CrewAI
Pydantic
pydantic-settings
httpx
Plotly
Shapely
PyProj
OR-Tools
```

Additional packages depend on the selected routing and LLM providers.

---

# 32. LLM Decision

CrewAI should use a remote API-based LLM.

Reasons:

* avoids hosting a large model in Hugging Face Space;
* reduces RAM requirements;
* reduces startup time;
* simplifies deployment;
* makes provider replacement easier.

Keep model configuration external.

Example environment variables:

```text
LLM_MODEL
LLM_API_KEY
LLM_BASE_URL
```

Avoid hardcoding one provider throughout the application.

---

# 33. LLM Responsibilities

The LLM may:

* interpret operational context;
* compare already-calculated alternatives;
* select between permitted actions;
* produce explanations;
* recognize when replanning is warranted.

The LLM must not:

* calculate distances;
* calculate route geometry;
* calculate thermal scores;
* decide whether business constraints mathematically pass;
* invent FortyGuard values;
* generate fake measurements.

---

# 34. Routing Provider Architecture

Define:

```python
class RoutingProvider:
    async def get_routes(...):
        ...
```

This prevents business logic from depending directly on one mapping vendor.

Implementations may include:

```text
ExternalRoutingProvider
DemoRoutingProvider
```

The demo provider is highly recommended for reliable judging.

---

# 35. Delivery Optimization Decision

Use **OR-Tools** if multi-stop ordering becomes significant.

However:

> Do not introduce complex Vehicle Routing Problem functionality that the MVP does not use.

For a simple delivery scenario, a lightweight optimization approach may be sufficient.

Use OR-Tools only where it improves:

* delivery sequence selection;
* time-window handling;
* route constraints.

---

# 36. Pedestrian Routing Decision

Pedestrian mode requires multiple route alternatives.

The route provider should ideally return:

```text
route geometry
distance
estimated walking duration
```

HeatFlow then overlays thermal intelligence independently.

This keeps the design clean:

```text
Routing Provider
→ Where can the user walk?

FortyGuard
→ What thermal conditions exist?

HeatFlow
→ Which route provides the best combined outcome?
```

---

# 37. Gradio UI Architecture

Recommended top-level navigation:

```text
HeatFlow AI

[ Delivery Fleet ]
[ CoolRoute ]
[ Construction Demo ]
[ About / Architecture ]
```

---

# 38. Delivery Fleet Tab

Display:

## Operation Summary

* driver;
* deliveries;
* priorities;
* current time;
* thermal snapshot.

## Map

Show:

* depot;
* delivery stops;
* baseline route;
* HeatFlow route;
* heat overlay where practical.

## Comparison

| Metric                | Baseline | HeatFlow |
| --------------------- | -------: | -------: |
| Distance              |      ... |      ... |
| Travel Time           |      ... |      ... |
| Modeled Heat Exposure |      ... |      ... |
| High-Heat Minutes     |      ... |      ... |
| Delivery Delay        |      ... |      ... |

## Agent Activity

Example:

```text
Thermal conditions updated.

Hotspot detected near Stop 4.

Alternative planning requested.

3 candidate plans evaluated.

Plan 2 selected.

Expected modeled heat exposure: -32%
Expected travel time: +4 min

Plan activated.
```

---

# 39. Pedestrian / CoolRoute Tab

Inputs:

```text
Origin
Destination
Preference
```

Preference:

```text
Balanced
Cooler
Faster
```

Display candidate routes:

| Route   |   Time | Distance | Thermal Exposure |
| ------- | -----: | -------: | ---------------: |
| Route A | 12 min |   0.9 km |             High |
| Route B | 15 min |   1.1 km |           Medium |
| Route C | 18 min |   1.3 km |              Low |

Then clearly show:

> **HeatFlow Recommendation: Route B**

and:

> Route B adds approximately three minutes compared with the fastest route while reducing modeled high-heat exposure by X%.

---

# 40. Construction Demo Tab

Keep deliberately simple.

## Input

Use fixed scenario selection such as:

```text
Construction Site A
```

Display:

```text
Original Schedule
Heat Conditions
```

Then button:

```text
Run HeatFlow Analysis
```

Display:

```text
Detected Conflict
→ Outdoor work during highest thermal period
```

then:

```text
Optimized Demo Schedule
```

and CrewAI explanation.

Clearly label:

> **Demonstration scenario — not integrated with a live construction-management system.**

---

# 41. CrewAI Activity Visualization

This is valuable during the demo.

Instead of exposing raw chain-of-thought, show a high-level event log:

```text
Heat Analyst
New high-temperature hotspot detected.

Operations Agent
Requested 3 alternative delivery plans.

Supervisor
Selected Plan 2 based on validated metrics.

Policy Validator
Plan accepted.

HeatFlow
Route updated.
```

Do not expose private reasoning tokens or hidden LLM reasoning.

Show only structured operational events and concise explanations.

---

# 42. Demo Mode

Provide a prominent:

**Run Demo**

button for both Delivery and Pedestrian modes.

The demo should be deterministic enough to present reliably.

## Delivery Story

```text
Load deliveries
↓
Show baseline
↓
Load thermal conditions
↓
Calculate exposure
↓
Generate alternatives
↓
CrewAI evaluates
↓
Supervisor chooses plan
↓
Show improvement
↓
Simulate thermal change
↓
Automatic replan
```

---

## Pedestrian Story

```text
Choose origin/destination
↓
Generate routes
↓
Overlay thermal conditions
↓
Compare exposure
↓
Agent selects route
↓
Simulate hotspot
↓
Agent re-evaluates
```

---

# 43. Simulation Strategy

The application should explicitly distinguish:

## Real Data

```text
FortyGuard thermal intelligence
```

where the live API is used.

## Simulated Data

Potentially:

```text
delivery orders
drivers
traffic assumptions
construction tasks
```

## Modeled Results

```text
modeled heat exposure reduction
```

Never state:

> "HeatFlow reduced real worker health risk by 40%."

Instead:

> "In this demo scenario, HeatFlow reduced modeled high-heat exposure by 40%."

---

# 44. Reliability Strategy

External dependencies can fail during judging.

The system therefore needs fallback behavior.

---

## FortyGuard Failure

```text
Retry
↓
Use cached/demo thermal snapshot
↓
Label data clearly
```

---

## Routing Provider Failure

```text
Use predefined demo route geometry
```

---

## LLM / CrewAI Provider Failure

```text
Deterministic fallback policy
```

The demo should still reach a result.

Example:

```text
Agent unavailable.
Deterministic optimization policy selected best validated route.
```

---

# 45. Hugging Face Deployment Architecture

The project should run as a single Hugging Face Gradio Space.

No need for:

* microservices;
* Redis;
* Celery;
* Kafka;
* Kubernetes.

Recommended runtime structure:

```text
Hugging Face Space
      │
      ├── Gradio UI
      ├── Application Services
      ├── CrewAI
      ├── Optimization
      ├── Thermal Risk Engine
      │
      ├── FortyGuard API ───── External
      ├── Routing API ──────── External
      └── LLM API ──────────── External
```

---

# 46. Persistence Decision

The hackathon MVP should avoid requiring a database.

Use:

```text
repository demo files
+
in-memory application state
+
Gradio session state
```

This is sufficient for:

* demos;
* scenarios;
* temporary Agent decisions;
* before/after results.

A production release may later introduce PostgreSQL.

---

# 47. Secrets

Use environment variables / Hugging Face Secrets for:

```text
FORTYGUARD_API_KEY

LLM_API_KEY

ROUTING_API_KEY
```

Never commit credentials.

---

# 48. Configuration

Recommended settings:

```text
FORTYGUARD_API_KEY

LLM_MODEL
LLM_API_KEY

ROUTING_PROVIDER
ROUTING_API_KEY

THERMAL_DATA_MODE
DEMO_MODE

MAX_DELIVERY_DELAY_MINUTES
MAX_ROUTE_DETOUR_PERCENT

THERMAL_WEIGHT_BALANCED
THERMAL_WEIGHT_COOLER
THERMAL_WEIGHT_FASTER
```

All important business thresholds should be configurable.

---

# 49. Recommended Repository Structure

```text
heatflow-ai/
│
├── app.py
├── README.md
├── requirements.txt
│
├── src/
│   ├── config.py
│   │
│   ├── domain/
│   │   ├── models.py
│   │   ├── enums.py
│   │   └── exceptions.py
│   │
│   ├── providers/
│   │   ├── thermal/
│   │   │   ├── base.py
│   │   │   ├── fortyguard.py
│   │   │   └── mock.py
│   │   │
│   │   ├── routing/
│   │   │   ├── base.py
│   │   │   ├── external.py
│   │   │   └── demo.py
│   │   │
│   │   └── llm/
│   │       └── config.py
│   │
│   ├── engines/
│   │   ├── thermal_risk.py
│   │   ├── route_exposure.py
│   │   ├── delivery_optimizer.py
│   │   ├── pedestrian_optimizer.py
│   │   └── construction_scheduler_demo.py
│   │
│   ├── agents/
│   │   ├── heat_analyst.py
│   │   ├── operations_agent.py
│   │   ├── supervisor.py
│   │   ├── crew.py
│   │   └── tools/
│   │       ├── thermal_tools.py
│   │       ├── routing_tools.py
│   │       ├── optimization_tools.py
│   │       └── action_tools.py
│   │
│   ├── policies/
│   │   └── action_policy.py
│   │
│   ├── services/
│   │   ├── delivery_service.py
│   │   ├── pedestrian_service.py
│   │   ├── construction_demo_service.py
│   │   └── demo_service.py
│   │
│   └── ui/
│       ├── app_ui.py
│       ├── delivery_tab.py
│       ├── pedestrian_tab.py
│       ├── construction_tab.py
│       └── visualizations.py
│
├── data/
│   ├── delivery_demo.json
│   ├── pedestrian_demo.json
│   ├── construction_demo.json
│   └── cached_thermal_demo.json
│
└── tests/
    ├── test_thermal_risk.py
    ├── test_route_exposure.py
    ├── test_delivery_optimizer.py
    ├── test_pedestrian_optimizer.py
    ├── test_action_policy.py
    └── test_agent_tools.py
```

---

# 50. Testing Strategy

The most important rule:

> **Deterministic logic must be testable without calling CrewAI.**

---

## Thermal Risk Tests

Test that:

```text
higher thermal input
→ higher relative risk

longer exposure
→ higher exposure score
```

Also test missing data and boundary conditions.

---

## Route Exposure Tests

Test:

* segment aggregation;
* thermal-data matching;
* time calculations;
* high-heat duration.

---

## Delivery Optimizer Tests

Test:

* deadlines;
* priorities;
* route constraints;
* heat weight;
* no-improvement scenarios.

---

## Pedestrian Optimizer Tests

Test:

```text
Cooler preference
→ thermal weight becomes more influential

Faster preference
→ travel time becomes more influential
```

---

## Agent Policy Tests

Test:

* invalid action rejected;
* unknown route rejected;
* excessive-delay plan rejected;
* valid route accepted;
* KEEP_CURRENT_PLAN accepted.

---

## CrewAI Tool Tests

Agents should receive mocked deterministic tool responses.

Do not make unit tests depend on live LLM calls.

---

# 51. Integration Tests

Important end-to-end flows:

## Delivery

```text
Delivery Scenario
→ Thermal Provider
→ Exposure Engine
→ Delivery Optimizer
→ CrewAI Decision
→ Policy Validation
→ Updated Delivery Plan
```

---

## Pedestrian

```text
Journey
→ Route Provider
→ Thermal Provider
→ Exposure Engine
→ Pedestrian Optimizer
→ CrewAI Decision
→ Selected Route
```

---

# 52. Non-Functional Requirements

## NFR-01 — Explainability

Every autonomous change must answer:

```text
What changed?
Why did it matter?
What alternatives existed?
What did HeatFlow choose?
What measurable effect is expected?
```

---

## NFR-02 — Performance

The application should avoid unnecessary repeated:

* LLM calls;
* FortyGuard calls;
* route calculations.

Cache data within a scenario where appropriate.

---

## NFR-03 — Reliability

Core demo flows must continue through controlled fallbacks when third-party services fail.

---

## NFR-04 — Security

API credentials stay server-side.

Do not expose them through Gradio.

---

## NFR-05 — Maintainability

UI components must not contain core business logic.

---

## NFR-06 — Testability

Mathematical decisions must remain deterministic.

---

## NFR-07 — Observability

Log:

```text
thermal retrieval status
routing status
Crew execution
tool calls at high level
candidate plans
selected action
policy validation
fallback activation
errors
```

Never log credentials.

---

# 53. Critical Architecture Principles

## Principle 1 — One Platform, Three Modes

HeatFlow is:

```text
One Core
    ↓
Delivery
Pedestrian
Construction Demo
```

not three independent applications.

---

## Principle 2 — Two Real MVP Use Cases

Delivery and Pedestrian must both be functional.

Construction must not consume resources required to make those two reliable.

---

## Principle 3 — Deterministic Core, Agentic Orchestration

```text
Code calculates.
Optimizer generates.
CrewAI interprets and decides.
Policy validates.
System acts.
```

---

## Principle 4 — Agents Are Not Business Rules

Critical constraints belong to Python code.

They are not optional LLM instructions.

---

## Principle 5 — FortyGuard Must Be Essential

Changing thermal conditions must genuinely alter:

* exposure calculations;
* route rankings;
* Agent decisions.

Otherwise FortyGuard becomes decorative.

---

## Principle 6 — Avoid Unnecessary Crew Complexity

More Agents does not mean a better Agent system.

Three meaningful Agents are preferable to eight overlapping Agents.

---

# 54. Key Risks and Mitigations

| Risk                                      | Severity | Mitigation                                                |
| ----------------------------------------- | -------- | --------------------------------------------------------- |
| Delivery + Pedestrian causes scope growth | High     | Reuse exactly the same thermal/routing core               |
| Construction grows into real product      | High     | Hard-limit it to predefined demo scenarios                |
| CrewAI adds latency                       | Medium   | Small crew, limited Agent invocations                     |
| Agent appears unnecessary                 | Critical | Agent owns change detection, action choice and replanning |
| FortyGuard unavailable                    | High     | Cached/demo provider                                      |
| Routing service unavailable               | High     | Predefined demo routes                                    |
| LLM unavailable                           | Medium   | Deterministic fallback                                    |
| Thermal model challenged                  | High     | Call it modeled relative exposure, document formula       |
| Safety claims challenged                  | High     | No medical claims                                         |
| LLM violates business constraints         | Critical | Deterministic Policy Validator                            |
| Hugging Face resources constrained        | Medium   | Remote LLM, lightweight Python stack                      |
| Demo becomes unpredictable                | High     | Fixed demo scenarios and deterministic fallbacks          |

---

# 55. Recommended MVP Priority

## P0 — Required

### Shared Core

```text
FortyGuard integration
Thermal Risk Engine
Route Exposure Engine
CrewAI orchestration
Policy validation
Metrics
```

### Delivery

```text
multiple stops
baseline route
heat-aware alternative
Agent decision
automatic replan
before/after comparison
```

### Pedestrian

```text
origin/destination
multiple candidate routes
thermal comparison
preference
Agent recommendation
re-evaluation
```

---

## P1 — Strongly Recommended

```text
excellent visual map
Agent activity timeline
clear KPI cards
fallback behavior
demo buttons
```

---

## P2 — Construction Demo

```text
predefined schedule
thermal conflict
alternative schedule
CrewAI explanation
```

No additional construction features beyond what supports the demonstration.

---

# 56. Final Demo Narrative

The complete HeatFlow story should be:

## Part 1 — Delivery

> Existing fleet systems optimize time and distance.

Show baseline.

> But the current route crosses higher-temperature areas at the wrong times.

Show FortyGuard thermal information.

> HeatFlow evaluates those conditions as an operational cost.

Show exposure.

> The CrewAI Agents determine that replanning is justified.

Show Agent activity.

> A slightly different plan reduces modeled heat exposure while keeping the deliveries within operational constraints.

Show metrics.

Then introduce a new heat event.

> HeatFlow detects the change and replans automatically.

---

## Part 2 — Pedestrian

> The same core intelligence works at an individual journey level.

Enter:

```text
Origin → Destination
```

Show:

```text
Fastest Route
Coolest Route
Balanced Route
```

Then:

> HeatFlow chooses the best route based on the pedestrian's preference and current hyperlocal thermal conditions.

---

## Part 3 — Construction

Finally:

> HeatFlow is not only a routing engine. The same heat-aware decision architecture can be extended to other outdoor operations.

Show construction demo.

```text
Original Schedule
        ↓
Heat Conflict
        ↓
CrewAI Decision
        ↓
Optimized Demo Schedule
```

---

# 57. Final Product Positioning

The MVP should be described as:

> **HeatFlow AI is an autonomous heat-aware operations platform that uses FortyGuard hyperlocal thermal intelligence and CrewAI-powered decision agents to optimize how people and work move through extreme heat. Its MVP provides fully working heat-aware optimization for delivery fleets and pedestrians, while a construction scheduling demo demonstrates how the same core intelligence can extend to other outdoor operations.**

---

# 58. Definition of Success

HeatFlow is ready when a judge can clearly answer:

### Is the problem real?

**Yes.** Routing and operational systems typically prioritize time and distance without directly optimizing hyperlocal environmental heat exposure.

### Is FortyGuard important?

**Yes.** Its thermal data directly affects exposure scores, plan rankings and replanning decisions.

### Are there actual AI Agents?

**Yes.** CrewAI Agents observe context, coordinate deterministic tools, compare validated alternatives, select authorized actions and trigger replanning.

### Is the Agent doing something that matters?

**Yes.** It changes operational decisions rather than merely generating text.

### Are both MVP modes functional?

**Yes.**

```text
Delivery Fleet
+
Pedestrian / CoolRoute
```

### Is Construction controlled in scope?

**Yes.** It remains a demo-only application of the same platform architecture.

### Can the impact be demonstrated?

**Yes.**

Through measurable comparisons such as:

```text
Travel Time
Distance
Modeled Thermal Exposure
High-Heat Exposure Duration
Operational Delay
```

---

# 59. Final Architecture Recommendation

The recommended HeatFlow architecture is:

```text
                         GRADIO UI
                            │
                            ▼
                  Application Controller
                            │
         ┌──────────────────┼─────────────────┐
         │                  │                 │
         ▼                  ▼                 ▼
     Delivery           CoolRoute       Construction
     Service             Service          Demo
         │                  │                 │
         └──────────────────┼─────────────────┘
                            ▼
                     CrewAI Crew
                            │
             ┌──────────────┼──────────────┐
             ▼              ▼              ▼
        Heat Analyst    Operations     Supervisor
           Agent           Agent          Agent
             │              │              │
             └──────────────┼──────────────┘
                            ▼
                       CrewAI Tools
                            │
          ┌─────────────────┼──────────────────┐
          ▼                 ▼                  ▼
   Thermal Risk       Route / Schedule     Policy
      Engine             Optimizers        Validator
          │                 │
          ▼                 ▼
     FortyGuard        Routing Provider
```

with:

```text
Python
+
Gradio
+
CrewAI
+
FortyGuard API
+
Deterministic thermal scoring
+
Deterministic optimization
+
Remote LLM
+
Plotly visualization
+
Hugging Face Spaces
```

The guiding principle for the entire project is:

> **FortyGuard provides the thermal intelligence, deterministic engines calculate the consequences, CrewAI Agents decide what action to take, business policies determine what actions are allowed, and HeatFlow automatically adapts the operational plan.**

That separation should remain the architectural source of truth throughout implementation.

