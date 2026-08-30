# HeatFlow AI — Four-Day Implementation Backlog

## Purpose and delivery target

Build a hackathon-ready, deployable MVP that proves one claim:

> HeatFlow uses FortyGuard thermal intelligence to change delivery and pedestrian route decisions through deterministic scoring, constrained optimization, and validated CrewAI orchestration.

**Working modes (P0):** Delivery Fleet and CoolRoute (pedestrian).
**Demo-only mode (P2):** Construction scheduling with fixed scenarios.
**Deployment target:** One Hugging Face Gradio Space, no database and no microservices.

### Scope guardrails

- Model **relative environmental thermal exposure**, never medical risk or safety outcomes.
- The LLM/CrewAI never calculates distances, thermal scores, constraints, or route geometry.
- Only code may enforce business constraints and authorize an action.
- All external services must have clearly labelled demo/cache fallbacks.
- Do not build GPS tracking, navigation, workforce management, authentication, billing, or real construction integration.

## Team roles

| Role | Accountability |
|---|---|
| Product Manager (PM) | Demo narrative, acceptance decisions, scope protection, user-visible wording |
| Business Owner (BO) | Value/KPI validity, operational constraints, priorities and success sign-off |
| Technical Lead (TL) | Architecture, integration sequencing, quality gates and deployment |
| Backend/Optimization Engineer (BE) | Domain, providers, risk/exposure engines, optimizer and policies |
| AI Engineer (AIE) | CrewAI tools/crew, structured decisions, deterministic fallback |
| UI Engineer (UIE) | Gradio workflow, maps/charts, scenario state and accessible presentation |
| QA/DevOps Engineer (QA) | Tests, failure drills, secrets/configuration and Space deployment |

One person may cover multiple roles; the **Owner** identifies the person accountable for a task.

## Delivery plan at a glance

| Day | Outcome | Must pass before moving on |
|---|---|---|
| 1 | Runnable shared core with deterministic demo data | Thermal/exposure tests pass; app launches without API keys |
| 2 | End-to-end Delivery Fleet demo | Baseline vs optimized delivery plan and constrained decision work |
| 3 | End-to-end CoolRoute plus agent/replanning and construction demo | Preference-driven selection and validated actions work |
| 4 | Judge-ready UI, resilience, tests and deployment | Full scripted demo works with all providers unavailable |

## Global definition of done

A task is complete only when its code is reviewed by the TL, its stated acceptance criteria are demonstrable, and it does not move core rules into the UI or LLM prompt. All user-facing claims must say **modeled thermal exposure**. API keys must be supplied only through environment variables/Hugging Face Secrets and must never be logged or committed.

---

# Day 1 — Foundation and deterministic heat intelligence

## HF-01 — Lock the MVP contract and demo scenarios

**PrLock the MVP contract and demo scenarios

**Priority:** P0  
**Owner:** PM (accountable), BO and TL (approvers)  
**Estimate:** 2 hours  
**Depends on:** None

**Description:** Convert the brief into a one-page build contract and select fixed demo scenarios that reliably produce visible trade-offs. Freeze all out-of-scope items for the four-day period.

**Specification:**

- Define one single-driver delivery scenario with depot, 4–6 stops, priorities, service times, and at least one deadline.
- Define one pedestrian origin/destination with three stored candidate routes.
- Define an initial thermal snapshot and a changed snapshot that makes a different valid option preferable.
- Define the construction scenario as fixed data only.
- Set initial business defaults: maximum extra delivery time, maximum detour percentage, material-improvement threshold, risk thresholds, and `Balanced`/`Cooler`/`Faster` weights.
- Write approved UI wording for limitations: no medical advice, simulated inputs where applicable, and modeled results.

**Acceptance criteria:**

- A product decision record lists each scenario, expected selected option before/after change, and expected KPI direction.
- BO approves constraints and weights; PM explicitly rejects out-of-scope requests.
- Every demo result can be reproduced from repository data without an external API.

**Deliverables:** `docs/mvp-contract.md`, JSON scenario data, approved disclaimer text.

## HF-02 — Create project skeleton, configuration, and quality baseline

**Priority:** P0  
**Owner:** TL  
**Estimate:** 3 hours  
**Depends on:** HF-01

**Description:** Establish a small, maintainable Python application structure that can run locally and in a Hugging Face Space.

**Specification:**

- Create the agreed `src/domain`, `providers`, `engines`, `services`, `agents`, `policies`, `ui`, `data`, and `tests` layout.
- Add Python 3.11+ dependency definitions and a minimal `app.py` that starts Gradio.
- Implement typed settings with `pydantic-settings`; support `THERMAL_DATA_MODE`, `DEMO_MODE`, provider keys, LLM settings, route limits, delay limits and preference weights.
- Add `.env.example`, `.gitignore`, logging configuration, formatter/linter/test commands, and a concise local-run README section.
- Default to demo mode when required credentials are absent.

**Acceptance criteria:**

- `python app.py` starts a placeholder Gradio app using no secrets.
- Settings reject invalid numeric limits and never print secrets.
- A fresh clone has documented install/run/test commands.

**Deliverables:** application skeleton, dependency file, config module, `.env.example`, README bootstrap instructions.

## HF-03 — Implement domain models, enums, and scenario repositories

**Priority:** P0  
**Owner:** BE  
**Estimate:** 3 hours  
**Depends on:** HF-02

**Description:** Make the shared business vocabulary typed, validated and independent of UI/provider code.

**Detailed specification:** [HF-03 detailed specification](HF-03_DETAILED_TASK_SPECIFICATION.md)

**Specification:**

- Implement Pydantic models for `ThermalCondition`, `RouteSegment`, `RoutePlan`, `DeliveryStop`, `DeliveryPlan`, `PedestrianJourney`, `ConstructionTask`, and `AgentDecision`.
- Add enums for data freshness/source, route mode, preference, action types, priority and indoor/outdoor classification.
- Require thermal metadata: source, observation/forecast timestamp, retrieval timestamp and freshness (`live`, `cached`, `simulated`).
- Store demo scenarios in versioned JSON files and validate them during loading.
- Keep optional thermal measures optional; retain enough coordinates/time information to score segments.

**Acceptance criteria:**

- Invalid coordinates, negative durations, unknown actions and malformed scenario files fail with actionable validation errors.
- Every route and thermal snapshot used by the UI has freshness metadata.
- Domain tests run without Gradio, CrewAI or network access.

**Deliverables:** domain package, validated repositories, unit tests for validation/loading.

## HF-04 — Build thermal and routing provider abstractions with reliable fallbacks

**Priority:** P0  
**Owner:** BE  
**Estimate:** 4 hours  
**Depends on:** HF-03

**Description:** Isolate FortyGuard and routing implementations so live integrations can be used without making the demo dependent on them.

**Detailed specification:** [HF-04 detailed specification](HF-04_DETAILED_TASK_SPECIFICATION.md)

**Specification:**

- Define asynchronous, vendor-neutral `ThermalProvider` and `RoutingProvider` ports that return only validated domain models.
- Implement a FortyGuard adapter with bounded timeout/retry behavior, strict response mapping, safe errors, and server-side credentials only.
- Implement fixture-backed thermal and routing adapters; select the initial or named changed snapshot deterministically.
- Validate external route geometry, stable IDs, distance, duration, mode, and requested alternative count before returning it.
- Resolve providers from validated settings. On live failure, use the prescribed cached-then-simulated thermal fallback or scenario-specific demo routes, and emit a safe typed status.
- Preserve source, freshness, observation time, retrieval time, and fallback reason end-to-end; never present fallback data as live.

**Acceptance criteria:**

- Replacing a provider does not require service, engine, or UI changes.
- A successful FortyGuard response produces a normalized `LIVE` snapshot; malformed, oversized, or incomplete responses are rejected and follow the fallback path.
- A failed FortyGuard request yields correctly labelled `CACHED` or `SIMULATED` data with its original observation time, never a false live label.
- A routing failure still produces validated predefined demo routes with a `Demo route geometry` status.
- Provider tests cover successful mapping, invalid response, timeout/error retry and fallback, status redaction, metadata labels, and fixture route selection using mocked HTTP only.

**Deliverables:** provider interfaces/implementations, status events, provider tests.

## HF-05 — Implement deterministic thermal-risk and route-exposure engines

**Priority:** P0  
**Owner:** BE (accountable), BO (formula approver)  
**Estimate:** 4 hours  
**Depends on:** HF-03, HF-04

**Description:** Produce explainable numerical metrics that make heat essential to route ranking.

**Detailed specification:** [HF-05 detailed specification](HF-05_DETAILED_TASK_SPECIFICATION.md)

**Specification:**

- Implement the approved bounded, component-weighted relative-risk formula using only available normalized thermal measures.
- Use the versioned high-heat threshold and approved spatial/time matching tolerances; unscorable data is explicit, never treated as cool.
- Calculate duration-weighted segment exposure, route exposure, and high-heat minutes with traceable sampled conditions.
- Return immutable typed breakdowns that preserve snapshot ID, source, freshness, observation/retrieval times, formula/configuration version, and missing-data status.
- Keep risk/exposure engines pure and deterministic: no provider calls, UI, CrewAI, optimization, policy authorization, or state mutation.

**Acceptance criteria:**

- Higher valid thermal inputs cannot lower risk; longer otherwise-identical segments increase exposure.
- Route exposure equals the sum of scoreable segment exposure; incomplete routes expose their unscored segment IDs/reasons and cannot silently win optimization.
- Repeated identical inputs yield identical risk, matching, exposure, high-heat minutes, and breakdown ordering.
- No LLM/CrewAI, Gradio, HTTP/provider, optimizer, policy, settings-secret, or mutable-session dependency exists in the engines.
- Formula, units, thresholds, matching behavior, configuration version, and non-medical limitation are documented and tested offline.

**Deliverables:** typed risk/exposure DTOs, `thermal_risk` and `route_exposure` engines, formula/matching documentation, offline unit tests.

## Day 1 exit review

TL demonstrates a startable app, validates all demo data, and runs the deterministic test suite. PM confirms terminology and BO confirms that the chosen scenario visibly shows a credible operational trade-off. If this gate fails, pause new features and repair the shared core.

---

# Day 2 — Delivery Fleet MVP

## HF-06 — Create baseline delivery-plan generation and constraint validation

**Priority:** P0  
**Owner:** BE  
**Estimate:** 3 hours  
**Depends on:** HF-03, HF-05

**Description:** Establish the deterministic, auditable baseline and the delivery hard-constraint boundary that HF-07 must use before it ranks alternatives. This task makes constraints executable Python policy, never agent instructions or UI logic.

**Scope and boundaries:**

- Work only with the approved single-driver delivery fixture: fixed depot, five stops, and the stored baseline/candidate route geometry. The baseline is `baseline_plan_id` from the loaded scenario; do not introduce live routing, multi-driver allocation, OR-Tools, candidate search, CrewAI, session mutation, or Gradio work here.
- Accept immutable domain inputs from HF-03 (`DeliveryStop`, `DeliveryPlan`, `RoutePlan`) and the immutable `RouteExposureResult` from HF-05, plus validated `Settings.delivery` and `configuration_version` from HF-02.
- A complete route exposure is required for eligibility. When HF-05 returns `INCOMPLETE`, `total_exposure_risk_minutes` or `high_heat_minutes` is `None`, or `unscored_segment_ids` is non-empty, retain the calculated partial values only as diagnostic fields and reject the plan with a machine-readable incomplete-exposure reason. Never treat missing thermal matches as cool conditions.
- Keep this layer deterministic and side-effect free: no provider, network, LLM, policy-authorizer, cache, event-log, or UI dependency. HF-08 will orchestrate providers/state/events; HF-12 will authorize decisions.

**Implementation specification:**

1. Load and validate the `delivery_cairo_morning` scenario through the repository; resolve `baseline_plan_id`, depot, driver, stop map, and plan route. Reject unknown/missing IDs, duplicate/missing stops, route/stop-order mismatches, or a route that is not continuous instead of repairing fixture data.
2. Build the baseline result from the stored conventional stop order, not from optimizer logic. For every ordered stop, pair the corresponding route segment with its stop, derive arrival from `segment.estimated_end`, derive service start as `max(arrival, earliest_time)`, and derive departure as `service_start + service_duration_minutes`. Record waiting time explicitly. Validate that the next segment starts no earlier than the preceding departure; report an itinerary-timing violation if it does not.
3. Calculate traceable metrics: total route distance and travel duration from segments, total waiting and service duration, final departure, per-stop arrival/service/departure timestamps, lateness minutes, and explicit priority effects. Use UTC internally; presentation conversion belongs to HF-09.
4. Validate each plan against the versioned `Settings.delivery` values from `data/mvp_policy_config.json`; do not duplicate numbers in code, prompts, or UI:
   - every approved stop appears exactly once and all known IDs/depot/driver/route references resolve;
   - arrival/service timing respects every earliest/latest time window, with `max_delivery_delay_minutes` applied consistently to lateness;
   - any critical-priority late or missing stop is ineligible regardless of aggregate score;
   - compared with the baseline, extra travel minutes do not exceed `max_delivery_extra_travel_minutes` and detour percentage does not exceed `max_delivery_detour_percent`;
   - the route has complete, snapshot-consistent exposure provenance before its complete exposure/high-heat totals can be used downstream.
5. Return immutable, typed baseline/validation DTOs suitable for HF-07. They must include plan ID, ordered stop results, route metrics, exposure provenance (`snapshot_id`, source, freshness, observation/retrieval times, configuration version), `valid`/`eligible` status, and a stable ordered tuple of reason codes. Preserve invalid plans for comparison; never silently drop them.
6. Define closed machine-readable reason codes now (names may follow the project enum convention), covering at minimum: unknown reference, stop-set/order mismatch, route discontinuity, itinerary timing inconsistency, early-window wait, latest-window breach, critical-priority breach, max extra-travel breach, max-detour breach, and incomplete exposure. A reason code must identify the violated rule and relevant stop/segment ID in safe structured detail; prose is a UI concern.
7. Expose an explicit baseline/no-change outcome for downstream use: the baseline is eligible when it passes hard constraints, while selection remains `KEEP_CURRENT_PLAN` when no eligible HF-07 alternative clears `material_improvement_percent`. HF-06 must not calculate normalized weighted cost or select/rank an alternative.

**Downstream contract for HF-07/HF-08:**

- HF-07 receives each plan’s timing/constraint result and complete `RouteExposureResult`; it may calculate normalized cost only across the eligible candidate set, but it must not reinterpret these constraints.
- An invalid candidate remains displayable with its reason codes but is never rankable/selectable. Baseline deltas use the validated baseline route totals.
- Preserve `input_snapshot_id`/configuration version in results so HF-08/HF-12 can reject stale decisions. Do not create an `AgentDecision` or `PolicyResult` in this task.

**Acceptance criteria:**

- The approved baseline resolves reproducibly from `baseline_plan_id`; its five stop results expose arrival, wait, service, departure, window status, priority, and traceable aggregate route/exposure metrics.
- Identical scenario, exposure result, and policy configuration inputs produce byte-for-byte equivalent ordered validation output; no network, live API, LLM, or Gradio dependency is needed.
- Boundary tests prove that an arrival exactly at a latest time is valid; a late critical stop, any missing/duplicate stop, inconsistent segment/service chronology, excess extra-travel time, and excess detour each yield the exact stable reason code(s).
- A candidate with incomplete exposure is ineligible even when its scored partial exposure appears favourable; its complete exposure/high-heat totals are not substituted with zero.
- The approved fixture policy is honoured: maximum delay `0`, maximum extra travel `12` minutes, and maximum detour `20%`, sourced through settings rather than hard-coded values.
- The no-improvement contract is testable: with an eligible baseline and no alternative meeting the configured `8%` material-improvement threshold, the downstream action is `KEEP_CURRENT_PLAN` with the baseline retained. No selection logic is added to HF-06.

**Tests:**

- Add offline unit tests for baseline timing (including waiting), every hard-constraint reason code, incomplete-exposure rejection, deterministic ordering, and configuration-driven boundaries.
- Add a fixture-level test confirming the stored delivery baseline includes every approved stop exactly once and remains within the approved delivery limits.
- Run the existing domain, scenario, route-exposure, and new delivery validation tests without credentials or network access.

**Deliverables:** `delivery_constraints`/baseline-validation module, immutable typed timing and validation results, closed reason-code enum/contract, offline unit tests, and a short module docstring or documentation note describing timing semantics and the incomplete-exposure rule.

## HF-07 — Implement constrained heat-aware delivery optimizer

**Priority:** P0  
**Owner:** BE  
**Estimate:** 5 hours
**Depends on:** HF-06

**Description:** Deterministically compare the small, validated delivery-plan set from HF-06 and recommend a replacement only when an eligible alternative materially improves the configured objective. This is an optimizer/ranking boundary, not an agent decision, policy authorization, route provider, or state-update workflow.

**Scope and boundaries:**

- Operate on the approved single-driver, fixed-depot delivery scenario only. Treat the stored `baseline_plan_id` and its 2–3 stored candidate plans as the default MVP candidate set. A bounded deterministic order-generation heuristic may propose new orders only through a routing-provider boundary: the provider returns route geometry/timing, HF-05 scores it, and HF-06 must accept it before HF-07 admits it. Do not fabricate direct-line geometry in the optimizer or add OR-Tools unless the fixed 4–6-stop scenario cannot be supported reliably with the bounded approach.
- Accept the immutable `DeliveryValidationSet`/`DeliveryPlanValidation` outputs from HF-06 and the versioned `Settings.delivery` configuration. HF-07 must not reload providers, calculate thermal risk/exposure, derive stop timing, or reinterpret hard constraints.
- Only HF-06-eligible plans with complete exposure totals (`total_exposure_risk_minutes` and `high_heat_minutes`) participate in normalization, cost calculation, ranking, or recommendation. Keep every other candidate in the returned comparison set with its HF-06 reason codes and diagnostic partial metrics, but give it no selectable cost/rank.
- Stay pure and side-effect free: no network/provider calls, CrewAI, Gradio, session state, event logging, `AgentDecision`, `PolicyResult`, or action execution. HF-08 orchestrates results; HF-12 validates/authorizes any later decision.

**Implementation specification:**

1. Verify one coherent optimization context before scoring: all candidate validation results must use the current `input_snapshot_id` and `configuration_version`, and the baseline must exist and be eligible. If the baseline is absent/ineligible or no candidate is eligible, return a typed non-recommendation with stable exclusion/reason information; never select an alternative against an invalid baseline.
2. Define immutable typed comparison DTOs (for example `DeliveryCandidateComparison` and `DeliveryOptimizationResult`). Each candidate result must include: plan/option ID; eligibility and ordered HF-06 reason codes; raw metrics; complete/partial exposure diagnostics; normalized terms; weighted cost when eligible; deterministic rank when eligible; baseline deltas; `material_improvement_percent`; and snapshot/configuration IDs. Invalid candidates remain visible with `cost=None`, `rank=None`, and exclusion reasons.
3. Use the HF-06 raw metrics exactly as follows for each eligible candidate:
   - travel time = `travel_duration_minutes`;
   - modeled thermal exposure = `total_exposure_risk_minutes`;
   - delivery delay = sum of stop `lateness_minutes`;
   - distance = `total_distance_km`;
   - priority penalty = `priority_penalty`.
   Do not substitute scored partial exposure for a complete total, infer missing values as zero, or recompute any HF-06 validation outcome.
4. Normalize every cost term across the eligible candidate set using documented min-max scaling: `(value - minimum) / (maximum - minimum)`. When all eligible candidates have the same value for a term, assign `0.0` to that term for every candidate. Keep raw and normalized values distinct and test both; raw minutes/distance/exposure must never be summed directly.
5. Calculate lower-is-better weighted cost with the approved `Settings.delivery.cost_weights` keys: `travel_time`, `thermal_exposure`, `delivery_delay`, `distance`, and `priority_penalty`. Validate the weight mapping is finite, non-negative, has positive total, and contains exactly these terms before scoring. Use the versioned config values only—no UI, prompt, or duplicated numeric constants.
6. Rank eligible candidates by `(weighted_cost, plan_id)` ascending, which makes exact ties stable across runs. Do not let candidate generation/input order or an LLM determine a tie. The baseline participates in the rank and is the comparison reference, not an automatically selected replacement.
7. Calculate every candidate’s stored-baseline delta using raw values: distance, travel time, total delay, priority penalty, complete modeled exposure, high-heat minutes, and constraint/eligibility changes. Support an optional eligible `active_plan_id` as the material-improvement reference for re-evaluation; expose separate reference deltas when it differs from the stored baseline. Compute objective improvement only for an eligible non-reference candidate as `((reference_cost - candidate_cost) / reference_cost) × 100`. If reference cost is zero, no replacement qualifies; retain the current/reference plan rather than divide by zero.
8. Recommend the lowest-cost eligible non-reference candidate only when its improvement is greater than or equal to `Settings.delivery.material_improvement_percent`; otherwise return an explicit deterministic keep-current recommendation. The optimizer may expose `recommended_plan_id`, `baseline_plan_id`, `reference_plan_id`, and `material_improvement_met`, but must not create an action or claim policy authorization.
9. Preserve source/freshness/observation/retrieval provenance through the HF-06 results and carry `input_snapshot_id` plus configuration version into the optimization result. A later stale-decision check belongs to HF-12, but HF-07 must provide the IDs required for it.

**Downstream contract for HF-08/HF-12:**

- HF-08 receives the complete comparison set, recommended ID or explicit keep-current outcome, objective deltas, and safe exclusion reasons. It may record high-level events, but must not recalculate scores or constraints.
- HF-12/CrewAI may receive only the validated, eligible comparisons and the explicit baseline/no-improvement state. An agent can select among permitted options, but it cannot invent an option, override a rank/constraint, or apply an action.
- Deterministic fallback selection uses this same result: lowest-cost eligible replacement that clears the threshold; otherwise `KEEP_CURRENT_PLAN` after policy validation. The fallback label and action are added downstream, not by HF-07.

**Acceptance criteria:**

- Given identical HF-06 results and configuration, the full comparison output—including eligible ordering, normalized terms, costs, ranks, deltas, and recommendation—is byte-for-byte deterministic and needs no network, API key, LLM, or UI.
- Thermal inputs can change the ranking of otherwise valid candidates. Changing a candidate’s heat exposure without changing its timing/distance changes only the appropriate raw/normalized term and weighted result.
- A candidate with any HF-06 hard-constraint violation, incomplete exposure, wrong snapshot/configuration, or missing metric remains visible but has no rank/cost and cannot win, even if its partial exposure is lower.
- Equal candidate values produce normalized `0.0` for that term; equal final costs use plan ID as the deterministic tie-breaker; a zero-cost baseline safely yields keep-current.
- Stored-baseline deltas cover distance, travel time, exposure, high-heat minutes, delay, priority penalty, and reason/eligibility status; a changed-snapshot run also exposes deltas against its active/reference plan. The selected replacement meets the configured material-improvement threshold (`8%` in the approved fixture); otherwise the result explicitly retains the current/reference plan.
- The returned DTOs contain only verified calculated values and safe reason codes—no CrewAI rationale, hidden reasoning, policy authorization, or mutable state.

**Tests:**

- Add offline unit tests for min-max normalization, all-equal values, weight-map validation, deterministic tie-breaking, zero-baseline-cost handling, and configuration-version/snapshot propagation.
- Test the approved initial, changed-snapshot, and minor-change delivery fixtures: correct heat-driven candidate ordering, expected eligible comparison set, and no-improvement/keep-current behavior where applicable.
- Test deadline, critical-priority, detour, extra-travel, incomplete-exposure, and stale/mismatched-context exclusions received from HF-06; assert each remains displayed yet unranked.
- Test raw baseline deltas and material-improvement boundaries just below, equal to, and above the configured threshold. Run without live providers, network, credentials, CrewAI, or Gradio.

**Deliverables:** deterministic `delivery_optimizer` engine, immutable comparison/result DTOs, documented normalization and material-improvement behavior, offline unit tests, and an HF-07-to-HF-08/HF-12 handoff contract.

## HF-08 — Add delivery service, workflow state, and replan trigger

**Priority:** P0  
**Owner:** TL/BE  
**Estimate:** 4 hours<br>
**Depends on:** HF-04, HF-06, HF-07

**Description:** Implement the deterministic Delivery application-service boundary: load the approved scenario, coordinate provider/engine/optimizer calls, own session-local workflow state, and decide whether a new thermal snapshot merits reevaluation. This task prepares an immutable decision context for HF-12; it does not let Gradio, CrewAI, or this service authorize or apply a plan change.

**Scope and boundaries:**

- Support only the approved `delivery_cairo_morning` fixture, its stored candidate plans, and its declared initial, changed, and minor-change snapshots. Preserve the fixed one-driver/five-stop MVP scope; no database, multi-driver workflow, GPS, background worker, live route search, or UI work.
- Depend on the `ThermalProvider`/`RoutingProvider` ports, repository, HF-05 route-exposure engine, HF-06 validation/baseline service, and HF-07 optimizer. The service may coordinate these components but must not duplicate thermal scoring, timing/constraint validation, normalization, ranking, or material-improvement logic.
- Keep the service independent of Gradio and CrewAI. HF-08 must not construct an `AgentDecision`, call an LLM/crew, decide action prose, authorize a recommendation, or mutate the active plan from an unvalidated recommendation. HF-12 supplies the decision/policy boundary and HF-13 connects its accepted result to plan application.
- Keep all active state in a caller-owned/session-local in-memory `DeliveryWorkflowState` (or equivalent). Do not write user/session data to fixture files, disk, or a database. State and returned results must be typed, immutable at the boundary, and carry `scenario_id`, active-plan ID, snapshot ID, candidate-set/context ID, and configuration version.

**Implementation specification:**

1. Provide explicit application-service commands such as `run_initial(scenario_id)` and `evaluate_thermal_change(state, snapshot_id)` (exact names may follow project conventions). Validate the scenario/snapshot relationship through the repository before provider or engine work. Reject unknown scenario IDs, snapshots outside the scenario, mismatched active plans, and configuration/snapshot context inconsistencies with safe machine-readable service errors.
2. For the initial run, load the approved scenario and retrieve its requested thermal snapshot through the configured thermal-provider boundary. Obtain stored scenario route geometry through the routing boundary when required; provider failures must use the HF-04 deterministic fallback and preserve provider status plus source, freshness, observation time, retrieval time, fallback reason, and snapshot ID. Never relabel cached/simulated data as live.
3. Score every admitted delivery plan against one coherent snapshot with HF-05, then pass the complete exposure results to HF-06 and HF-07. Retain all comparisons, including ineligible candidates and their stable validation reason codes, for later presentation/audit; only the already-eligible comparisons form the downstream decision context. Do not silently substitute missing exposure with zero or promote a partial result.
4. Return a typed immutable `DeliveryWorkflowResult`/decision-context handoff containing, at minimum: scenario ID; baseline, reference/current, and optimizer-recommended plan IDs; `keep_current`; complete comparison set; input snapshot ID and provenance; configuration version; candidate/context ID; provider/fallback statuses; and ordered safe operational events. The context must be sufficient for HF-12 to make a schema-validated decision without re-running calculations.
5. Define a deterministic material-thermal-change detector owned by the application/domain boundary. Compare the previous and new snapshots at route-relevant segment midpoint matches across the bounded delivery candidate set (including the current plan), using the HF-05 normalized relative-risk values and `thermal_risk.thermal_change_threshold` from versioned settings (currently `0.15`). This ensures a heat change that makes a current alternative operationally relevant is not missed. Specify deterministic ordering/aggregation (for example, maximum absolute matched-segment delta with affected plan/segment IDs); unmatched/insufficient conditions produce an explicit non-replan/error status, never an assumed cool/no-change result.
6. When the detector is below threshold, return the existing active plan and a typed `NO_REPLAN_REQUIRED`/no-action-needed result without rescoring candidates, invoking a future decision adapter, or applying a change. Record an event identifying the old/new snapshot IDs, configured threshold, measured change, and affected segment count, but no hidden reasoning.
7. When the threshold is met or exceeded, create a new snapshot-scoped workflow context and re-run the deterministic scoring, validation, and optimization sequence against the new snapshot. The result is a **pending decision context**, not an authorized `REPLAN_DELIVERIES` action. Preserve the prior snapshot, active plan, and prior comparisons for before/after display, but mark old candidate contexts stale and non-actionable.
8. Use a bounded in-memory cache only within the session/scenario lifecycle. Keys must include provider/scenario or route inputs, relevant time bucket where applicable, snapshot ID, and configuration version. Cache candidate calculations only for the exact snapshot/configuration context; simulated changes create a new key. Cache hits retain original observation timestamps and truthful freshness labels; cache failure must fall through to a fresh provider attempt/fallback.
9. Emit ordered, high-level `OperationalEvent` values with correlation ID, timestamp, scenario ID, snapshot ID, stage, status, and safe summary for scenario validation, provider/fallback result, scoring, validation/candidate count, material-change result, cache status, pending decision context, and later state application. Do not include secrets, headers, raw provider payloads, prompts, LLM output, or chain-of-thought.
10. Define the HF-08-to-HF-12/HF-13 handoff: HF-12 consumes the immutable context and returns a policy result; HF-13 alone may apply an accepted current-context result to `DeliveryWorkflowState`. Application must reject stale snapshot/context IDs, unknown candidate IDs, rejected policy results, and duplicate accepted decision IDs; a valid duplicate application is idempotent and adds no duplicate events or metric changes.

**Acceptance criteria:**

- With demo providers only, the service reproduces the approved `delivery_initial` context for `delivery_thermal_initial`, including a complete, snapshot-consistent comparison set whose optimizer recommendation is `delivery_plan_cooler`; it returns a pending context rather than an unvalidated applied action.
- Given `delivery_plan_cooler` as active, `delivery_thermal_changed` meets the configured material thermal-change rule, creates a new context for `delivery_thermal_changed`, and yields the deterministic HF-07 recommendation `delivery_plan_replanned` with all provenance/configuration fields preserved.
- Given `delivery_plan_replanned` as active, `delivery_thermal_minor_change` remains below the configured `0.15` threshold, returns `NO_REPLAN_REQUIRED`, preserves the active plan, and does not rescore candidates or request an agent decision.
- A missing/invalid relevant thermal match is explicit and cannot be reported as below-threshold or trigger a selection using incomplete exposure. Old snapshot/candidate contexts cannot be applied after a newer snapshot is active.
- Thermal/routing provider failure still returns the validated deterministic fixture flow with accurate `CACHED`/`SIMULATED` thermal and `Demo route geometry` status as applicable. No service result falsely claims live data.
- Repeating identical command/state/configuration inputs produces equivalent ordered results and events. Cache keys prevent cross-snapshot/configuration reuse; duplicate accepted decision application is a no-op once HF-13 wires the executor.
- Events disclose what changed, provider/fallback state, candidate/eligible count, pending/no-replan outcome, and safe IDs/metrics only. No event or result exposes secrets, raw payloads, prompts, or model reasoning.
- The service imports neither Gradio nor CrewAI and does not call the LLM; all tests run without credentials, live APIs, network access, or a browser.

**Tests:**

- Add offline integration tests for initial planning, material-change reevaluation, and minor-change no-replan using the three approved delivery snapshots and expected IDs from `docs/mvp-contract.md`.
- Unit-test threshold boundaries just below, equal to, and above the configured thermal-change threshold; deterministic affected-segment ordering; unknown/mismatched snapshots; incomplete matches; stale context rejection; cache-key isolation; and idempotent application semantics.
- Mock provider success, timeout/error, and fallback paths. Assert truthful provenance/freshness, bounded event content, and that no test invokes CrewAI, a live provider, or Gradio.

**Deliverables:** `DeliveryService` orchestration commands, immutable workflow state/result and decision-context DTOs, deterministic material-change detector, session-scoped cache/event recorder, HF-08-to-HF-12/HF-13 handoff contract, and offline unit/integration tests.

## HF-09 — Implement Delivery Fleet tab and KPI comparison

**Priority:** P0  
**Owner:** UIE  
**Estimate:** 5 hours  
**Depends on:** HF-08

**Description:** Present the immutable HF-08 delivery workflow coherently in one Gradio tab. A dispatcher must be able to identify the input snapshot, constrained alternatives, calculated trade-off, and replan state in under two minutes—without UI-side calculations or unvalidated action claims.

**Implementation specification:**

1. Build the `Delivery Fleet` tab as a presentation adapter over `DeliveryWorkflowResult`, `DeliveryWorkflowState`, `DeliveryDecisionContext`, `ProviderStatusRecord`, and `OperationalEvent`. Keep presentation DTO/mapping functions deterministic and side-effect free; they may format UTC timestamps in the configured `Africa/Cairo` display timezone, round already-calculated values, select approved wording, and prepare chart/table data, but must not calculate exposure, cost, deltas, eligibility, rank, route selection, or materiality.
2. Wire session-local Gradio state only. It must retain the caller-owned `DeliveryWorkflowSession`, latest `DeliveryWorkflowState`, and latest result required by the next callback; browser sessions must not share state. Provide an explicit `Reset demo` control that discards this state and restores the pre-run tab. Do not write workflow data to disk or use module-global mutable workflow state.
3. Provide exactly these delivery commands:
   - `Run demo` invokes the injected HF-08 initial-planning command once for the session cycle and renders its returned result.
   - `Simulate material thermal change` is disabled until an initial state exists, then invokes the injected HF-08 provider-aware re-evaluation command with the approved changed-snapshot selector. It must render `PENDING_REPLAN_DECISION`, `NO_REPLAN_REQUIRED`, or `INSUFFICIENT_THERMAL_DATA` exactly as returned.
   - No callback imports an engine/provider, constructs a provider, reads a fixture directly, calls CrewAI/LLM, applies a plan, or decides an action. The UI may show the HF-07 optimizer recommendation as **pending validation**; it must not label it selected/applied until HF-12/HF-13 provide an authorized application result.
4. Before a run, show the approved demo-scenario and product-limitation copy from `docs/approved-ui-copy.md`. After a run, show an operation summary containing scenario ID, driver, depot, ordered stops, stop priorities, baseline plan ID, active/reference plan ID, and active snapshot ID. Use only values returned by HF-08 or the validated scenario summary supplied by the application composition layer.
5. Render snapshot and provider provenance prominently: source, freshness, observation time, retrieval time, snapshot ID, provider resource/outcome, and safe fallback reason where present. Use the approved live/cached/simulated/fallback wording; never infer `live`, call simulated data real-time, expose credentials/raw provider payloads, or hide a fallback.
6. Render all retained candidate comparisons, including ineligible plans, in a stable table. Include plan ID, eligibility/constraint reasons, distance, travel time, modeled thermal exposure, high-heat minutes, delivery delay, weighted cost/rank when available, and baseline/reference deltas. Display unavailable/incomplete values as unavailable—not zero. Clearly identify baseline, active/reference, optimizer recommendation, and ineligible alternatives. If `comparison_data_status` is `carried_forward`, state that metrics remain from the named last-scored snapshot because the current thermal change was below threshold; do not present them as freshly rescored.
7. Render a side-by-side baseline-versus-reference/recommended KPI view using supplied comparison values only. Include distance, travel time, modeled thermal exposure, high-heat minutes, delivery delay, constraint eligibility, and stated deltas. Use a readable table/card fallback for every visualization.
8. Render route geometry from the validated plans or returned provider-routed scenario as a simple map/segment plot when available. A route-segment sequence visualization is the required fallback; rendering failure must show the approved `Map unavailable; metrics remain available`-style notice while retaining the full KPI table. The renderer must not obtain geometry from a provider.
9. Render the safe ordered event timeline from `OperationalEvent` objects only. Show timestamp, stage, status, and summary; preserve event order and correlation/snapshot IDs where useful. Render concise explanation text from approved templates and supplied metrics/statuses, never raw logs, prompts, chain-of-thought, or agent reasoning.
10. Handle safe service errors and loading states in the callback boundary. Disable only the command that cannot run, retain the last valid rendered result, and show a concise actionable error without stack traces, secrets, raw payloads, or hidden reasoning. Support demo-only startup with all external providers unavailable.

**Acceptance criteria:**

- From a clean browser session, a user can run `delivery_thermal_initial` in one click and see simulated/demo disclosure, input snapshot provenance, baseline/current/recommended plan IDs, all candidate constraint states, calculated KPI trade-offs, and ordered activity events without opening server logs.
- The presentation reproduces the values, IDs, statuses, source/freshness metadata, and event order supplied by a fixture-backed HF-08 result; it does not recompute or alter any business value. UI tests must prove that Gradio callbacks do not call providers, engines, optimizers, CrewAI, policy validation, or plan application directly.
- The changed-snapshot control is unavailable before initial planning. With `delivery_thermal_changed`, it visibly renders the HF-08 pending-decision context and prior/current comparison relationship. With `delivery_thermal_minor_change`, it visibly renders `NO_REPLAN_REQUIRED`, preserves the active plan, and marks comparisons `carried_forward` with their last-scored snapshot provenance. An insufficient-data status is explicit and never shown as no action.
- No screen claims that an optimizer recommendation is selected, authorized, or applied before the HF-12/HF-13 handoff exists. No screen claims live/real-time data for cached or simulated inputs.
- The tab remains readable when map/chart rendering is unavailable, when providers fall back, and after a safe service error. Reset creates a fresh session-local workflow with no state leakage between two Gradio sessions.
- Visible terminology uses approved “modeled thermal exposure,” “relative thermal risk,” “simulated thermal data,” “cached thermal data,” and no-medical-advice language from `docs/approved-ui-copy.md` and `docs/mvp-contract.md`.

**Tests:**

- Add presentation-mapper unit tests using fixed `DeliveryWorkflowResult` fixtures for initial, material-change, no-replan/carried-forward, ineligible, incomplete, and provider-fallback states. Assert values are formatted/rendered from DTO fields and unavailable metrics never become zero.
- Add callback tests with a fake injected delivery service/session. Assert command ordering and enabled/disabled state; one initial/re-evaluation service call per click; no direct provider/engine/optimizer/CrewAI/policy/application calls; safe error rendering; and reset/session isolation.
- Add Gradio smoke checks that the Delivery Fleet tab builds without credentials or network access, all required components are present, map fallback leaves KPIs visible, freshness/fallback labels are truthful, event order matches the service result, and approved/prohibited terminology is enforced.

**Deliverables:** `src/ui` delivery-tab composition and pure presentation mappers, session-local callback/controller wiring, KPI/candidate/event/route fallback renderers, UI unit/callback/smoke tests, and a short manual checklist for the Day 2 delivery story.

## Day 2 exit review

Run the Delivery story from the brief: baseline → thermal conditions → constrained alternatives → pending optimizer recommendation → simulated heat change → pending replan/no-action outcome. BO signs off only if the displayed trade-off remains operationally credible; authorized selection/application remains HF-12/HF-13 work.

---

# Day 3 — CoolRoute, controlled agents, and construction demonstration

## HF-10 — Implement pedestrian route comparison and preference optimizer

**Priority:** P0  
**Owner:** BE  
**Estimate:** 5 hours
**Depends on:** HF-04, HF-05

**Description:** Deliver a deterministic, traceable pedestrian comparison boundary for the approved `pedestrian_cairo_walk` scenario. It retrieves or falls back to bounded route geometry and thermal data, scores every admitted route through HF-05, applies a fixed preference profile and reasonable-detour rule, and returns an immutable **recommendation context**. It does not call CrewAI, authorize an action, mutate a selected route, or implement the Gradio tab (HF-11).

**Implementation specification:**

1. Define immutable pedestrian DTOs at the optimizer/service boundary, for example `PedestrianRouteComparison`, `PedestrianOptimizationResult`, `PedestrianWorkflowState`, and `PedestrianWorkflowResult`. Every comparison must retain route ID; eligibility; ordered exclusion/reason codes; raw distance, walking time, complete modeled thermal exposure, and high-heat minutes; normalized terms; weighted cost when eligible; deterministic rank when eligible; deltas against fastest, coolest, and active/reference routes; `input_snapshot_id`; thermal provenance; configuration version; and candidate/context ID. Invalid or incompletely scored routes remain visible with `cost=None` and `rank=None`; unavailable values are never replaced with zero.
2. Support only the validated `pedestrian_cairo_walk` fixture’s origin, destination, and three stored alternatives in this MVP. Accept a typed `JourneyPreference` of `BALANCED`, `COOLER`, or `FASTER`; reject unknown preference values, invalid/mismatched scenario IDs, invalid coordinates, wrong route mode, duplicate route IDs, fewer than three admitted alternatives, or a route that does not connect the requested origin/destination. Do not add free-form addresses/geocoding, arbitrary waypoints, route search beyond the bounded provider request, GPS tracking, medical advice, or database persistence.
3. Retrieve up to the approved three pedestrian alternatives through `RoutingProvider.get_routes(origin, destination, RouteMode.PEDESTRIAN, 3)`. Validate returned mode, stable IDs, segment continuity, route totals, endpoint match, and unique candidates before admission. On provider exception, timeout, malformed/insufficient output, or validation failure, use the matching predefined pedestrian fixture routes and retain a safe `Demo route geometry` provider/fallback status. Provider geometry must never carry a thermal score or directly determine the recommendation.
4. Retrieve one coherent thermal snapshot through `ThermalProvider` for every admitted route segment midpoint/time interval, normalize it to `pedestrian_cairo_walk`, and preserve source, freshness, observation time, retrieval time, snapshot ID, provider outcome, and safe fallback reason. On provider failure or invalid payload, use only the approved initial/changed pedestrian fixture snapshot through the deterministic fallback path. Cached results must retain original observation timestamps and be labelled `CACHED` when served; simulated/fallback results must never be labelled live.
5. Score every admitted route with the existing HF-05 `RouteExposureEngine` against exactly the same snapshot. A missing or unmatchable segment produces the engine’s explicit incomplete/insufficient status; do not infer cool conditions, calculate partial exposure as a complete value, or let an incomplete route participate in selection. Retain diagnostics and route/snapshot provenance for presentation and audit.
6. Make the reasonable-detour distance rule a hard eligibility constraint before normalization. Identify the fastest route by `(total_duration_minutes, route_id)` among complete candidates. A candidate is ineligible when its distance exceeds the fastest route by more than `Settings.pedestrian.max_detour_percent`; use stable, machine-readable reason codes and retain the candidate for explanation. The fastest route itself is eligible when completely scored. Do not add delivery time-window, priority, or driver constraints to this mode.
7. Read weights only from the versioned `Settings.pedestrian.profiles` entry keyed by the requested preference: `walking_time`, `thermal_exposure`, and `distance`. Validate that the profile exists, has exactly the supported terms, all weights are non-negative, and their sum is positive. The user and any future LLM may select only the named preference; they cannot submit, alter, or infer arbitrary weights. `COOLER` must give thermal exposure more influence than `FASTER`; `FASTER` must give walking time more influence than `COOLER` under the committed configuration.
8. Normalize walking time, complete thermal exposure, and distance independently across the eligible, completely scored candidate set using min-max scaling. Equal values for a term normalize to `0.0`. Compute `cost = walking_time_weight × normalized_walking_time + thermal_exposure_weight × normalized_thermal_exposure + distance_weight × normalized_distance`; never sum raw values with incompatible units. Rank eligible routes deterministically by `(weighted_cost, route_id)` ascending. Select the top eligible route only as `recommended_route_id`; do not create an `ActionType`, claim approval, or overwrite `PedestrianJourney.selected_route_id`.
9. Return clear comparison references: fastest route by duration, coolest eligible route by `(thermal_exposure, route_id)`, active/reference route if supplied and eligible, and optimizer recommendation. Calculate raw metric deltas against fastest, coolest, and reference routes without recomputation in the UI. If no route is eligible, return a typed no-recommendation result with ordered reasons. If the top non-reference route does not meet `Settings.pedestrian.material_improvement_percent`, return the valid reference/current route as the deterministic keep-current recommendation context; HF-12/HF-13 own any later action/authorization.
10. Provide initial and changed-snapshot commands using caller-owned/session-local state only. A changed hotspot/snapshot creates a new snapshot-scoped candidate context and repeats provider retrieval/fallback, scoring, constraint validation, and deterministic optimization. Preserve the previous comparison set and snapshot in state/result for HF-11 before/after presentation, mark it non-actionable, and never apply the new recommendation. Do not implement Delivery’s material-change/no-replan shortcut unless a separate pedestrian requirement adds it.
11. Use a bounded session-scoped cache for provider results and exposure calculations. Provider keys include provider identity, scenario/journey ID, origin/destination, mode, requested alternative count, relevant time bucket, snapshot selector, and configuration version. Exposure keys include route ID/geometry identity, snapshot ID, and configuration version. Cache failure falls through to a new provider attempt/fallback; identical requests must not share data across browser sessions or incompatible preference/configuration/snapshot contexts.
12. Emit ordered safe `OperationalEvent` values for input/scenario validation, routing and thermal provider/fallback outcomes, cache status, route admission count, scoring completion/incomplete status, detour exclusion count, optimization/recommendation outcome, and changed-snapshot re-evaluation. Events contain only correlation ID, timestamp, scenario/journey ID, snapshot ID, stage, status, and concise safe summary—never credentials, raw payloads, prompts, LLM output, or hidden reasoning.

**Acceptance criteria:**

- Fixture-backed initial runs reproduce the approved deterministic outcomes: `balanced` recommends `walk_route_balanced`, `cooler` recommends `walk_route_coolest`, and `faster` recommends `walk_route_fastest` for `pedestrian_thermal_initial`.
- With `pedestrian_thermal_changed`, re-evaluation creates a new snapshot-scoped context and the `balanced` recommendation becomes `walk_route_coolest`; previous/current comparison sets remain traceable and no route is silently applied.
- Every eligible recommendation has complete HF-05 exposure, a valid pedestrian route, fixed-profile normalized cost, deterministic rank, and traceable raw metric deltas. Every detour-invalid, malformed, or incomplete candidate remains visible with a stable reason and is unselectable.
- `COOLER` makes modeled thermal exposure more influential than `FASTER`, `FASTER` makes walking time more influential than `COOLER`, equal term values normalize to zero, and ties use stable route-ID ordering. Raw duration, distance, and exposure are never directly summed.
- Routing/thermal success, cache hit, timeout/error, malformed payload, and fixture fallback paths yield truthful provider/freshness/provenance statuses. Repeating identical session inputs is deterministic; cache entries cannot cross sessions, snapshots, providers, or configuration versions.
- The service/optimizer imports neither Gradio nor CrewAI, performs no policy authorization or route application, and all tests run offline without credentials, network access, or a browser.

**Tests:**

- Add unit tests for input/route admission validation, endpoint/mode/continuity failures, fewer-than-three provider alternatives, fixture fallback, provider provenance, and session/cache-key isolation.
- Test exposure completeness, detour threshold boundaries, no eligible route, fixed preference-profile validation, min-max equal-value behavior, exact cost terms, deterministic ties, reference/improvement threshold behavior, and all raw deltas.
- Add offline integration tests for all three initial preference outcomes and the changed-snapshot `balanced` outcome. Assert snapshot/configuration/context IDs, ordered events, previous/current comparison retention, no direct state application, and that no test invokes a live provider, CrewAI, Gradio, or policy layer.

**Deliverables:** pedestrian comparison/optimization and workflow service APIs; immutable DTOs/state/results; preference and detour validation; provider/fallback/cache/event orchestration; offline unit/integration tests; and a documented HF-10-to-HF-11/HF-12 handoff contract.

## HF-11 — Implement CoolRoute tab and interaction flow

**Priority:** P0  
**Owner:** UIE  
**Estimate:** 5 hours
**Depends on:** HF-10

**Description:** Present the immutable HF-10 pedestrian workflow in a session-local Gradio tab. A user must be able to compare the approved walking alternatives, input thermal provenance, fastest/coolest/reference/recommended trade-off, and changed-hotspot result without UI-side calculation or a claim that a recommended route has been selected, authorized, or applied.

**Implementation specification:**

1. Build `CoolRoute` as a pure presentation adapter over `PedestrianWorkflowResult`, `PedestrianWorkflowState`, `PedestrianOptimizationResult`, `PedestrianRouteComparison`, `PedestrianProviderStatus`, and `PedestrianOperationalEvent`. Mapper/controller code may format supplied values, timestamps, and approved wording in the configured `Africa/Cairo` timezone, and prepare table/route-plot data. It must not calculate risk, exposure, high-heat minutes, deltas, detour eligibility, normalized cost, rank, route choice, material improvement, provider fallback, or policy result.
2. Use only browser/session-local Gradio state. Retain the caller-owned `PedestrianWorkflowSession`, latest `PedestrianWorkflowState`, and latest result needed by the next callback; no module-global mutable session data, fixture writes, database, browser-shared cache, or direct provider/engine/optimizer construction. `Reset demo` must discard this state and restore the pre-run view with a fresh session on the next run.
3. Scope the MVP UI to the validated `pedestrian_cairo_walk` demo. Show its origin and destination as validated, read-only scenario values; do not implement address search, geocoding, map-click input, arbitrary coordinates, waypoints, or GPS. Provide one preference control whose values are exactly `Balanced`, `Cooler`, and `Faster`, mapped to typed `JourneyPreference` values, plus `Run demo` and `Simulate hotspot change` controls.
4. `Run demo` invokes exactly one injected HF-10 provider-aware initial command for the selected preference and current session, then renders only its returned result. `Simulate hotspot change` is disabled until an initial workflow state exists; it invokes exactly one injected HF-10 provider-aware re-evaluation command with the approved `pedestrian_thermal_changed` selector and renders the returned new snapshot-scoped context. Do not read a fixture, construct/call a provider, call HF-05/HF-10 internals, invoke CrewAI/LLM, validate policy, or apply a route in a UI callback.
5. Before a run, display the approved demo/product-limitations wording from `docs/approved-ui-copy.md`: modeled environmental thermal exposure, relative comparison only, simulated inputs where labelled, and no medical advice/safety guarantee. After a run, display scenario ID; validated origin/destination; preference; active snapshot ID; fastest route ID; coolest eligible route ID; active/reference route ID where supplied; and optimizer-recommended route ID. Clearly label the optimizer output as **pending validation — not selected or applied** until HF-12/HF-13 return an authorized application result.
6. Render thermal/provider provenance prominently from the workflow result: snapshot source, display freshness/status, observation and retrieval time, snapshot ID, resource/outcome, provider summary, and safe fallback reason. Cached provider outcomes take precedence over an underlying live observation when choosing the primary label. Use only approved `Live thermal data`, `Cached thermal data`, `Simulated thermal data`, and `Demo route geometry` wording; never infer live/real-time status, hide fallback, or expose credentials/raw provider data.
7. Render all retained route comparisons, including incomplete or detour-ineligible routes, in deterministic candidate order. Include route ID/label; eligibility; reason codes; walking time; distance; complete modeled thermal exposure; high-heat minutes; normalized terms, weighted cost, and rank when supplied; and deltas against fastest, coolest, and reference routes. Render missing/incomplete values as `Unavailable`, never `0`. Mark the fastest, coolest, reference, recommended, and ineligible rows visibly using IDs/statuses supplied by HF-10 rather than recalculating their identity.
8. Render a compact side-by-side KPI comparison for fastest, coolest, reference (if any), and optimizer recommendation (if any) from their supplied comparisons. Include walking time, distance, modeled thermal exposure, high-heat minutes, eligibility, and stated raw deltas. The table/card representation is mandatory; any chart is optional and must use the same supplied values.
9. Render the geometry from `PedestrianWorkflowResult.journey.candidate_routes` only. Show the recommended route and the three route alternatives as a simple segment plot/map when feasible; the required fallback is a route-segment sequence with segment coordinates, distance, and duration. Rendering failure must show `Map unavailable; metrics remain available` while retaining provenance and KPI/candidate tables. The renderer must not retrieve geometry from a provider or invent direct-line routes.
10. Render the ordered safe operational timeline exactly as supplied: timestamp, correlation ID where useful, stage, status, snapshot ID, and concise summary. For changed-hotspot results, present prior/current snapshot IDs and prior/current comparison relationship using `previous_snapshot_id` and `previous_comparisons`; old comparisons are display-only and non-actionable. Never render raw logs, prompts, provider payloads, secrets, chain-of-thought, or hidden agent reasoning.
11. Handle service errors at the callback boundary with an actionable safe message and no stack trace. Retain the last valid result, disable only controls that cannot currently run, and allow reset/retry. The tab must work with demo providers or deterministic HF-10 fallbacks only; provider loading/failure must not require credentials, network access, or browser restarts.

**Acceptance criteria:**

- From a clean browser session, each of the three preference runs displays the approved initial result from HF-10: `walk_route_balanced` for Balanced, `walk_route_coolest` for Cooler, and `walk_route_fastest` for Faster. The interface exposes fastest, coolest, and pending recommendation IDs alongside traceable KPI trade-offs without recomputing them.
- The hotspot control is unavailable before a successful run. Given the approved changed snapshot, it displays a distinct new context with `walk_route_coolest` as the Balanced recommendation, prior/current snapshot IDs, retained prior comparisons, and no claim that the route changed/applied.
- Candidate/KPI/route/timeline/provenance values and ordering reproduce the supplied DTOs exactly apart from approved formatting/rounding. Ineligible or incomplete routes remain visible with stable reason codes and unavailable—not zero—metrics.
- Cached, simulated, demo-geometry, provider-fallback, malformed-data, and safe-error states use truthful labels. A cached live observation is presented as cached; the UI never calls simulated data real-time or hides a fallback reason.
- No callback imports a provider/engine/optimizer, reads a fixture, runs an LLM/CrewAI/policy path, or mutates a selected route. Browser sessions are isolated; reset removes previous view state; no credentials, raw payloads, or hidden reasoning become visible.
- Map/plot failure leaves the route-segment fallback, full candidate table, KPI comparison, provenance, and timeline usable. Visible terminology follows `docs/approved-ui-copy.md` and `docs/mvp-contract.md`, including modeled exposure/relative-risk and no-medical-advice wording.

**Tests:**

- Add pure mapper tests with fixed initial, changed-hotspot, cached-live, simulated/fallback, incomplete, ineligible, no-recommendation, and map-unavailable `PedestrianWorkflowResult` fixtures. Assert exact field mapping, timestamp conversion, truthful labels, stable ordering, and unavailable rendering.
- Add callback/controller tests with an injected fake HF-10 service. Assert one command per click, preference mapping, disabled/enabled controls, changed-snapshot ordering, session isolation, reset, safe errors, and that the UI never calls providers/engines/optimizers/policy/application directly.
- Add offline Gradio smoke checks that all required CoolRoute components build without credentials/network; demo fallback remains readable; candidate/KPI/provenance/timeline fallback blocks remain visible when geometry rendering fails; and prohibited selected/applied/live/medical terminology is absent.

**Deliverables:** CoolRoute tab composition; pure pedestrian presentation mapper/controller; session-local callback wiring; candidate/KPI/provenance/timeline/route fallback renderers; offline unit/callback/smoke tests; and a short manual demo checklist for initial preference and hotspot-change stories.

## HF-12 — Create CrewAI tool boundary and validated decision pipeline

**Priority:** P0  
**Owner:** AIE (accountable), TL (approver)  
**Estimate:** 5 hours  
**Depends on:** HF-07, HF-08, HF-10

**Description:** Add purposeful agent orchestration without surrendering calculation or authorization to the LLM. Build the CrewAI tool boundary, the three narrowly scoped roles, the `ActionPolicyValidator`, and a deterministic fallback so that a decision is the supervised, policy-validated output of an immutable pipeline — never an outcome the LLM may invent or apply directly. This is the decision layer that HF-13 and the HF-11 "pending validation" copy will consume.

**Implementation specification:**

1. Add typed agent/output classes in `src/domain/models.py` and `src/domain/enums.py` only if needed, else reuse the existing `AgentDecision` (mode, action, selected_option_id, reason, alternatives_considered, requires_replan, input_snapshot_id, confidence). Add a `PolicyResult` carrying an `accepted` flag, ordered reason codes, the validated decision, and the snapshot/candidate-set it was validated against. Do not move outside the dependency rule: `src/domain/` never imports CrewAI, Gradio, HTTP clients, or concrete providers.
2. Implement CrewAI tools in `src/agents/tools/` (`thermal_tools.py`, `routing_tools.py`, `optimization_tools.py`, `action_tools.py`) as thin adapters over deterministic application capabilities, following `Agent → typed tool input → application/engine method → typed tool output`. Tools return typed structured summaries only — thermal-change summaries, candidate plans/routes, comparison metrics, and constraint-validation results. Tools must not expose credentials, mutable global state, arbitrary HTTP, filesystem access, unrestricted execution, or the ability to apply an action or mutate session state.
3. Configure exactly three narrowly scoped roles in `src/agents/` in the order Heat Intelligence Analyst → Operations Optimization Agent → Decision Supervisor, per ADR-008. Heat Analyst receives the structured snapshot comparison and calculated exposure summary and returns a concise operational heat-change summary (prohibited: calculating exposure or inventing thermal data). Operations Agent receives current state plus calculated candidate comparisons and returns a structured operational comparison (prohibited: creating unvalidated route/plan metrics). Decision Supervisor receives valid candidates, summaries, constraints, and preference, and must emit a typed `AgentDecision` (prohibited: applying an action or bypassing policy). Keep the logical roles as one crew; minimize calls over simulating a long conversation.
4. Provide an `ActionPolicyValidator` in `src/policies/action_policy.py` implementing ADR-010 and the section 10.4 order (1) parse into the Pydantic schema, (2) verify action is known and allowed for the current mode, (3) verify the decision references the current operational and thermal snapshot (ADR-021 stale rejection), (4) verify the selected candidate exists and was considered, (5) verify it passed all hard constraints, (6) verify the material-improvement/no-action business rule (ADR-011), (7) produce an immutable `PolicyResult`, (8) allow the executor to act only on an accepted result. `KEEP_CURRENT_PLAN`/`NO_ACTION` must be first-class valid outcomes whenever no permitted alternative provides material improvement. No session state may change unless an accepted `PolicyResult` says so.
5. Implement the deterministic decision fallback in `src/agents/fallback.py` per ADR-012 and section 10.5: when the agent service is absent, slow, malformed, or its decision is rejected, choose the lowest-cost valid candidate if it passes the improvement threshold; otherwise return `KEEP_CURRENT_PLAN`/`NO_ACTION`; run the fallback decision through the same `ActionPolicyValidator`; and label the event and UI explanation as a deterministic fallback decision. Agent failure must never produce an unsafe or unvalidated selection.
6. Emit only structured high-level events per ADR-016: safe lifecycle events (crew start/success/failure) and concise metric-based explanations logged from typed events. Never expose prompts, raw CrewAI reasoning, chain-of-thought, private reasoning, provider payloads, or secrets. The `reason` must be grounded in verified comparison metrics; where practical, prefer UI explanations rendered from templates populated by verified metrics. `confidence` is informational only and never overrides policy.
7. Keep the workflow deterministic per ADR-009: Python services own workflow sequence and state; CrewAI is invoked as a bounded decision component that cannot call arbitrary APIs or mutate application state. Configuration, thresholds, and constraints that feed policy remain versioned settings (ADR-020) so every decision is tied to the active policy configuration and snapshot.

**Acceptance criteria:**

- Agents receive calculated metrics (typed tool outputs), never raw instructions to perform mathematics or fabricate thermal/route data; domain/engine code imports neither CrewAI nor Gradio.
- Invalid/unknown output, unknown or disallowed action/mode, stale snapshot/candidate, a selected candidate that was not considered or violates hard constraints, and a below-threshold change are each rejected against the section 10.4 order, and no state changes on rejection.
- With the LLM disabled, the same workflow still produces a policy-valid outcome that passes the same `ActionPolicyValidator` and is labelled as a deterministic fallback decision in both the event log and the UI explanation.
- `KEEP_CURRENT_PLAN`/`NO_ACTION` are produced when no permitted alternative provides material improvement, and are first-class accepted outcomes (not errors).
- Tool/policy/fallback tests use mocks and mocked structured responses and never call a live LLM, require an API key, or make a network connection; the offline suite is green with every external provider disabled.
- Only structured high-level events are exposed; no prompt, chain-of-thought, private reasoning, or secret becomes visible in events, UI, or logs.

**Tests:**

- Add unit tests for `AgentDecision` validation boundaries and every `ActionPolicyValidator` rejection reason (unknown action, disallowed mode, stale snapshot, unknown/unconsidered candidate, constraint failure, below-threshold), plus the accepted paths and no-action first-class outcome, and confirm rejected decisions never mutate state.
- Add deterministic-fallback tests covering absent/slow/malformed/rejected agent output: lowest-cost valid candidate selection, `KEEP_CURRENT_PLAN` below threshold, the fallback decision passing the same policy validator, and the safe/fallback event label.
- Add tool adapter tests with mocked structured inputs/outputs asserting typed summaries are passed through and that tools cannot apply actions, mutate session state, or reach credentials/HTTP/filesystem.
- Add a structural/dependency test that `src/domain/` and `src/engines/` import neither CrewAI nor Gradio, and that calling a tool can never trigger a live LLM; all tests run offline.

**Deliverables:** `src/agents/tools/` typed tool adapters; `src/agents/` three-role crew adapter and `fallback.py`; `src/policies/action_policy.py` with `ActionPolicyValidator` and `PolicyResult`; agent/policy/fallback/tool unit tests; dependency-boundary structural tests; and a short manual note on invoking the decision pipeline with and without the LLM enabled.

**Implementation note (applied during HF-13):** `DecisionPipeline` default decision IDs are unique per call (`decision_auto_{n}`) rather than a constant — a constant ID made every later decision a silent duplicate no-op, blocking HF-13 replan flows. The default `CandidateSummaryTool.run_pedestrian` was also updated by HF-10 to emit a `candidate_context_id` conformant to the `StableId` pattern (`^[a-z0-9_]+$`) so the policy can freshness-check it; UI/executor tests cover these.

## HF-13 — Connect agent decisions to both replan flows

**Priority:** P0  
**Owner:** AIE/TL  
**Estimate:** 3 hours  
**Depends on:** HF-08, HF-10, HF-12

**Description:** Use the same validated decision path for initial selection and material thermal-change reevaluation.

**Specification:**

- Delivery: thermal-change event → exposure recomputation → candidate generation → crew/fallback decision → policy validation → in-memory plan application.
- Pedestrian: hotspot event → route recomputation → crew/fallback decision → policy validation → route update.
- Preserve before/after snapshots, selected IDs and action reasons for the UI.
- Ensure no action is logged as a successful autonomous decision when the improvement threshold is not met.

**Acceptance criteria:**

- Both modes demonstrate `SELECT/REPLAN` and `KEEP_CURRENT_PLAN` paths through the policy layer.
- A decision reason corresponds to actual comparison metrics.
- Integration tests can execute each flow with mocked providers and deterministic agent outputs.

**Deliverables:** complete primary-mode integrations, replan integration tests.

## HF-14 — Implement the tightly scoped Construction Demo

**Priority:** P2 (only after HF-10–HF-13 work)  
**Owner:** BE/UIE  
**Estimate:** 3 hours  
**Depends on:** HF-05, HF-12

**Description:** Demonstrate reusability using a fixed schedule, not a construction product.

**Specification:**

- Load one predefined schedule with task type, indoor/outdoor flag, time, duration and priority.
- Identify outdoor activities that overlap high-risk intervals.
- Produce a deterministic alternative schedule using a simplified exposure + priority + shift-penalty score.
- Run it through a constrained `RESCHEDULE_CONSTRUCTION_DEMO` decision and show an evidence-backed explanation.
- Add a clearly labelled `Construction Demo` tab and no editable workforce/management controls.

**Acceptance criteria:**

- The original conflict and proposed schedule are visibly comparable.
- The interface says it is a demonstration and not integrated with a live construction-management system.
- Delivery/Pedestrian remain unaffected if this feature is omitted or fails.

**Deliverables:** construction service/engine, fixed scenario, simple tab.

## Day 3 exit review

TL demonstrates both primary modes with the LLM disabled, proving their results are still deterministic and policy-valid. PM confirms agent activity is meaningful (change detection, selection and replanning) rather than decorative narration.

---

# Day 4 — Reliability, polish, deployment, and demo rehearsal

## HF-15 — Complete UI composition, evidence hierarchy, and About page

**Priority:** P1  
**Owner:** UIE  
**Estimate:** 4 hours  
**Depends on:** HF-09, HF-11, HF-14

**Description:** Finish the single Gradio application so a judge can follow the
product narrative quickly while retaining the evidence, provenance, and safety
boundaries of the implemented workflow. This is a presentation-composition
task: it must not move calculations, constraints, decision selection, or
application logic into Gradio callbacks.

**Specification:**

- Compose four top-level tabs in a stable narrative order: `Delivery Fleet`,
  `CoolRoute`, `Construction Demo`, and `About / Architecture`. Existing P0
  delivery and pedestrian commands and session behavior must remain unchanged.
- Establish a shared presentation pattern for every mode. Each populated result
  must show: scenario/journey context; baseline/current and selected-option
  comparison; modeled thermal exposure and applicable operational trade-offs;
  action and selected option; high-level lifecycle events; and safe outcome
  wording. Reuse presentation helpers/view models where practical, but do not
  force different workflows into a shared mutable state object.
- Show thermal provenance without ambiguity: source, freshness
  (`LIVE`/`CACHED`/`SIMULATED`), observation/forecast time, and retrieval time.
  When a provider, route source, or CrewAI path is degraded, display the
  existing safe fallback status (for example, cached/simulated data, demo route
  geometry, or deterministic fallback decision) adjacent to the affected
  result. Never label fallback data as live.
- Use “modeled thermal exposure”, “relative thermal risk”, and the approved
  non-medical disclaimer wording. Preserve the explicit Construction Demo
  label and its statement that it is not integrated with a live
  construction-management system.
- Build an `About / Architecture` page from the implemented architecture, not
  aspirational features. It must show the controlled flow:
  `normalized providers/repository data → deterministic risk, exposure, and
  optimization → bounded CrewAI or deterministic fallback selection → policy
  validation → authorized in-memory session-state update`. Explain that
  Construction is fixed-data/demo-only, no database is used, and no raw
  prompts, chain-of-thought, credentials, or provider payloads are shown.
- Render structured operational events/timelines and template-based metric
  explanations only. Do not expose raw CrewAI reasoning, prompts, secret
  values, stack traces, or vendor payloads.
- Use maps/charts only where they clarify a route or before/after comparison.
  Every visual must have a readable table/markdown fallback containing the
  same decision-relevant metrics; a rendering failure must not block the demo.
- Keep browser state strictly session-local and in memory. Each tab reset must
  discard its state and restore the pre-run view; the next run creates a fresh
  workflow/session. Callbacks delegate to existing controllers/services and
  render their returned view data only—no direct provider, engine, optimizer,
  CrewAI, policy, repository, or action-executor calls from the UI.
- Keep the page startup-safe with demo data and disabled external providers;
  do not add browser-shared caches, persistence, authentication, or new
  production-management controls.

**Acceptance criteria:**

- All P0 demo actions are reachable in one or two clicks from their relevant
  tab; Delivery, CoolRoute, and Construction Demo can each reset and rerun in
  the same browser session without affecting another tab/session.
- Every populated mode makes its recommendation/action auditable from visible
  calculated metrics, current snapshot/provenance, candidate comparison, and
  safe event history. The UI does not recalculate or override any of them.
- No screen implies live data when data is cached or simulated, and every
  degraded provider/agent path has a clear, non-secret fallback label.
- Maps/charts are supplementary: hiding or failing them leaves the full
  decision comparison, explanation, and action understandable from the
  no-map fallback.
- The About / Architecture page accurately represents the implemented modular
  monolith, provider/data boundaries, deterministic core, bounded agent or
  fallback decision, policy authorization, and session-local state. It makes
  no production-integration or medical-safety claim.
- UI tests run offline and cover tab composition, provenance/freshness and
  fallback labels, reset/session isolation, safe error rendering, and the
  absence of direct business-logic calls from callbacks. Existing Delivery and
  CoolRoute UI tests remain green.

**Deliverables:** composed Gradio UI; shared presentation/provenance helpers as
needed; session-local reset behavior for all tabs; implemented About /
Architecture page; offline UI smoke/acceptance tests.

## HF-16 — Harden degraded modes, observability, and security boundaries

**Priority:** P0  
**Owner:** QA/TL  
**Estimate:** 3 hours  
**Depends on:** HF-04, HF-12, HF-15

**Description:** Make the single-process MVP demonstrably safe and usable when
external providers or the agent path fail. Harden existing boundaries rather
than adding infrastructure: providers remain behind ports, deterministic
services retain workflow ownership, and Gradio receives only safe status and
error information.

**Specification:**

- Enforce bounded timeout and retry behavior at each external boundary. Every
  FortyGuard/thermal, routing, and LLM/CrewAI request must end in a validated
  result, a bounded failure, or the prescribed deterministic fallback—never an
  indefinite wait, raw exception, or browser restart requirement.
- Preserve the deterministic degraded-mode order and user-visible status:
  thermal failure uses a valid cached snapshot when available, otherwise a
  simulated fixture and its original observation/retrieval metadata; routing
  failure uses matching predefined demo geometry; LLM/CrewAI timeout, invalid
  schema, or unknown selection uses deterministic candidate selection followed
  by the same policy validation. Constraint failures, no-improvement outcomes,
  missing thermal measures, and stale decisions remain non-applying outcomes
  with stable reason codes.
- Keep provider, snapshot, candidate, decision, policy, and action events
  structured and correlation-aware. Record only high-level fields needed to
  diagnose the workflow: `correlation_id`, scenario/journey ID, snapshot ID,
  configuration version where relevant, provider/resource, outcome, attempt
  count, elapsed time, candidate count, selected action/option, policy result,
  fallback activation, and safe error category. UI timelines must continue to
  use safe operational events rather than server logs.
- Apply a strict redaction boundary. Secrets, authorization headers, API keys,
  tokens, complete settings objects, raw provider payloads, prompts,
  chain-of-thought, and stack traces must not appear in logs, exceptions,
  structured events, or UI output. Errors exposed to the UI use concise,
  actionable safe messages/reason codes.
- Validate all browser inputs and external responses at their existing typed
  boundaries. Reject arbitrary URL/path/tool/prompt input, malformed provider
  data, invalid agent actions/options, and invalid configuration without
  attempting to continue with unvalidated data.
- Keep caches bounded and session-local. Provider and calculated-result cache
  keys include the relevant scenario/journey, input/snapshot identity, and
  configuration version; live data observes the configured TTL; cached results
  retain original timestamps and are labelled `CACHED`; a changed snapshot or
  configuration must not reuse stale decision inputs. Cache failures must fall
  through to a fresh attempt or deterministic demo fallback.
- Confirm all secrets are server-side settings/Hugging Face Secrets only,
  `SecretStr`-redacted, absent from repository/UI/logs, and that `.env` remains
  ignored. Missing optional live credentials must keep demo startup available;
  explicitly requested live mode or invalid policy settings must fail fast with
  an actionable, non-secret startup message.
- Add offline failure-drill tests using provider and agent doubles. Cover
  timeout/error/invalid-response handling, cached and simulated thermal
  fallback freshness, demo routing fallback, deterministic agent fallback,
  stale/non-applying decisions, cache isolation/invalidation, redaction, and
  safe callback errors. Do not require network access, API keys, an LLM, or a
  live Gradio browser.

**Acceptance criteria:**

- Delivery and CoolRoute complete their primary demo paths with thermal,
  routing, and LLM/CrewAI dependencies deliberately disabled independently
  and together. Results remain deterministic, policy-valid, and session-local;
  Construction remains isolated and does not block either P0 mode.
- Each degraded path presents the correct safe label and provenance:
  `Cached thermal data` or `Simulated thermal data`, `Demo route geometry`, or
  `Deterministic fallback decision`, with no false `LIVE`/real-time claim.
- A forced timeout, malformed provider response, malformed/unknown agent
  decision, missing thermal measure, stale decision, and no-material-
  improvement path either recover through the specified fallback or finish as
  a safe non-applying result. No path mutates state before policy authorization.
- Structured logs/events support diagnosis using correlation, scenario,
  snapshot, outcome, timing, and policy/action facts, while injected sentinel
  secrets, prompts, tokens, and exception details cannot be found in emitted
  logs, events, or UI text.
- Repeated requests within one session use only bounded cache entries; a new
  browser session, changed snapshot, or changed configuration version does not
  reuse stale provider/calculation/decision context. Cached fallback output
  retains its original metadata and visible `CACHED` freshness.
- Default automated tests pass offline, and the failure-drill tests explicitly
  verify bounded behavior, fallback selection, cache/session isolation,
  redaction, and safe user-facing errors.

**Deliverables:** hardened provider/agent failure handling; bounded
session-local caching; redacted structured logging and safe operational events;
validated settings/input/error boundaries; offline failure-drill tests and
evidence for HF-17/release review.

## HF-17 — Execute test suite and end-to-end acceptance checks

**Priority:** P0  
**Owner:** QA (accountable), TL (sign-off)  
**Estimate:** 4 hours  
**Depends on:** HF-13, HF-15, HF-16

**Description:** Produce reproducible, offline evidence that the implemented
modular monolith meets the MVP architecture acceptance criteria before HF-18
packages it for a Space. HF-17 verifies the delivered deterministic and
degraded-mode behavior; it does not add product features, live-provider
credentials, browser automation infrastructure, or deployment changes.

**Specification:**

- Establish one repeatable offline verification command set: the complete test
  suite, configured lint/format checks, and a whitespace/diff check. It must
  run with no network access, API key, external LLM, live provider, or Gradio
  browser. Record the command, result, test count, duration, environment, and
  non-blocking warnings in the test report; never record secret values.
- Verify the architecture test pyramid rather than only a pass count:
  1. Unit coverage must exercise typed input/output rejection; thermal-risk
     and route-exposure aggregation/incomplete data; delivery constraints,
     ranking, material-improvement and no-action paths; pedestrian preference
     profiles and detour rejection; construction isolation; deterministic
     fallback; and every relevant policy reason code.
  2. Offline integration coverage must drive Delivery and CoolRoute through
     normalized mock/demo providers, exposure, optimization, candidate summary,
     decision/fallback, policy authorization, and in-memory state application.
     Cover initial and changed snapshots, stale/non-applying decisions,
     duplicate decision application, and session/configuration/snapshot cache
     isolation.
  3. UI smoke/acceptance coverage must load all four tabs and invoke callback
     functions without a browser. Assert rendered values reproduce returned
     view data, reset creates a clean per-tab session, safe errors do not leak
     exception details, and callbacks do not perform provider/engine/optimizer/
     policy work directly.
- Run a deterministic failure-drill matrix with doubles for each boundary:
  FortyGuard timeout, retryable connection error, malformed/oversized thermal
  response, cached thermal fallback, simulated thermal fallback, routing
  timeout/connection error/malformed geometry, unavailable or timed-out agent,
  malformed/unknown agent decision, and an unavailable UI service. For every
  row assert the prescribed result: a bounded retry or failure, the matching
  demo/cache fallback, truthful source/freshness/provenance, policy-valid or
  explicitly non-applying outcome, and no secret/prompt/raw exception text.
- Perform the following manual acceptance script against local demo mode with
  external providers disabled, recording PASS/FAIL and a concise observation
  for every step:
  1. Start the app without secrets and confirm all four tabs load with the
     modeled-exposure/non-medical wording and no live-data claim.
  2. In Delivery Fleet, run the initial scenario, inspect baseline/current/
     recommended comparison, provenance, candidate reasons, lifecycle events,
     and then simulate the material thermal change. Confirm the displayed
     action and selected plan are policy-authorized. Reset and rerun.
  3. In CoolRoute, run each `Balanced`, `Cooler`, and `Faster` preference,
     inspect fastest/coolest/reference/recommended rows and source labels, then
     simulate the hotspot change. Confirm the action/no-action result is
     traceable to displayed metrics. Reset and rerun.
  4. In Construction Demo, compare fixed original/alternative schedules,
     confirm the explicit demo-only/no-integration wording, then reset and
     rerun. Confirm it does not alter Delivery or CoolRoute state.
  5. Confirm the About page describes only the implemented single-process,
     session-local, no-database architecture and its provider → deterministic
     calculation → bounded agent/fallback → policy → authorized-state flow.
  6. Force at least one safe callback failure and one provider/agent fallback
     using existing test/double paths. Confirm controls permit reset/retry,
     affected results show the approved fallback label, and no stack trace,
     credential, prompt, provider payload, or raw exception appears.
- Review structured audit output from the failure drills. Verify correlation,
  scenario/journey, snapshot, configuration (where applicable), provider,
  outcome, attempt/timing, candidate, decision/action/selected-option, policy,
  fallback, and safe error-category facts. Verify agent start/success/failure
  events are high-level only; do not treat server logs as UI timelines.
- Create a versioned HF-17 test report and acceptance checklist in `docs/`
  containing: commit/revision under test; commands and results; automated
  coverage/failure-drill matrix; manual-script evidence; known warnings;
  defects; and QA recommendation. Record only safe IDs/statuses, never raw
  logs containing sensitive data.
- Triage every discovered defect. P0 (security disclosure, unsafe action,
  incorrect safety/provenance claim, deterministic failure, startup failure,
  or broken P0 demo) blocks HF-18. P1 requires an owner, mitigation, and
  explicit TL acceptance; P2 may be deferred with rationale. Re-run affected
  checks after each fix and update the report rather than relying on verbal
  confirmation.

**Acceptance criteria:**

- The documented offline command set passes from a clean environment with no
  live-provider, LLM, API-key, or browser dependency; lint/format/diff checks
  also pass or have an explicitly approved, non-security exception.
- Automated evidence covers every layer in Architecture §21.1 and all HF-16
  degraded paths. Failure drills prove bounded behavior, correct deterministic
  fallback order, truthful `LIVE`/`CACHED`/`SIMULATED` labels, policy-before-
  mutation, cache/session isolation, and redaction of injected sentinel
  secrets/prompts/exception text.
- The manual script passes for Delivery Fleet, CoolRoute, Construction Demo,
  and About / Architecture. Delivery and CoolRoute each demonstrate their
  expected initial and changed-snapshot outcome; every populated result is
  explainable from visible metrics, provenance, candidate comparison, and safe
  operational events. All tabs reset and rerun independently in one browser
  session.
- The report includes reproducible evidence, a completed checklist, and a
  severity-triaged defect list. No P0 defect is open; every accepted P1 has a
  documented owner, mitigation, and TL sign-off. QA recommends release and TL
  records final readiness approval before HF-18 begins.

**Deliverables:** versioned offline test report; completed manual acceptance
checklist; automated/failure-drill matrix; severity-triaged defect and
resolution notes; QA release recommendation and TL readiness sign-off.

## HF-18 — Prepare Hugging Face Space and deployment documentation

**Priority:** P0  
**Owner:** QA/TL  
**Estimate:** 3 hours  
**Depends on:** HF-16, HF-17

**Description:** Package the HF-17-approved release as a reproducible, offline-safe,
single-process Hugging Face Gradio Space. This task prepares and verifies the
repository and operational documentation; publishing a Space or entering real
Secrets remains a release-owner action.

**Specification:**

- Add version-controlled Hugging Face Space metadata to the repository README
  for the Gradio SDK. It must identify `app.py` as the app file and use an SDK
  version compatible with the constrained Gradio dependency range. Keep the
  Space title/description and visible safety wording consistent with the MVP;
  do not present simulated or cached thermal data as live.
- Keep `app.py` as an import-safe Space entry point: constructing the exported
  Gradio application must not call `launch()`, read a local credential file, or
  require network access. The process remains one Gradio application with
  repository scenarios and session/in-memory state only—no database,
  migrations, background worker, queue, broker, or hosted model.
- Audit the deployment dependency manifest. Constrain runtime dependencies to
  the supported Python/Gradio/Pydantic/HTTP client set, keep development-only
  tooling out of the Space runtime where practical, and document the supported
  Python version. Confirm ignored files exclude `.env`, virtual environments,
  logs, and generated local artifacts; do not add an actual credential or
  provider response to the repository.
- Define and document a capability-accurate configuration matrix. Separate
  public mode flags and endpoints from optional Space Secrets, specify their
  defaults and validation/failure behaviour, and state which integrations are
  actually wired in this MVP:
  - deterministic demo is the required no-secret default (`DEMO_MODE=true`,
    demo/auto thermal resolution, demo routing, and LLM disabled);
  - live FortyGuard requires `THERMAL_DATA_MODE=live`,
    `FORTYGUARD_INTEGRATION_ENABLED=true`, an approved absolute HTTPS
    `FORTYGUARD_BASE_URL`, and the `FORTYGUARD_API_KEY` Space Secret;
  - external routing requires `ROUTING_PROVIDER=external` and
    `ROUTING_API_KEY`; remote LLM use requires `LLM_ENABLED=true`, `LLM_MODEL`,
    `LLM_BASE_URL`, and `LLM_API_KEY`. Do not claim that adding Secrets alone
    enables a provider unless its production adapter is wired and exercised;
    otherwise label it configured-but-unavailable and retain the deterministic
    fallback.
- Document setup, local run, offline quality commands, Space configuration,
  Secrets entry, reset/session behaviour, provider/fallback behaviour,
  data-source/freshness labels, limitations, and the single-process
  architecture. State that restart clears in-memory/session state and that the
  product provides modeled exposure comparisons, not medical or safety claims.
- Add a deployment-readiness record in `docs/` that names the revision tested,
  exact clean-environment commands/results, metadata and dependency checks,
  no-secret startup evidence, one complete deterministic Delivery or CoolRoute
  workflow, and any provider capability limitations. Reference the completed
  HF-17 QA/TL evidence; record only safe categories/identifiers, never secrets,
  prompts, raw payloads, or stack traces.
- Run a clean-environment, network-disabled readiness check with no `.env` or
  provider credentials: install from the deployment manifest, import/build the
  Space application, and execute the chosen deterministic workflow. Confirm
  that invalid explicit live configuration fails at startup with a safe,
  actionable configuration category, while missing optional credentials select
  demo mode. Run the documented quality suite and `git diff --check`.
- Treat the Architecture §19 timing limits as engineering targets. Record
  measured warm-start/deterministic-demo timings when the environment permits,
  but do not turn noisy shared-host timing into an acceptance failure. Verify
  instead that startup does not make outbound calls and that external paths
  retain the HF-16 timeout, retry, bounded-worker, and truthful fallback
  behaviour.
- Do not create, publish, or modify a remote Hugging Face Space, configure
  production Secrets, or invoke live providers without explicit release-owner
  authorization. Supply a concise handoff checklist for those manual actions.

**Acceptance criteria:**

- The repository is recognized as a Gradio Space using version-controlled
  metadata and `app.py`; its constrained runtime dependency manifest installs
  in the documented supported Python environment.
- With network access disabled and no `.env`/Secrets, the application builds
  successfully and a deterministic Delivery or CoolRoute path completes with
  simulated/cached provenance and no live-data claim. No startup network call,
  credential requirement, database, or external infrastructure dependency is
  introduced.
- The README and configuration matrix accurately distinguish defaults, public
  configuration, Space Secrets, validation rules, live wiring status, and
  deterministic fallback. A valid secret is never committed or printed, and
  unsupported live adapters are not represented as operational.
- The deployment-readiness record contains reproducible clean-environment
  evidence, HF-17 release-evidence reference, dependency/metadata checks,
  workflow result, known limitations, and the manual Space handoff checklist.
- The documented offline tests, lint/format checks, and diff check pass. No P0
  HF-17 defect is reopened; existing HF-16 timeout/retry/fallback, audit, and
  safe-error guarantees remain intact.

**Deliverables:** Space-ready repository and metadata; deployment-focused
README; accurate Secret/configuration and capability matrix; clean-environment
deployment-readiness record; release-owner Space handoff checklist.

## HF-19 — Rehearse and package the judge demonstration

**Priority:** P1  
**Owner:** PM (lead), BO and TL  
**Estimate:** 2 hours  
**Depends on:** HF-17, HF-18

**Description:** Package and rehearse a short, evidence-led judge demonstration
of the released MVP. The presentation must prove the two primary workflows,
thermal-data influence, deterministic/policy-controlled decisions, and
offline-safe fallback behaviour; it must not imply that an optional live
provider or remote agent is operating when it is not.

**Specification:**

- Use the HF-17 accepted demo scenarios and the HF-18 Space-ready package as
  the source of truth. Rehearse in no-secret deterministic demo mode first;
  it is the required presentation path. A live FortyGuard view is optional
  only after the release owner has completed the HF-18 Space handoff and can
  verify its source/freshness label. Never make the primary demonstration
  depend on live routing, live LLM/CrewAI, or a remote Space being available.
- Create a versioned judge-demo script and cue sheet in `docs/` with a
  4–6-minute time budget, presenter/backup presenter, exact starting state,
  click sequence, expected visible evidence, spoken claim, and recovery step
  for every segment. Capture the revision, configuration version, data mode,
  and date rehearsed; do not capture credentials, raw payloads, prompts, or
  chain-of-thought.
- Timebox the required narrative as follows, using the values actually
  displayed by the current build rather than pre-scripted or invented numbers:
  1. **Opening (about 30 seconds):** identify the product as an operational
     comparison of modeled environmental thermal exposure, not medical advice
     or a safety guarantee. State whether the displayed data is `SIMULATED`,
     `CACHED`, or `LIVE`.
  2. **Delivery Fleet (about 90 seconds):** run the baseline and show the
     baseline/current/recommended comparison, candidate alternatives, the
     selected action/option, source/freshness, and constraint trade-off. Then
     simulate the material thermal change and show the re-evaluation, changed
     snapshot, authorized action, and safe lifecycle/fallback event.
  3. **CoolRoute (about 90 seconds):** contrast at least two of `Balanced`,
     `Cooler`, and `Faster`; show the fastest/coolest/reference/recommended
     comparison and explain how the stated preference changes the
     deterministic trade-off. Simulate the hotspot change and show the
     traceable action or valid no-action outcome.
  4. **Construction extension and architecture (about 45 seconds):** show the
     fixed original/alternative schedules, explicit demo-only/no-integration
     wording, and independent reset. Use About / Architecture to trace
     provider data → deterministic calculation/optimization → bounded agent
     seam or deterministic fallback → policy authorization → session-local
     state; do not expose hidden reasoning.
  5. **Close and reset (about 30 seconds):** reset/rerun the selected primary
     tab, restate the active provenance/fallback label, and invite questions.
- Prepare concise, evidence-backed answers to the judge questions: (a) thermal
  snapshots change deterministic exposure/ranking inputs; (b) the optional
  agent boundary may select only from validated candidates, while this
  no-secret build truthfully uses the deterministic fallback; (c) Pydantic and
  policy validation authorize before state mutation; (d) no-action is valid
  when no eligible alternative provides material improvement; and (e) the
  results are modeled operational comparisons, not medical claims. Point to
  the visible metric/candidate/provenance/event that supports each answer.
- Create a fallback runbook covering browser/UI load failure, unavailable live
  thermal data, unavailable routing, unavailable/timed-out agent, and a stale
  or failed demo interaction. For each, record the recovery action (use the
  no-secret local or deployed demo, reset/rerun, or switch to the prepared
  screen/evidence), the approved `SIMULATED`/`CACHED`/fallback wording, and
  the explicit claim that must not be made. The runbook must preserve the
  approved safe UI copy and must never hide a fallback.
- Prepare a minimal presentation package: script/cue sheet, fallback runbook,
  one screenshot or short recording per required primary transition, and a
  one-page evidence map from each evaluation claim to its demo step, visible
  UI fact, and supporting HF-17/HF-18 verification artifact. Screenshots and
  recordings must show no secrets, raw exception text, provider payload, or
  private agent reasoning.
- Run at least one timed rehearsal in deterministic no-secret mode with PM,
  BO, and TL. Record elapsed time, deviations, recovery result, terminology/
  provenance review, and open defects in a versioned rehearsal record. Treat
  a misleading source/freshness, medical/safety, or agent-availability claim;
  inability to complete either primary flow; or unlabelled fallback as P0.
  Correct it and rehearse again. Construction polish, optional live views, and
  advanced visual polish may be omitted before a primary workflow or fallback
  label is omitted.
- This task does not authorize publishing a Space, entering production Secrets,
  calling live providers, or claiming a production SLA. Those remain
  release-owner actions governed by HF-18.

**Acceptance criteria:**

- A presenter and backup presenter can complete the 4–6-minute deterministic
  no-secret story from a clean session without an external-provider dependency.
  It shows Delivery baseline and material-change
  re-evaluation, CoolRoute preference comparison and hotspot re-evaluation,
  the fixed Construction extension, reset/rerun, and the architecture path.
- Every spoken evaluation claim is supported by a visible current metric,
  comparison, source/freshness label, candidate/action, policy outcome, or
  safe operational event. No claim treats simulated/cached data as live,
  attributes deterministic metrics to an agent, exposes private reasoning, or
  makes a medical/safety/production claim.
- The fallback runbook successfully covers the required failure conditions and
  preserves approved source/freshness and fallback wording. It includes a
  demonstrated route to complete the core story with every external provider
  unavailable.
- The evidence map and rehearsal record reference the accepted HF-17 report
  and HF-18 readiness record, identify the revision/configuration/data mode,
  and contain no sensitive material. No P0 defect remains open.
- PM, BO, and TL record release approval after the successful rehearsal.

**Deliverables:** versioned judge-demo script/cue sheet; fallback runbook;
claim-to-evidence map; approved screenshots/short recording set; timed
rehearsal record and defect log; PM/BO/TL release approval.

---

# Cross-functional specifications

## Decision and authorization contract

All action-producing paths must use this sequence:

```text
Provider data → deterministic risk/exposure calculation → candidate optimization
→ CrewAI structured decision (or deterministic fallback) → Pydantic validation
→ policy validation → in-memory action → KPI/event update
```

Allowed actions: `KEEP_CURRENT_PLAN`, `NO_ACTION`, `SELECT_ALTERNATIVE_ROUTE`, `REORDER_DELIVERIES`, `REPLAN_DELIVERIES`, `REPLAN_PEDESTRIAN_ROUTE`, `REQUEST_NEW_THERMAL_DATA`, `RESCHEDULE_CONSTRUCTION_DEMO`.

The policy validator must reject unknown actions, invalid selected IDs, actions incompatible with the current mode, and plans that violate configured constraints. Explanations must cite supplied metrics; they must never invent observations or claim physical-health effects.

## Minimum data/UI disclosure contract

Every result must expose:

- data source and freshness (`live`, `cached`, or `simulated`);
- observation/forecast time and retrieval time;
- modeled—not medical—thermal exposure terminology;
- alternatives considered, selected action and measurable trade-off;
- a visible fallback status when an external provider is unavailable.

## Release gates and de-scope order

If time becomes constrained, de-scope in this exact order:

1. Advanced map/heat-overlay polish (retain tables/KPIs).
2. Construction Demo (retain its scenario data for later).
3. Live routing integration (retain `DemoRoutingProvider`).
4. Live FortyGuard/LLM integration only if the deterministic, clearly labelled fallback remains.

Never de-scope: deterministic exposure engine, delivery comparison, pedestrian comparison/preference, policy validation, no-action behavior, fallback labels, or primary-mode tests.

## Success measures for the four-day MVP

- Both primary modes produce a baseline, alternatives, a selected valid action and a metric comparison.
- A thermal-snapshot change can cause a documented re-evaluation.
- At least one fixed scenario shows a lower modeled exposure while staying inside operational limits.
- The application works with all external providers unavailable.
- A judge can see that FortyGuard data changes scoring/ranking and that CrewAI decides only within code-enforced boundaries.
