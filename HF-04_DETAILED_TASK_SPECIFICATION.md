# HF-04 — Thermal and Routing Provider Abstractions with Reliable Fallbacks

**Status:** Ready for implementation  
**Priority:** P0 — blocking  
**Planned duration:** 4 hours  
**Delivery day:** Day 1  
**Dependencies:** HF-03  
**Blocks:** HF-05, HF-08, HF-10, HF-16

## 1. Objective

Provide replaceable asynchronous adapters for live FortyGuard thermal data and route data while guaranteeing that both P0 demonstrations work with no network or credentials. Providers normalize and validate external input; they do not calculate risk/exposure, rank routes, choose an action, own session state, or render UI.

The public outputs of this task are the existing typed `ThermalSnapshot` and `RoutePlan` domain models, plus a safe typed provider-status result. No vendor payload may cross the provider boundary.

## 2. Architectural constraints

- Follow the ports-and-adapters dependency rule: services depend on provider protocols, and adapters depend on protocols plus domain models. Neither UI nor engines may import a concrete adapter or make HTTP calls.
- Provider methods are `async`; callers must not need to know whether an adapter uses HTTP or repository fixtures.
- Parse every external response into strict Pydantic/domain models before it is returned. Treat vendor data as untrusted.
- Credentials are supplied only through `Settings`/environment secrets. They must never appear in source, exceptions, status objects, logs, or tests.
- Use settings already owned by HF-02: resolved thermal mode, routing provider, timeout values, route-alternative limit, and configuration version. Do not add a second settings mechanism.
- Live FortyGuard operation additionally requires `FORTYGUARD_API_KEY`, an absolute HTTPS `FORTYGUARD_BASE_URL`, and `FORTYGUARD_INTEGRATION_ENABLED=true`. The flag may be enabled only after the endpoint and response mapping have been approved.
- Caching, correlation IDs, event-history ownership, workflow orchestration, and UI rendering are deferred to HF-08/HF-16. This task supplies a status value that those layers can record and display.
- A provider must not perform thermal scoring, route ranking, constraint checks, delivery stop-order optimization, or agent/policy work.

## 3. Required file layout

Create or populate only these HF-04 files (small private helpers may live beside the adapter that uses them):

```text
src/providers/
├── factory.py
├── status.py
├── thermal/
│   ├── __init__.py
│   ├── base.py
│   ├── fortyguard.py
│   └── mock.py
└── routing/
    ├── __init__.py
    ├── base.py
    ├── external.py
    └── demo.py
tests/unit/
├── test_thermal_providers.py
├── test_routing_providers.py
└── test_provider_factory.py
```

`external.py` may expose an explicitly unavailable/not-configured live routing adapter until a supported vendor contract is selected. Its failure path must still conform to the routing fallback behavior. Do not invent a routing vendor URL, request schema, or API key format.

## 4. Public provider contracts

Use `typing.Protocol` (or an equivalent structural interface) and keep its imports limited to domain transfer types.

```python
class ThermalProvider(Protocol):
    async def get_conditions(
        self, coordinates: list[Coordinate], interval: TimeInterval
    ) -> ThermalSnapshot: ...

    async def get_heatmap(self, area: GeoArea, at: datetime) -> ThermalSnapshot: ...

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

If `GeoArea` is not established by HF-03, introduce a small immutable, validated domain value object in the least-coupled location agreed with the TL; it must not be a raw bounding-box dictionary. `get_heatmap` may delegate to the same normalized snapshot path as `get_conditions` for the MVP, but it must retain the public contract.

Contract rules:

- Reject empty coordinate requests, invalid intervals, non-positive alternatives, and alternative counts over `Settings.route_alternative_count` with safe actionable validation errors.
- A returned thermal snapshot has a stable ID, non-empty conditions, provider/source name, observation time, retrieval time, and explicit `DataFreshness`.
- A returned route has stable candidate and segment IDs, validated contiguous geometry, positive distance/duration, and the requested `RouteMode`; it contains no thermal metric or rank.
- The live adapter must honor the caller's requested coordinates and time interval. It must not silently return fixture data as if it were live.
- Provider-specific exceptions must be normalized to a small safe exception hierarchy. HTTP body text, authorization headers, and vendor payloads are never included in exception messages.

## 5. Status and failure contract

Define an immutable `ProviderStatus` (or equivalent) owned by `src.providers.status` with at least:

| Field | Requirement |
|---|---|
| `provider` | Logical provider name, for example `fortyguard`, `mock_thermal`, or `demo_routing`. |
| `resource` | `thermal` or `routing`. |
| `outcome` | `live`, `fallback_cached`, `fallback_simulated`, `demo`, or `failed`. |
| `summary` | Safe, concise user-displayable text; no raw HTTP/vendor content. |
| `attempts` | Positive bounded count. |
| `elapsed_ms` | Non-negative elapsed time. |
| `fallback_reason` | A bounded reason code, present for fallback/failed outcomes. |

The adapter/factory returns the normalized data with this status using a small generic result wrapper or a documented paired return type. Services must be able to obtain both without inspecting adapter internals. The status is input to later `OperationalEvent` creation, not a replacement for the application event log.

Use these exact summaries for UI consistency:

| Condition | Outcome | Summary |
|---|---|---|
| Live FortyGuard retrieval succeeds | `live` | `Live thermal data` |
| FortyGuard fails and a committed cached snapshot is suitable | `fallback_cached` | `Cached thermal data` |
| FortyGuard fails and the fixture snapshot is simulated | `fallback_simulated` | `Simulated thermal data` |
| Live routing fails or is unavailable | `demo` | `Demo route geometry` |

Fallback order is deterministic:

1. When live thermal mode is selected, attempt FortyGuard with bounded retries.
2. On timeout, connection failure, non-success response, response-size breach, JSON parse failure, or validation failure, use a matching committed cached snapshot when one exists.
3. Otherwise use the matching committed simulated snapshot.
4. If both fallback sources are structurally invalid or unavailable, raise a safe provider error with a `failed` status; never manufacture values.
5. For routing, attempt the configured live adapter only when configured. On any live/unavailable-adapter failure, use matching scenario-specific routes from `DemoRoutingProvider`.

When cached data is served as fallback, preserve its original observation time and data values, set its freshness to `CACHED`, set a new retrieval time for the fallback retrieval, and make every contained `ThermalCondition` match the snapshot provenance. Fixture data explicitly designated `SIMULATED` remains simulated. A fallback snapshot receives a distinct, stable ID derived from the source snapshot and fallback mode so it cannot be confused with the original live request.

## 6. Thermal adapters

### 6.1 `FortyGuardThermalProvider`

- Use one injectable async HTTP-client abstraction so unit tests can supply a fake transport; do not make network calls in tests.
- Read the API key from `SecretStr` only when building the server-side authorization header. Do not serialize the settings object.
- Apply `Settings.providers.thermal_timeout_seconds`, a finite response-size limit, and a small fixed retry budget. Retry only transient timeout/connection/5xx failures; do not retry authentication, validation, or malformed-response errors.
- Map the documented FortyGuard response fields into the supported optional thermal measures: temperature, apparent temperature, heat index, and wet-bulb temperature when supplied. Unsupported/missing measures remain `None`; a condition with no supported measure is invalid.
- Normalize coordinates and timestamps, build a snapshot with `source="fortyguard"` and `freshness=LIVE`, and record retrieval time at response handling.
- Validate that response coordinates correspond to the request within a documented tolerance and that timestamps are within the requested interval or explicitly labelled forecast data. Reject duplicate/invalid points.
- Do not add fabricated values, medical conclusions, risk scores, route IDs, or vendor response fields to domain models.

The exact FortyGuard endpoint and response-field mapping must be taken from the approved integration documentation/configuration at implementation time. If that contract is unavailable, leave `FORTYGUARD_INTEGRATION_ENABLED=false`; resolved auto mode remains demo and explicit live mode fails fast. Do not guess an endpoint.

### 6.2 `MockThermalProvider`

- Depend only on `ScenarioRepository` and typed domain models; it never reads environment secrets or uses HTTP.
- Return the initial fixture snapshot for a normal request and the named HF-01 hotspot-change snapshot when explicitly requested through a documented scenario/snapshot selector.
- Select only snapshots whose scenario, requested coordinates/area, and relevant time window are compatible. Reject an unknown selector rather than returning unrelated data.
- Return immutable copies with fixture provenance intact and `ProviderStatus` summary `Simulated thermal data` (or `Cached thermal data` only for a fixture explicitly designated cached).

## 7. Routing adapters

### 7.1 `DemoRoutingProvider`

- Load only through `ScenarioRepository`; never return raw JSON dictionaries.
- For pedestrian requests, return the stored alternatives that connect the requested origin and destination, honoring the requested bounded count. The committed demo must expose at least two alternatives whenever the caller requests two or more.
- For delivery requests, return the scenario's stored baseline/candidate route geometry appropriate to the supplied depot, waypoints, and requested mode. Stop-order optimization remains HF-06/HF-07.
- Validate origin, destination, waypoints, mode, IDs, geometry, total distance, and duration before returning. If no fixture matches, raise a safe provider error; do not create straight-line routes.
- Return `ProviderStatus(outcome="demo", summary="Demo route geometry", ...)`.

### 7.2 External routing adapter and fallback wrapper

- Keep all vendor request/response mapping inside `external.py`; no vendor type crosses the boundary.
- Validate any external result exactly as `DemoRoutingProvider` validates a fixture result.
- The factory/wrapper, rather than a service or UI callback, owns the live-routing-to-demo fallback. It must preserve the original failure as a bounded reason code in `ProviderStatus`, not an exposed exception string.
- When a live routing vendor is not approved/configured, return the demo adapter through the factory. This is a normal `demo` outcome, not an error.

## 8. Factory and configuration behavior

Implement a single provider-composition entry point that accepts validated `Settings`, a `ScenarioRepository`, and injectable HTTP-client dependencies. It returns the selected thermal and routing provider façades/wrappers.

| Settings state | Thermal selection | Routing selection |
|---|---|---|
| `DEMO_MODE=true`, or thermal mode resolves to `demo` | Fixture-backed mock adapter | `DemoRoutingProvider` unless a separately approved integration is explicitly enabled |
| Thermal mode resolves to `live` after `FORTYGUARD_INTEGRATION_ENABLED=true` and valid live configuration | FortyGuard with cached/simulated fallback wrapper | Selected routing adapter with demo fallback wrapper |
| Live credentials/provider configuration missing | Safe demo selection at startup | Safe demo selection at startup |

The factory must not read `.env` directly, mutate settings, instantiate Gradio, or cache results globally. Per-scenario cache keys and TTL behavior belong to HF-08/HF-16; provider HTTP client reuse may be implemented without creating shared mutable business state.

## 9. Implementation sequence

1. Define safe provider exceptions, `ProviderStatus`, a result wrapper, and both protocol modules.
2. Implement and test `DemoRoutingProvider` and `MockThermalProvider` entirely from the HF-01 typed repository fixtures.
3. Implement the factory and fallback wrappers so demo mode works before any HTTP adapter exists.
4. Add the injectable FortyGuard HTTP client, bounded retry/timeout/size checks, and strict mapping from approved vendor documentation.
5. Add the external-routing seam and ensure its unavailable/error path returns validated demo routes.
6. Add tests for provenance mutation during fallback, safe status text, and provider replacement without service/UI imports.
7. Run the offline test suite and verify that no test requires network access, credentials, Gradio, or CrewAI.

## 10. Required tests

All tests use fake/injectable HTTP transports and committed fixtures. They must not call a live API or require credentials.

### Thermal tests

- A valid mocked FortyGuard response maps to a `LIVE` `ThermalSnapshot` with normalized measures, request-compatible coordinates/times, matching condition provenance, retrieval time, and `Live thermal data` status.
- Timeout/connection/5xx failures retry only within the configured bound and then choose cached, then simulated, data in that order.
- 4xx authentication errors, oversized responses, invalid JSON, no-supported-measure conditions, invalid coordinates, duplicate points, and schema errors never receive a false live label; verify the applicable fallback or safe failure.
- A fallback snapshot preserves values/original observation time, has internally consistent condition provenance, a distinct fallback ID, correct freshness, and a bounded reason code.
- The named hotspot-change selector returns the expected committed changed snapshot; unknown selectors fail safely.
- Statuses, errors, and captured logs do not contain test API keys, authorization headers, raw body text, or full settings representations.

### Routing tests

- Fixture-backed delivery and pedestrian requests return typed `RoutePlan` values with requested mode, stable IDs, contiguous geometry, positive totals, and `Demo route geometry` status.
- Invalid coordinates, unsupported mode, excessive/zero alternative count, unmatched endpoints/waypoints, malformed geometry, and wrong fixture totals fail with actionable safe errors.
- Live routing timeout/error/unavailable adapter returns matching validated demo routes, not a partial live result.
- Routing outputs contain no thermal scores, exposure, ranking, or selected-route decision.

### Boundary/factory tests

- Swapping mock/live/failing provider implementations through the factory changes no service, engine, or UI import/call site.
- Resolved demo mode starts with no credentials; explicit invalid live settings remain rejected by HF-02 settings validation.
- Provider modules do not import Gradio, CrewAI, service orchestration, optimizers, or UI modules.

## 11. Acceptance criteria

HF-04 is complete only when:

1. Services can depend on asynchronous `ThermalProvider` and `RoutingProvider` contracts without referencing FortyGuard, a routing vendor, fixtures, or HTTP details.
2. All provider outputs are validated normalized domain models with stable IDs; no vendor payload, raw dictionary, or thermal ranking crosses the boundary.
3. FortyGuard success produces correctly labelled live thermal data; all failed/invalid live paths follow the deterministic cached-then-simulated order and cannot mislabel data as live.
4. Demo routing returns scenario-specific, validated delivery and pedestrian routes, and every live-routing failure degrades to `Demo route geometry`.
5. The returned provider result contains a safe typed status suitable for later event logging and UI display, with no credentials, raw response data, or hidden reasoning.
6. Demo mode starts and both provider paths work with no network, API key, Gradio, or CrewAI dependency.
7. Unit tests cover success, retry/failure fallback, mapping validation, status/provenance labels, fixture selection, routing fallback, and secret redaction using mocked HTTP only.

## 12. Explicitly out of scope

- Thermal-risk, route-exposure, high-heat-minute, material-change, or scoring calculations (HF-05).
- Delivery feasibility, stop sequencing, candidate ranking, or constraint enforcement (HF-06/HF-07).
- Workflow snapshots, per-scenario caching/TTL, event-history persistence, state mutation, or replanning orchestration (HF-08/HF-16).
- CrewAI, agent tools, action policy, and deterministic action selection (HF-12/HF-13).
- Gradio callbacks, maps/charts, display formatting, or user-visible event timelines (HF-09/HF-11/HF-15).
- A guessed or undocumented external routing integration, database storage, GPS/navigation, or production-scale provider operations.

## 13. Definition of done and handoff

- Provider protocols, adapters, factory, safe statuses/exceptions, and offline tests are implemented in the documented modules.
- The entire application can construct fixture providers and execute both P0 data paths without external credentials.
- `python -m pytest`, `ruff check src tests`, and `ruff format --check src tests` pass without network access.
- HF-05 receives normalized, provenance-complete `ThermalSnapshot` and typed `RoutePlan` values. HF-08/HF-10 receive provider results plus safe status values, while retaining ownership of caching, workflow events, and presentation.
