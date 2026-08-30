# HF-17 Offline Verification Report

**Status:** Accepted for release: automated gates, manual QA checklist, and
TL readiness approval complete  
**Executed:** 2026-08-30  
**Revision under test:** `8cfda0f` plus the uncommitted HF-15–HF-17 worktree changes  
**Runtime:** Python 3.12, local repository checkout, demo configuration, no
provider credentials or live external dependencies. The offline acceptance
probe also ran with a stripped process environment and only a minimal system
`PATH` required for third-party Gradio import.

## Reproducible command results

| Command | Result | Evidence |
|---|---|---|
| `python -m pytest -q` | PASS | 268 passed in 12.84s |
| Sanitized-environment acceptance probe | PASS | 1 passed in 5.53s; no user environment values, credentials, or configuration supplied |
| `ruff check src tests app.py` | PASS | No violations |
| `ruff format --check src tests app.py` | PASS | 72 files already formatted |
| `git diff --check` | PASS | No whitespace errors |

The initial formatting check found 18 mechanically unformatted Python files.
`ruff format src tests app.py` was applied, then every gate above was rerun.

Non-blocking test output: 24 Gradio deprecation warnings about the future
`row_count` API. The warnings contain no secrets, do not affect the test
results, and should be addressed before the Gradio 6 upgrade.

## Automated coverage evidence

| Verification area | Result | Representative offline evidence |
|---|---|---|
| Typed boundaries, deterministic risk/exposure, delivery constraints and optimization | PASS | `test_domain_models.py`, `test_thermal_risk.py`, `test_route_exposure.py`, `test_delivery_constraints.py`, `test_delivery_optimizer.py` |
| Pedestrian profiles, detour eligibility, changed snapshots, and session cache | PASS | `test_pedestrian_optimizer.py`, `test_delivery_workflow.py`, `test_cool_route_ui.py` |
| Policy, fallback, stale/duplicate decision handling, and no-action | PASS | `test_decision_pipeline.py`, `test_decision_executor.py`, `test_construction_demo.py` |
| Provider timeout/retry, malformed response, and deterministic fallback | PASS | `test_thermal_providers.py`, `test_routing_providers.py`, `test_delivery_workflow.py` |
| UI composition, reset/session isolation, provenance/fallback labels, and safe callback failures | PASS | `test_delivery_fleet_ui.py`, `test_cool_route_ui.py`, `test_construction_demo_ui.py`, `test_hf17_acceptance.py` |
| Scripted primary-journey acceptance | PASS | `test_hf17_acceptance.py` drives all three operational flows, change snapshots, policy application, session continuity, Construction isolation, and all four tabs without a browser or live dependency |
| Structured audit events, selected option/policy facts, agent lifecycle, and redaction | PASS | `test_observability.py`, `test_config.py`, `test_thermal_providers.py` |

## HF-16 failure-drill matrix

| Boundary or condition | Expected safe result | Automated status |
|---|---|---|
| FortyGuard timeout/connection error | Bounded retry, then cached or simulated thermal fallback | PASS |
| Malformed or oversized thermal payload | Rejected payload, safe deterministic thermal fallback | PASS |
| Routing timeout/connection error | Retry, then `Demo route geometry` fallback | PASS |
| Malformed routing output | Rejected geometry, demo routing fallback | PASS |
| Unavailable, timed-out, or malformed agent result | Bounded agent call, deterministic selection, policy validation | PASS |
| Stale/duplicate/no-action decision | Non-applying or idempotent state outcome | PASS |
| Cache/session/configuration isolation | No cross-session or stale-context reuse | PASS |
| Provider or callback exception containing a sentinel secret | Safe UI/log/audit output with no secret or raw exception text | PASS |

All automated tests use repository fixtures, mocks, injected transports, or
deterministic fallback producers. They do not need a network connection, API
key, live LLM, or interactive browser.

The scripted primary-journey acceptance test monkeypatches
`socket.socket.connect` to fail immediately. It still passes under the
sanitized process environment, proving the exercised app composition and demo
paths neither open a network connection nor depend on inherited credentials.

## Manual acceptance and release decision

The companion [HF-17 manual acceptance checklist](hf-17-acceptance-checklist.md)
was completed as PASS on 2026-08-30. The project owner supplied the QA release
recommendation and TL readiness approval after browser verification. Automated
callback tests remain supporting evidence, not a replacement for visual QA.

## Defects and triage

| Severity | Status | Finding / mitigation |
|---|---|---|
| P0 | None observed in automated verification | No blocker found by the recorded gates. |
| P1 | None observed in automated verification | No P1 blocker found by the recorded gates. |
| P2 | Deferred before Gradio 6 | Replace deprecated tuple `row_count` usage. Owner: UIE. Mitigation: pin Gradio below 6 as declared. |

**QA recommendation:** Release. Automated and manual evidence is complete.

**TL readiness approval:** Approved by project owner on 2026-08-30
