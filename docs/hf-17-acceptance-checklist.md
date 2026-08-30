# HF-17 Manual Acceptance Checklist

**Run in:** local demo mode with provider/LLM credentials absent or disabled.  
**Operator:** QA/TL attestation supplied by project owner  
**Date/time:** 2026-08-30  
**Revision:** `8cfda0f` plus the HF-15–HF-17 worktree changes

Do not paste logs, credentials, prompts, provider payloads, or stack traces
into this record. Record only PASS/FAIL and safe scenario/status identifiers.

## Startup and global boundaries

- [x] App starts without secrets and all four tabs load: Delivery Fleet,
      CoolRoute, Construction Demo, About / Architecture.
- [x] Global and per-mode copy says modeled thermal exposure and includes the
      non-medical limitation; no screen claims a medical/safety outcome.
- [x] Demo/cached data is never labelled live or real-time.
- [x] No browser-visible error exposes a stack trace, credential, prompt,
      provider payload, or raw exception message.

## Delivery Fleet

- [x] Run the initial demo in one click; inspect baseline/current/recommended
      KPIs, candidate comparison, reasons, provenance, and lifecycle timeline.
- [x] Confirm thermal source, freshness, observation/forecast time, retrieval
      time, and route/provider fallback status are truthful and visible.
- [x] Simulate the material thermal change; confirm the new snapshot/context,
      selected action/plan, and displayed explanation follow calculated metrics.
- [x] Reset and rerun; pre-run view returns and the new run contains no state
      from the previous workflow.

## CoolRoute

- [x] Run `Balanced`; verify fastest, coolest, reference, and recommended rows
      plus provenance, route metrics, candidate reasons, and safe events.
- [x] Reset and run `Cooler`; verify the expected cooler recommendation.
- [x] Reset and run `Faster`; verify the expected faster recommendation.
- [x] From `Balanced`, simulate the hotspot change; verify the changed snapshot
      and traceable action/no-action result without any unsupported live claim.
- [x] Reset and rerun; no state leaks from Delivery Fleet or a previous route
      session.

## Construction Demo and About

- [x] Run Construction Demo; compare fixed original and alternative schedules,
      conflicts, KPIs, decision, provenance, and safe timeline.
- [x] Confirm the page says it is a demonstration and not integrated with a
      live construction-management system.
- [x] Reset and rerun Construction; confirm Delivery Fleet and CoolRoute state
      remain unchanged.
- [x] Confirm About / Architecture describes only the implemented
      single-process, session-local, no-database flow: normalized data →
      deterministic calculation → bounded agent/fallback → policy validation →
      authorized in-memory update.

## Degraded-mode spot checks

- [x] Exercise an existing safe provider or agent fallback path; affected UI
      shows `Cached thermal data`, `Simulated thermal data`, `Demo route
      geometry`, or deterministic fallback wording as applicable.
- [x] Exercise an existing safe callback failure path; the UI provides a
      concise reset/retry message and remains usable.
- [x] Confirm reset/retry is available after the degraded-mode check.

## Sign-off

**Result:** [x] PASS  [ ] FAIL  
**Safe observations / defect IDs:** Manual QA verified the checklist; no P0/P1
defect reported.

**QA recommendation:** [x] Release  [ ] Block  
**QA signature:** QA attestation supplied by project owner  
**TL approval:** Approved by project owner
