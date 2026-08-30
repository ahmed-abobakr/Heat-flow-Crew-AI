# HF-19 Judge Demonstration Script and Cue Sheet

**Version:** 1.0  
**Status:** Ready for timed human rehearsal  
**Primary mode:** No-secret deterministic demo  
**Target duration:** 4–6 minutes  
**Owners:** PM (presenter), BO (backup presenter), TL (technical evidence)  
**Revision / configuration version / rehearsal date:** Record in the companion
[rehearsal record](hf-19-rehearsal-record.md) immediately before the run.

## Required starting state

1. Start a clean browser session with the default no-secret configuration:
   `DEMO_MODE=true`, `THERMAL_DATA_MODE=auto`, `ROUTING_PROVIDER=demo`, and
   `LLM_ENABLED=false`.
2. Confirm all four tabs load. Do not enter provider Secrets or enable an
   unsupported external routing or LLM adapter.
3. If a remote Space is unavailable, use the local demo. The core story must
   not depend on a live provider, remote Space, or external network.

## Timed script

| Time | Presenter action | Spoken claim | Visible proof / recovery |
|---|---|---|---|
| 0:00–0:25 | Open Delivery Fleet and point out the demo and limitation copy. | “HeatFlow compares modeled environmental thermal exposure for operational planning. It is not medical advice and does not guarantee safety.” | Confirm the active data label is `SIMULATED` or `CACHED`; never call it live or real-time. If labels are absent, stop and use the fallback runbook. |
| 0:25–1:35 | Run the Delivery demo. Show baseline, active/current, recommended comparison, candidate rows, source/freshness, selected action/option, and lifecycle events. | “The deterministic engine scores the validated alternatives against operational constraints. The displayed selected option is authorized only after policy validation.” | Read the displayed exposure/time/constraint trade-off; do not invent or pre-state values. Show the candidate and policy evidence. |
| 1:35–1:55 | Click Simulate thermal change in Delivery Fleet. | “A material thermal change creates a new snapshot and re-evaluates the same validated alternatives.” | Show the changed snapshot (`delivery_thermal_changed`), selected action/option, and a safe provider/decision event. If the interaction fails, reset and continue with the prepared evidence capture. |
| 1:55–2:35 | Open CoolRoute, choose `Balanced`, and run the demo. | “Preference changes the deterministic trade-off between time and modeled exposure; it does not override operational validation.” | Show fastest, coolest, reference, recommended rows, candidate reasons, and provenance. |
| 2:35–2:55 | Simulate the CoolRoute hotspot change. | “The changed snapshot is evaluated again. A policy-valid no-action is also an acceptable outcome when no eligible alternative materially improves.” | Show `pedestrian_thermal_changed` and the resulting action or no-action with its visible reason. |
| 2:55–3:20 | Reset, choose `Cooler`, and run again. | “The Cooler preference makes the exposure-weighted comparison explicit, while reset creates a fresh session-local run.” | Compare the recommended row to the previous preference; show reset/rerun works without leakage. |
| 3:20–4:00 | Run Construction Demo, then open About / Architecture. | “Construction is a fixed, demo-only extension; it has no live construction-system integration. The shared flow is provider data → deterministic calculation/optimization → bounded agent seam or deterministic fallback → policy authorization → session-local state.” | Show original/alternative schedule comparison, demo-only wording, and About architecture. Do not expose prompts or hidden reasoning. |
| 4:00–4:30 | Reset the active primary tab and close. | “When providers are unavailable, the visible fallback remains truthful and the deterministic policy path still completes the demo.” | Show reset/rerun availability and restate the active provenance/fallback label. Invite questions. |

## Required question answers

| Judge question | Concise answer | Evidence to point at |
|---|---|---|
| Why does thermal data matter? | Snapshot values are normalized into deterministic exposure scores; a material snapshot change can change the ranking/action. | Delivery/CoolRoute comparison, changed snapshot, and candidate rows. |
| Why use an agent? | The bounded optional agent seam may select only from already validated candidates. In this no-secret build, it is unavailable and the deterministic fallback makes the same policy-validated decision. | Safe lifecycle/fallback event, selected option, policy result. |
| Can it take an unsafe or arbitrary action? | No. Schema and policy validation restrict action type, selected ID, constraints, and current snapshot before in-memory state changes. | Candidate eligibility, policy outcome, and About architecture. |
| What if no route materially improves? | No-action is a valid, traceable policy outcome; the product does not force a plan change. | Candidate reasons and visible no-action wording when shown. |
| Is this medical or live safety guidance? | No. It is a modeled operational comparison. The source/freshness label says whether data is simulated, cached, or live. | Limitation copy and provenance panel. |

## Presenter guardrails

- Use the current displayed values and labels; never recite fabricated metrics.
- Do not call demo/cached data live, real-time, safe, safest, or medical advice.
- Do not claim a live routing provider or remote LLM/CrewAI producer ran in the
  default build.
- Do not display credentials, raw provider payloads, raw exception text,
  prompts, or private agent reasoning.
- Follow [approved UI copy](approved-ui-copy.md) and switch to the
  [fallback runbook](hf-19-fallback-runbook.md) immediately if a required
  visible label or workflow is unavailable.
