# HeatFlow AI — Architecture and Technical Decisions

**Document status:** Accepted for MVP implementation  
**Version:** 1.0  
**Architecture horizon:** Four-day hackathon MVP  
**Source documents:** `HeatFlow AI.md`, `IMPLEMENTATION_TASKS_4_DAYS.md`  
**Primary readers:** Product, engineering, AI, QA, DevOps, and hackathon judges

## 1. Purpose

This document is the technical source of truth for implementing HeatFlow AI. It converts the product brief and four-day backlog into enforceable boundaries, interfaces, runtime flows, quality requirements, and Architecture Decision Records (ADRs).

HeatFlow AI is a heat-aware operations application with:

- two functional MVP modes: Delivery Fleet and Pedestrian/CoolRoute;
- one fixed-data Construction demonstration;
- one shared thermal-risk, exposure, optimization, agent-decision, policy, and observability core;
- a single Python/Gradio deployment on Hugging Face Spaces.

The central architecture rule is:

> Providers supply data; deterministic Python calculates and optimizes; CrewAI selects among validated alternatives; policy code authorizes actions; application services update session state.

## 2. Architecture drivers

### 2.1 Business drivers

1. FortyGuard thermal data must materially affect exposure calculations, rankings, and replanning decisions.
2. Delivery and pedestrian workflows must both be demonstrably functional.
3. Every selected action must show an evidence-based operational trade-off.
4. The demo must remain usable when external APIs fail.
5. Construction must demonstrate platform extensibility without becoming a third production workflow.

### 2.2 Quality attributes

| Attribute | Required architectural response | MVP verification |
|---|---|---|
| Determinism | Thermal scores, route metrics, weights, constraints, and policies live in Python | Identical inputs produce identical calculated outputs |
| Reliability | Demo/cached providers and deterministic decision fallback | Full demo succeeds with external APIs disabled |
| Explainability | Decisions reference calculated metric deltas and source metadata | UI answers what changed, why, choice, alternatives, expected effect |
| Testability | Domain/engine code has no UI, network, or LLM dependency | Unit suite runs offline |
| Maintainability | Ports/adapters and application-service boundaries | Provider or UI replacement does not change engines |
| Security | Server-side secrets, validation, redacted logs | No secret appears in repository, UI, errors, or logs |
| Performance | Bounded candidates, scenario cache, few LLM calls | No duplicate provider/LLM call within a scenario cycle |
| Auditability | Snapshot IDs, candidate IDs, policy results, event history | A displayed decision can be traced to its input snapshot |
| Scope control | Modular monolith, in-memory state, fixed scenarios | No database, microservices, GPS, navigation, or SaaS features |

### 2.3 Safety and claims boundary

HeatFlow models environmental thermal exposure for operational comparison. It does not diagnose health conditions, predict heat illness, guarantee safety, or replace occupational-safety procedures. User-facing text must use terms such as **modeled thermal exposure**, **relative thermal risk**, and **demo scenario**.

## 3. System context

### 3.1 Actors and external systems

| Actor/system | Interaction with HeatFlow |
|---|---|
| Fleet manager/dispatcher | Runs delivery scenario, compares plans, reviews replanning and constraints |
| Pedestrian user | Supplies journey/preference and reviews candidate/recommended walking routes |
| Construction manager persona | Views fixed scheduling demonstration |
| FortyGuard API | Supplies hyperlocal thermal observations/forecast data |
| Routing API | Optionally supplies route geometries, distance, and duration |
| Remote LLM API | Supports CrewAI interpretation and selection among permitted candidates |
| Hugging Face Spaces | Hosts the single Gradio/Python process and secrets |

### 3.2 Trust boundaries

```text
Untrusted browser input
        │
        ▼ validation
┌─────────────────────────────────────────────────────────────┐
│ HeatFlow process                                            │
│ Gradio → services → engines/optimizers → agent → policy    │
│                   session state + structured event log      │
└───────────┬──────────────────┬──────────────────┬────────────┘
            │ HTTPS            │ HTTPS            │ HTTPS
            ▼                  ▼                  ▼
      FortyGuard API      Routing API       Remote LLM API
       untrusted data      untrusted data     untrusted output
```

All external input—including API responses and LLM output—must be parsed and validated before use.

## 4. Architecture style and layers

HeatFlow is a **modular monolith using ports and adapters**. It runs in one process but preserves boundaries that allow provider replacement and deterministic offline testing.

```text
┌──────────────────────────────── Presentation ────────────────────────────────┐
│ Gradio tabs, forms, maps/charts, KPI tables, event timeline, disclaimers    │
└───────────────────────────────────┬──────────────────────────────────────────┘
                                    │ commands / view models
┌──────────────────────────── Application services ────────────────────────────┐
│ DeliveryService │ PedestrianService │ ConstructionDemoService │ DemoService │
│ workflow orchestration, snapshots, cache, session state, event publication  │
└───────────────┬─────────────────────┬───────────────────────┬────────────────┘
                │                     │                       │
┌──────────── Domain and deterministic decision core ─────────────────────────┐
│ Domain models │ ThermalRisk │ RouteExposure │ Optimizers │ PolicyValidator  │
│ pure calculations, constraints, cost functions, material-change rules       │
└───────────────┬─────────────────────┬───────────────────────┬────────────────┘
                │                     │                       │
┌──────────── Agent orchestration ─────────────┐  ┌──────── Ports/adapters ───┐
│ CrewAI tools → 3-agent crew → typed decision │  │ Thermal/Routing/LLM ports │
│ deterministic fallback decision strategy     │  │ live, cached, demo adapters│
└───────────────────────────────────────────────┘  └───────────────────────────┘
```

### 4.1 Dependency rule

Dependencies point inward:

- UI depends on application services and presentation view models.
- Application services depend on domain/engine interfaces and provider ports.
- Adapters depend on ports and domain transfer models.
- CrewAI tools call application/domain capabilities; domain code never imports CrewAI.
- Domain models and engines import neither Gradio, CrewAI, HTTP clients, nor concrete providers.

Circular imports and direct UI-to-provider calls are prohibited.

## 5. Proposed repository structure

```text
app.py
README.md
requirements.txt
.env.example
src/
├── config.py
├── domain/
│   ├── models.py
│   ├── enums.py
│   └── exceptions.py
├── providers/
│   ├── thermal/{base.py, fortyguard.py, mock.py}
│   ├── routing/{base.py, external.py, demo.py}
│   └── llm/config.py
├── engines/
│   ├── thermal_risk.py
│   ├── route_exposure.py
│   ├── delivery_optimizer.py
│   ├── pedestrian_optimizer.py
│   └── construction_scheduler_demo.py
├── agents/
│   ├── heat_analyst.py
│   ├── operations_agent.py
│   ├── supervisor.py
│   ├── crew.py
│   ├── fallback.py
│   └── tools/{thermal_tools.py,routing_tools.py,optimization_tools.py,action_tools.py}
├── policies/action_policy.py
├── services/
│   ├── delivery_service.py
│   ├── pedestrian_service.py
│   ├── construction_demo_service.py
│   └── demo_service.py
└── ui/
    ├── app_ui.py
    ├── delivery_tab.py
    ├── pedestrian_tab.py
    ├── construction_tab.py
    └── visualizations.py
data/
├── delivery_demo.json
├── pedestrian_demo.json
├── construction_demo.json
└── cached_thermal_demo.json
tests/
├── unit/
└── integration/
```

## 6. Component responsibilities

| Component | Owns | Must not own |
|---|---|---|
| Gradio UI | Input capture, display, session wiring, user-visible errors | Business calculations, constraints, direct API access |
| Application services | Use-case sequencing, snapshot lifecycle, cache coordination, event log | Thermal formula details, free-form LLM prompts in UI |
| Thermal providers | Retrieval and normalization of thermal data plus metadata | Exposure calculation or route selection |
| Routing providers | Candidate geometry, distance and travel duration | Thermal scoring or selected-route decision |
| Thermal risk engine | Deterministic normalized relative risk | Provider calls, medical conclusions |
| Route exposure engine | Segment/time matching and exposure aggregation | Route generation or LLM selection |
| Optimizers | Candidate generation/ranking and metric deltas | Action authorization or prose generation |
| CrewAI adapter | Structured interpretation and candidate selection | Arithmetic, constraint enforcement, direct state mutation |
| Policy validator | Final authorization against known IDs/rules | Candidate generation or UI formatting |
| Action executor | Apply authorized result to in-memory session state | Override policy or recalculate decision inputs |
| Event recorder | Structured high-level lifecycle/audit events | Hidden reasoning, secrets, raw prompts |

## 7. Domain model

Pydantic models form the validation boundary between layers. IDs are stable strings within a scenario; timestamps are timezone-aware UTC internally and converted for display.

### 7.1 Core entities and value objects

| Model | Required information | Key invariants |
|---|---|---|
| `Coordinate` | latitude, longitude | latitude `[-90, 90]`; longitude `[-180, 180]` |
| `ThermalCondition` | coordinate, timestamp, available measures, source, freshness, retrieval time | at least one supported thermal measure; no false `live` label |
| `ThermalSnapshot` | ID, conditions, observation interval, source/freshness | immutable after scoring; content-identifiable ID preferred |
| `RouteSegment` | ID, endpoints/geometry, distance, duration, estimated interval | distance/duration non-negative; end after start |
| `RoutePlan` | ID, mode, segments, totals | totals equal deterministic segment aggregation |
| `DeliveryStop` | ID, coordinate, priority, service duration, optional time window | unique ID; valid time window |
| `DeliveryPlan` | ID, driver, stop order, route, delay, violations | stops unique; known depot/driver; metrics traceable |
| `PedestrianJourney` | origin, destination, preference, candidates, selected route | allowed preference; selected ID exists in candidates |
| `ConstructionTask` | ID, location type, start, duration, priority | demo data only; unique ID |
| `CandidateComparison` | option ID, cost, metrics, deltas, validity, exclusion reasons | calculated before agent call |
| `AgentDecision` | ID, action, selected ID, reason, alternatives, snapshot ID, mode | allowed action; selected ID required for selection actions |
| `PolicyResult` | accepted flag, reason codes, validated decision | accepted only after current-snapshot validation |
| `OperationalEvent` | timestamp, stage, actor, type, status, summary, snapshot ID | no secret or hidden reasoning content |

### 7.2 Important enums

- `DataFreshness`: `LIVE`, `CACHED`, `SIMULATED`.
- `RouteMode`: `DELIVERY`, `PEDESTRIAN`.
- `JourneyPreference`: `BALANCED`, `COOLER`, `FASTER`.
- `Priority`: explicit ordered values agreed by the Business Owner.
- `ActionType`: `KEEP_CURRENT_PLAN`, `NO_ACTION`, `SELECT_ALTERNATIVE_ROUTE`, `REORDER_DELIVERIES`, `REPLAN_DELIVERIES`, `REPLAN_PEDESTRIAN_ROUTE`, `REQUEST_NEW_THERMAL_DATA`, `RESCHEDULE_CONSTRUCTION_DEMO`.
- `PolicyReasonCode`: machine-readable rejection/acceptance reasons.

## 8. Provider contracts

Provider interfaces are asynchronous to avoid binding callers to synchronous HTTP behavior. All adapters return normalized domain DTOs, not vendor payloads.

### 8.1 Thermal provider port

```python
class ThermalProvider(Protocol):
    async def get_conditions(
        self,
        coordinates: list[Coordinate],
        interval: TimeInterval,
    ) -> ThermalSnapshot: ...

    async def get_heatmap(self, area: GeoArea, at: datetime) -> ThermalSnapshot: ...
```

Contract rules:

- include provider name, observation/forecast time, retrieval time, and freshness;
- map vendor fields into optional standardized measures;
- use bounded timeout/retry behavior;
- never silently convert fallback data to `LIVE`;
- retain a safe provider-status event without credentials or full vendor response.

### 8.2 Routing provider port

```python
class RoutingProvider(Protocol):
    async def get_routes(
        self,
        origin: Coordinate,
        destination: Coordinate,
        mode: RouteMode,
        alternatives: int,
        waypoints: list[Coordinate] | None = None,
    ) -> list[RoutePlan]: ...
```

Contract rules:

- return geometry, distance, duration and stable candidate IDs;
- return at least two pedestrian alternatives where the provider supports them;
- validate coordinates and response geometry;
- fall back to scenario-specific routes on provider failure;
- routing output contains no thermal ranking.

### 8.3 LLM/CrewAI port

The application service supplies a compact, validated decision context. The adapter returns only an `AgentDecision` candidate. Provider exceptions, timeouts, invalid JSON, invalid schema, or unknown selections invoke the deterministic fallback strategy.

## 9. Deterministic calculation specifications

### 9.1 Thermal risk

The exact MVP thresholds and weights are configuration owned by the Business Owner and implemented by engineering. The initial formula must be explicit and bounded:

```text
risk_component(x) = clamp((x - lower_threshold) / (upper_threshold - lower_threshold), 0, 1)

normalized_risk = weighted_mean(available risk components)
```

Only available supported measures participate; their active weights are renormalized. If no supported measure exists, scoring fails with a controlled `INSUFFICIENT_THERMAL_DATA` result and the system must not invent a value.

The formula is a comparative operational model, not a medical threshold model.

### 9.2 Segment and route exposure

```text
segment_exposure = normalized_risk × duration_minutes
route_exposure = sum(segment_exposure)
high_heat_minutes = sum(duration_minutes where normalized_risk >= configured threshold)
```

Thermal values are associated to a segment using its estimated midpoint in space and time. The MVP uses the nearest valid spatial/time sample within configured tolerances. If none exists, the route is marked incompletely scored rather than treated as cool.

### 9.3 Normalization before optimization

Cost terms have different units. Each optimizer must normalize candidate metrics across the current candidate set or use documented fixed reference scales before applying weights. Raw minutes must not be added directly to an unbounded exposure value without normalization.

Normalization behavior for equal candidate values must be defined as zero differentiation for that metric to avoid division by zero.

### 9.4 Delivery cost and validity

```text
cost = α × normalized_travel_time
     + β × normalized_thermal_exposure
     + γ × normalized_delivery_delay
     + δ × normalized_distance
     + ε × normalized_priority_penalty
```

Hard constraints are evaluated before ranking:

- latest acceptable delivery time/time windows;
- critical-priority requirements;
- maximum additional travel time;
- maximum detour percentage/distance;
- known depot, driver, stop, and route IDs.

Invalid candidates remain visible for explainability but cannot be selected. A valid candidate replaces the current plan only if it exceeds the configured material-improvement threshold.

### 9.5 Pedestrian cost and preferences

```text
cost = α(preference) × normalized_walking_time
     + β(preference) × normalized_thermal_exposure
     + γ(preference) × normalized_distance
```

`BALANCED`, `COOLER`, and `FASTER` map to versioned configuration profiles. The LLM and user cannot submit arbitrary weights. A reasonable-detour limit remains a hard rule even for `COOLER`.

### 9.6 Construction demo cost

```text
cost = outdoor_task_exposure
     + priority_penalty
     + schedule_shift_penalty
```

The engine operates only on predefined tasks and allowed schedule slots. It is isolated from the two P0 workflows and may be disabled without affecting them.

## 10. Agent and policy architecture

### 10.1 Agent roles

| Agent | Receives | Produces | Prohibited |
|---|---|---|---|
| Heat Intelligence Analyst | Structured snapshot comparison and calculated exposure summary | Concise operational heat-change summary | Calculating exposure or inventing thermal data |
| Operations Optimization Agent | Current state plus calculated candidate comparisons | Structured operational comparison | Creating unvalidated route metrics |
| Decision Supervisor | Valid candidates, summaries, constraints, preference | Typed action/selection/reason | Applying an action or bypassing policy |

The three logical roles may execute sequentially through one CrewAI crew. For the MVP, minimizing calls takes priority over simulating a long conversation.

### 10.2 CrewAI tool boundary

CrewAI tools are thin adapters over deterministic application capabilities:

```text
Agent → typed tool input → application/engine method → typed tool output
```

Tools must not expose credentials, mutable global state, arbitrary HTTP, filesystem access, or unrestricted code execution.

### 10.3 Structured decision schema

```json
{
  "decision_id": "decision_001",
  "mode": "DELIVERY",
  "action": "REPLAN_DELIVERIES",
  "selected_option_id": "delivery_plan_02",
  "reason": "Plan 02 lowers modeled exposure by 31% with four extra minutes and no constraint violations.",
  "alternatives_considered": ["delivery_plan_01", "delivery_plan_02"],
  "requires_replan": true,
  "input_snapshot_id": "thermal_snapshot_02",
  "confidence": 0.83
}
```

Confidence is informational and never overrides policy. The reason is checked against available IDs/metrics where practical; UI explanations should preferably be rendered from templates populated by verified metrics.

### 10.4 Policy validation order

1. Parse the output into the Pydantic schema.
2. Verify action is known and allowed for the current mode.
3. Verify the decision references the current operational and thermal snapshot.
4. Verify the selected candidate exists and was considered.
5. Verify the selected candidate passed all hard constraints.
6. Verify the material-improvement/no-action business rule.
7. Authorize an immutable `PolicyResult`.
8. Only then may the action executor update session state.

### 10.5 Deterministic decision fallback

When the agent service is absent, slow, malformed, or rejected:

- choose the lowest-cost valid candidate if it passes the improvement threshold;
- otherwise return `KEEP_CURRENT_PLAN`/`NO_ACTION`;
- pass the fallback decision through the same policy validator;
- label the event and UI explanation as a deterministic fallback decision.

Agent failure must not cause an unsafe or unvalidated selection.

## 11. Runtime workflows

### 11.1 Delivery initial planning

```text
User runs scenario
→ DeliveryService validates scenario
→ routing provider builds/loads baseline geometry
→ thermal provider returns snapshot
→ exposure engine scores baseline segments
→ delivery optimizer generates/scores/validates candidates
→ crew or fallback selects one permitted option
→ action policy validates current snapshot, ID and constraints
→ executor applies accepted result to session state
→ service returns comparison view model and events
```

### 11.2 Delivery replanning

```text
New thermal snapshot
→ compare with active snapshot on operationally relevant segments
→ below material threshold: NO_ACTION event
→ above material threshold: rescore current plan and alternatives
→ decision → policy validation → state update
→ before/after metrics and reason displayed
```

The application—not the agent—decides whether the numeric material-change threshold is crossed. The agent decides among the valid actions/candidates presented afterward.

### 11.3 Pedestrian selection and reevaluation

```text
Origin + destination + preference
→ validate input
→ routing provider returns candidates
→ thermal snapshot acquired
→ common exposure engine scores all routes
→ pedestrian optimizer applies preference profile and detour rule
→ crew/fallback decision → policy validation
→ recommended route, alternatives and deltas displayed
→ changed hotspot repeats scoring/decision against new snapshot
```

### 11.4 Construction demonstration

```text
Load fixed scenario
→ score scheduled outdoor tasks
→ detect conflicts
→ generate allowed alternative schedule
→ optional agent selection → policy validation
→ display original and demo schedule with explicit disclaimer
```

## 12. Application state and consistency

### 12.1 Persistence

No database is used. Static scenario JSON is repository data; active workflow state is held in Gradio session state/in-memory objects. Application restart resets active state.

### 12.2 Session state

Each browser session owns:

- selected scenario and mode;
- active thermal snapshot ID;
- active route/delivery plan ID;
- candidate comparison set;
- latest accepted policy result;
- bounded high-level event history;
- cache keys for the current scenario cycle.

No user-specific state is stored on disk.

### 12.3 Snapshot consistency

Every candidate set and decision references an `input_snapshot_id`. A decision created for an old snapshot is stale and must be rejected rather than applied to newer state. Replanning creates a new candidate set; old candidates remain displayable for before/after comparison but are not actionable.

### 12.4 Idempotency

Applying the same accepted decision twice must not duplicate events or change metrics twice. The action executor records applied decision IDs within the session and treats duplicates as no-ops.

## 13. Caching strategy

Use a bounded in-memory cache with keys composed from provider, scenario/journey, coordinates/waypoints, relevant time bucket, and configuration version.

Cache rules:

- live thermal data receives a short configurable TTL appropriate to the source;
- scenario/demo snapshots may remain for the session;
- candidate calculations are cached only for the exact thermal snapshot and weights version;
- a simulated hotspot explicitly creates a new snapshot/cache key;
- cached results retain their original observation time and are labelled `CACHED` when served as fallback;
- cache errors never prevent a fresh provider attempt or demo fallback.

## 14. Failure handling and degraded modes

| Failure | Response | User-visible status |
|---|---|---|
| FortyGuard timeout/error/invalid response | Bounded retry, then cached or mock snapshot | `Cached thermal data` or `Simulated thermal data` |
| Routing provider failure | Use matching predefined route data | `Demo route geometry` |
| LLM/CrewAI timeout/error/invalid schema | Run deterministic selection and policy validation | `Deterministic fallback decision` |
| Candidate violates constraints | Exclude from selection but retain reason | `Not eligible: <reason>` |
| No material improvement | Keep current plan | `No action—current plan remains preferable` |
| Missing thermal measures | Reject scoring or use an explicitly valid configured component set | `Insufficient thermal data` when unscorable |
| Invalid user input | Reject at boundary with actionable message | Field-level validation message |
| Chart/map rendering issue | Present route/KPI tables and explanation | `Map unavailable; metrics remain available` |

Fallback order is deterministic and must never conceal data freshness.

## 15. UI architecture

### 15.1 Tabs

1. **Delivery Fleet:** operation summary, route visualization, baseline/HeatFlow metrics, activity timeline, demo/replan controls.
2. **CoolRoute:** origin/destination/preference, candidate table, recommendation, route visualization, hotspot control.
3. **Construction Demo:** fixed scenario, conflict, original/alternative schedule, explicit demo label.
4. **About / Architecture:** source/limitation wording and implemented decision pipeline.

### 15.2 UI boundary

Gradio callbacks call one application-service method and render its returned view model. UI code may format numbers and draw charts, but it must not recalculate costs, exposure, constraints, or selection.

### 15.3 Presentation contract

Every result view displays:

- thermal data source, observation/forecast time, retrieval time and freshness;
- baseline/current and selected-option metrics;
- modeled exposure and high-heat minutes;
- time/distance/delay trade-off and constraint status where applicable;
- action, selected option, high-level explanation and fallback status;
- “modeled exposure, not medical advice” wording.

Raw chain-of-thought, prompts, hidden reasoning tokens, API responses, and secrets are never displayed.

## 16. Configuration and secrets

Use `pydantic-settings` to validate environment configuration at startup. Non-secret defaults live in code or a versioned configuration file; secret values come from environment variables/Hugging Face Secrets.

### 16.1 Required settings groups

| Group | Examples |
|---|---|
| Runtime | `DEMO_MODE`, log level, cache TTL, time zone |
| Thermal | `THERMAL_DATA_MODE`, `FORTYGUARD_API_KEY`, `FORTYGUARD_BASE_URL`, `FORTYGUARD_INTEGRATION_ENABLED`, thresholds, component weights |
| Routing | `ROUTING_PROVIDER`, `ROUTING_API_KEY`, timeout, alternative count |
| LLM | `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL`, timeout, enabled flag |
| Delivery policy | max delay, max additional time, max detour, improvement threshold, cost weights |
| Pedestrian policy | preference profiles, reasonable-detour limit, improvement threshold |

Rules:

- secrets use `SecretStr` or equivalent redacted types;
- logs and validation errors must not serialize the full settings object;
- missing optional live credentials select demo mode instead of preventing startup;
- a live FortyGuard selection additionally requires an absolute HTTPS endpoint and an explicit approved-integration flag; otherwise auto mode remains demo and explicit live mode fails fast;
- invalid policy values fail fast with an actionable startup message;
- configuration changes affecting scores increment a configuration version included in audit data/cache keys.

## 17. Security architecture

### 17.1 Controls

- Validate and limit origin/destination text length and coordinates.
- Do not allow arbitrary URL input, filesystem paths, Python, tool names, or prompts from UI controls.
- Keep API calls server-side and use HTTPS.
- Apply timeouts and response-size limits to external requests.
- Parse external JSON into strict Pydantic models; ignore/reject unexpected action values.
- Restrict agent tools to declared typed operations and immutable candidate context.
- Keep `.env` and local credentials out of version control.
- Redact authorization headers, keys, tokens, prompts, and sensitive settings in logs/errors.
- Pin or constrain dependency versions and review the final dependency list.

### 17.2 Threat considerations

| Threat | Mitigation |
|---|---|
| Prompt injection through user/provider text | Agents receive normalized structured fields; policy controls all actions |
| LLM invents ID or metrics | Schema, candidate-ID validation, templated verified explanation |
| Stale decision applied | Snapshot-version check before authorization |
| Secret disclosure | Server-side settings, redaction, no client-side API calls |
| Malformed provider geometry/data | Strict validation and deterministic fallback |
| Resource exhaustion | Bounded route candidates, input limits, caching, timeouts, small crew |
| Misleading safety claim | Controlled terminology and prominent disclaimer |

Authentication and multi-tenant isolation are outside the MVP because no durable user/company data is stored.

## 18. Observability and audit events

Use Python structured logging with a per-workflow `correlation_id`, `scenario_id`, `snapshot_id`, and optional `decision_id`.

Record high-level events for:

- scenario/journey accepted or rejected;
- provider request success/failure/fallback and elapsed time;
- thermal snapshot metadata;
- baseline/candidate count and calculated summary metrics;
- material-change result;
- CrewAI start/success/failure without hidden reasoning;
- deterministic fallback activation;
- action and selected ID;
- policy acceptance/rejection reason codes;
- action application and total workflow duration.

Do not record credentials, authorization headers, full prompts, chain-of-thought, or unnecessary personal data. UI activity logs are generated from safe `OperationalEvent` objects rather than raw server logs.

## 19. Performance and resource budget

The Hugging Face Space is a constrained single process. The MVP therefore uses:

- a remote LLM rather than hosting a model;
- one small three-role crew invocation only when a decision is needed;
- bounded delivery search and a maximum of three primary demo route alternatives;
- in-memory caching within a scenario;
- concurrent independent provider calls where safe;
- no background queue, broker, worker cluster, or database;
- lazy creation of external clients and reusable HTTP connection pools.

Provisional performance targets for demo mode:

- initial UI load: under 5 seconds on a warm Space;
- deterministic route calculation/selection: under 2 seconds for fixed scenarios;
- full decision with remote providers: target under 20 seconds, followed by fallback on configured timeout;
- UI remains responsive and displays progress/status during external calls.

These are engineering targets, not contractual service-level objectives.

## 20. Deployment architecture

```text
Hugging Face Gradio Space (single Python process)
├── app.py / Gradio UI
├── application services and in-memory session state
├── deterministic engines, optimizers and policy
├── CrewAI adapter and fallback strategy
├── repository demo/cached JSON
└── outbound HTTPS
    ├── FortyGuard API
    ├── routing provider API
    └── remote LLM API
```

Deployment characteristics:

- one build artifact/repository;
- no database migrations or infrastructure dependencies;
- Space Secrets provide external credentials;
- demo mode is the startup-safe default when credentials are absent;
- readiness is demonstrated by loading validated scenario data and constructing the Gradio app;
- the README documents local and Space configuration.

## 21. Testing architecture

### 21.1 Test pyramid

**Unit tests (largest layer):**

- Pydantic models and invalid boundaries;
- thermal normalization, missing components, monotonicity and thresholds;
- segment matching, aggregation and high-heat minutes;
- delivery constraints, costs, ranking and no-improvement path;
- pedestrian preference weights and detour rule;
- action schema and every policy rejection reason;
- deterministic fallback behavior.

**Integration tests:**

- Delivery scenario → mock providers → exposure → optimizer → decision → policy → active plan;
- Pedestrian journey → demo routes → exposure → preference optimizer → decision → policy;
- thermal-change snapshots and stale-decision rejection;
- CrewAI tools with mocked structured responses;
- each external-provider fallback.

**UI smoke/acceptance tests:**

- all tabs load and demo/reset actions work;
- source/freshness/fallback labels are accurate;
- metric comparison and event sequence match service output;
- invalid input yields safe actionable errors;
- terminology contains no unsupported health/safety claim.

### 21.2 Test isolation

Default automated tests use mock HTTP and mock/fallback agent outputs. No unit/integration test requires a live API, API key, external LLM, network connection, or Gradio browser.

### 21.3 Release gate

Release requires:

- all deterministic and integration tests passing;
- no open P0 defect;
- primary demo flows passing with all external providers disabled;
- secrets/log review complete;
- Product, Business, and Technical Lead sign-off.

## 22. Traceability to the implementation backlog

| Architecture area | Primary backlog tasks |
|---|---|
| Scope, scenarios, weights, disclaimers | HF-01 |
| Runtime skeleton and settings | HF-02 |
| Domain contracts and scenario validation | HF-03 |
| Provider ports/adapters and fallbacks | HF-04 |
| Risk and exposure model | HF-05 |
| Delivery constraints and baseline | HF-06 |
| Delivery optimizer | HF-07 |
| Delivery application/replan workflow | HF-08 |
| Delivery UI | HF-09 |
| Pedestrian optimizer/service | HF-10 |
| Pedestrian UI | HF-11 |
| CrewAI, typed decisions and policy | HF-12 |
| Cross-mode agent/replan integration | HF-13 |
| Construction demonstration | HF-14 |
| UI composition and architecture view | HF-15 |
| Reliability, security and observability | HF-16 |
| Automated/manual verification | HF-17 |
| Space deployment | HF-18 |
| Demo/release sign-off | HF-19 |

---

# 23. Architecture Decision Records

Each ADR is binding for the MVP unless superseded in writing. Status values are `Accepted`, `Superseded`, or `Deferred`.

## ADR-001 — Use a modular monolith

**Status:** Accepted  
**Decision:** Deploy all UI, services, engines, agents, policies, and in-memory state in one Python application while enforcing internal module boundaries.  
**Rationale:** The four-day schedule and single-Space target do not justify distributed infrastructure. A modular monolith minimizes operational failure points while preserving replaceable components.  
**Consequences:** Simple deployment and debugging; scaling is process-level; module boundaries require code-review discipline.  
**Rejected:** Microservices, Kubernetes, Kafka, Celery, Redis.

## ADR-002 — Use Python 3.11+ and Gradio

**Status:** Accepted  
**Decision:** Implement the backend and UI in Python 3.11+ with Gradio.  
**Rationale:** Matches the brief, CrewAI ecosystem, data/optimization libraries, and Hugging Face deployment model.  
**Consequences:** Fast single-language implementation; rich custom frontend behavior is limited but unnecessary for MVP.

## ADR-003 — Use ports and adapters for thermal and routing providers

**Status:** Accepted  
**Decision:** Business services depend on `ThermalProvider` and `RoutingProvider` protocols, not concrete APIs.  
**Rationale:** FortyGuard/routing failures must not break deterministic demos, and provider payloads must not leak through the application.  
**Consequences:** Requires normalized DTO mapping; enables live/mock switching and offline testing.

## ADR-004 — Make FortyGuard the primary live thermal source

**Status:** Accepted  
**Decision:** `FortyGuardThermalProvider` is the primary live adapter; mock/cached providers exist only for reliability and tests.  
**Rationale:** The product value and hackathon case require FortyGuard data to influence the decision, not decorate the UI.  
**Consequences:** Exposure/scoring consumes normalized FortyGuard output; UI must disclose fallback status.

## ADR-005 — Keep thermal exposure deterministic and non-medical

**Status:** Accepted  
**Decision:** Calculate explicit normalized relative thermal risk and duration-weighted exposure in Python.  
**Rationale:** Reproducibility, testability, explainability, and safe claims require deterministic logic.  
**Consequences:** Thresholds/weights must be documented and versioned; the LLM cannot calculate or reinterpret the score.

## ADR-006 — Normalize cost terms before weighted optimization

**Status:** Accepted  
**Decision:** Normalize time, distance, exposure, delay, and priority terms using documented logic before applying weights.  
**Rationale:** Raw metrics have incompatible units and magnitudes; unnormalized addition would make weights misleading.  
**Consequences:** Candidate-set/reference normalization becomes part of versioned engine behavior and unit tests.

## ADR-007 — Prefer bounded deterministic search; use OR-Tools only if needed

**Status:** Accepted  
**Decision:** Generate a small deterministic set of delivery alternatives with bounded enumeration/heuristics; add OR-Tools only if fixed scenarios need time-window/sequence support that simple code cannot provide reliably.  
**Rationale:** Avoid unnecessary VRP complexity within four days.  
**Consequences:** Suitable for the single-driver 4–6 stop demo; not a production fleet optimizer.

## ADR-008 — Use three purposeful CrewAI roles

**Status:** Accepted  
**Decision:** Use Heat Analyst, Operations Optimization, and Decision Supervisor roles behind typed tools.  
**Rationale:** Demonstrates agentic observe/evaluate/decide behavior with clear responsibility and manageable latency.  
**Consequences:** No extra agents unless they own a distinct required capability; agent conversation is not the application state machine.

## ADR-009 — Keep the application workflow deterministic

**Status:** Accepted  
**Decision:** Python services own workflow sequence and state; CrewAI is invoked as a bounded decision component.  
**Rationale:** Free-form agent workflows are harder to recover, test, and reproduce during judging.  
**Consequences:** Agents cannot call arbitrary APIs or mutate application state.

## ADR-010 — Validate every agent decision through schema and policy

**Status:** Accepted  
**Decision:** Pydantic validates output shape; `ActionPolicyValidator` validates action authorization, snapshot, candidate IDs, constraints, and improvement rules.  
**Rationale:** LLM output is untrusted and business constraints are mandatory.  
**Consequences:** An agent recommendation may be rejected; only accepted `PolicyResult` objects reach the executor.

## ADR-011 — Support no-action as a first-class outcome

**Status:** Accepted  
**Decision:** `KEEP_CURRENT_PLAN` and `NO_ACTION` are valid outcomes whenever no permitted alternative provides material improvement.  
**Rationale:** Autonomous behavior should respond to evidence, not force visible plan changes.  
**Consequences:** Demo scenarios/test suite must cover both change and no-change paths.

## ADR-012 — Provide deterministic fallbacks for every external dependency

**Status:** Accepted  
**Decision:** Use cached/mock thermal snapshots, demo route geometry, and a deterministic candidate-selection strategy when live providers fail.  
**Rationale:** Judging reliability is a P0 requirement.  
**Consequences:** Fallback output must be conspicuously labelled; the app remains functional offline.

## ADR-013 — Use in-memory/session state and repository scenario files

**Status:** Accepted  
**Decision:** Store static demo scenarios as JSON and active state in Gradio session/in-memory objects; do not add a database.  
**Rationale:** The MVP needs reproducible temporary state, not durable multi-user records.  
**Consequences:** Restart loses session state; no migrations/backups; production persistence is deferred.

## ADR-014 — Deploy as one Hugging Face Gradio Space

**Status:** Accepted  
**Decision:** Package the project as a single Space using outbound APIs for thermal, routing, and LLM services.  
**Rationale:** Matches the brief and minimizes operations work.  
**Consequences:** Must respect Space memory/startup limits; remote dependencies require timeouts/fallbacks.

## ADR-015 — Use a remote, externally configured LLM

**Status:** Accepted  
**Decision:** Configure model/base URL/key through environment settings and do not host a model in the Space.  
**Rationale:** Reduces image size, RAM, startup time, and provider coupling.  
**Consequences:** Network latency/failure remains; deterministic fallback is mandatory.

## ADR-016 — Use structured high-level events, not chain-of-thought

**Status:** Accepted  
**Decision:** Record/display safe lifecycle events and concise metric-based explanations only.  
**Rationale:** Users need auditability, not private reasoning or prompt content.  
**Consequences:** UI timelines are generated from typed events; raw CrewAI reasoning is never exposed.

## ADR-017 — Make data freshness part of the domain

**Status:** Accepted  
**Decision:** Every thermal snapshot carries source, observation/forecast time, retrieval time, and `LIVE`/`CACHED`/`SIMULATED` status.  
**Rationale:** Prevents stale/demo data from being misrepresented as current.  
**Consequences:** Provider mapping, caching, UI, tests, and logs must preserve metadata.

## ADR-018 — Isolate Construction as a demo-only module

**Status:** Accepted  
**Decision:** Use fixed tasks/slots and simplified deterministic scheduling behind a separate service/tab.  
**Rationale:** Shows shared-core extensibility while protecting Delivery and CoolRoute delivery.  
**Consequences:** No integrations, workforce records, dependency scheduling, or production claims; it is first to de-scope.

## ADR-019 — Keep UI free of business logic

**Status:** Accepted  
**Decision:** Gradio callbacks delegate to services and render returned view models.  
**Rationale:** Prevents inconsistent metrics between modes and preserves engine testability.  
**Consequences:** Additional mapping/view-model code is acceptable; calculations must never be duplicated in charts.

## ADR-020 — Treat configuration as versioned decision input

**Status:** Accepted  
**Decision:** Optimization weights, thresholds, constraints, and preference profiles are validated settings and their version accompanies snapshots/results.  
**Rationale:** Results are explainable only if the active policy configuration is known.  
**Consequences:** Configuration changes invalidate affected cache entries and create a new decision context.

## ADR-021 — Reject stale decisions with optimistic snapshot checks

**Status:** Accepted  
**Decision:** The policy layer compares the decision’s snapshot/candidate-set IDs to current session state before action.  
**Rationale:** A slow LLM response must not apply an option evaluated against older thermal data.  
**Consequences:** Stale responses are logged and the workflow may request reevaluation.

## ADR-022 — Keep automated tests independent of live APIs

**Status:** Accepted  
**Decision:** Unit and integration suites use provider doubles and mocked CrewAI responses/fallbacks. Live checks are optional manual smoke tests.  
**Rationale:** Tests must remain fast, repeatable, inexpensive, and credential-free.  
**Consequences:** Adapter contract tests must adequately represent vendor response/error cases.

## ADR-023 — Defer production-scale concerns

**Status:** Deferred  
**Decision:** Defer authentication, PostgreSQL, multi-company tenancy, background workers, real-time GPS, turn-by-turn navigation, mobile clients, ERP/construction integrations, and production SLAs.  
**Rationale:** They do not prove the MVP’s central hypothesis and cannot be delivered safely in four days.  
**Consequences:** Revisit architecture before production; do not present the hackathon system as production-ready.

---

# 24. Architecture conformance checklist

Before merging a feature, reviewers answer:

- Does the change keep calculations and hard constraints outside CrewAI and Gradio?
- Does external data pass through a port and strict model?
- Does every thermal result preserve source/freshness timestamps?
- Can the feature execute with mock/fallback providers?
- Does an action pass schema validation and policy authorization before state mutation?
- Is the selected candidate linked to the current snapshot/configuration version?
- Does the explanation use verified metrics and safe terminology?
- Are secrets, prompts, and hidden reasoning absent from UI/logs?
- Are deterministic tests included and network-independent?
- Does the change remain within the two P0 modes or fixed construction demo?

Any “no” requires correction or a new ADR explicitly superseding the relevant decision.

# 25. MVP architecture acceptance criteria

The architecture is successfully implemented when:

1. Delivery and CoolRoute use the same provider contracts and exposure engine.
2. FortyGuard/live or mock thermal changes visibly alter deterministic metrics and can alter rankings.
3. Every candidate is calculated and constraint-checked before CrewAI receives it.
4. Every agent/fallback decision is Pydantic-validated, policy-authorized, and snapshot-consistent before application.
5. Both primary workflows demonstrate selection, measurable comparison, replanning, and no-action behavior.
6. All provider failures degrade to clearly labelled deterministic demo behavior.
7. The app runs as one Hugging Face Gradio Space without a database.
8. Tests verify the deterministic core without network or LLM access.
9. Logs and UI disclose sources/fallbacks without exposing secrets or private reasoning.
10. Construction remains isolated, fixed-data, and removable without affecting P0 workflows.
