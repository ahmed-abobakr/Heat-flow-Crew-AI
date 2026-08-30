# HF-19 Fallback Runbook

**Version:** 1.0  
**Status:** Ready for rehearsal  
**Primary recovery:** Continue the no-secret deterministic demo; do not hide a
fallback or replace it with an unsupported live claim.

| Condition | Recovery action | Required visible wording/evidence | Do not claim |
|---|---|---|---|
| Remote Space or browser UI will not load | Open the local no-secret app in a clean session. If that is unavailable, use the approved capture for the same transition and state that it is recorded deterministic-demo evidence. | Demo disclosure and modeled-exposure limitation. | That a remote Space, live provider, or browser check completed when it did not. |
| FortyGuard/live thermal request unavailable, slow, or rejected | Leave Secrets unset or return to deterministic demo mode; reset and rerun the affected tab. | `Simulated thermal data` or `Cached thermal data` with truthful source/freshness. | Live/current/real-time thermal data. |
| Routing provider unavailable | Keep `ROUTING_PROVIDER=demo`; reset and rerun the route workflow. | `Predefined demo route geometry is being used because live routing is unavailable.` | That a live routing provider selected or supplied the route. |
| Agent unavailable or timed out | Retain `LLM_ENABLED=false` for the core demo; reset/rerun if required. | `Agent unavailable. A deterministic policy selected the best validated option.` | That CrewAI/LLM calculated the metrics or made an unrestricted decision. |
| Stale, failed, or safe-error interaction | Do not expose a raw error. Use Reset demo, rerun from the clean state, and if needed use the prepared capture/evidence map. | Safe reset/retry guidance plus existing source/fallback label. | That the old result was applied, or any raw exception/payload/credential detail. |
| A required label, candidate row, or policy outcome is missing | Stop the live walkthrough, record a P0 rehearsal defect, and switch to the matching approved capture only if it shows the current accepted build. Rehearse again after correction. | Capture must show provenance, selected action/no-action, and limitation wording. | That the requirement was demonstrated. |

## Fallback decision order

1. Continue with the live local UI in no-secret deterministic mode.
2. Reset and rerun the affected workflow from a clean session.
3. Use the approved capture plus the [claim-to-evidence map](hf-19-claim-evidence-map.md).
4. If neither path shows the required truthful label and policy evidence, stop
   the rehearsal and record a P0 defect. Do not substitute a verbal claim.

## Preflight before presenting

- Confirm all tabs load and the active source/freshness label is truthful.
- Confirm Reset demo works on the selected primary tab.
- Keep local demo startup instructions available.
- Keep the approved capture manifest available, but do not represent a capture
  as a successful live interaction.
- Do not enter production Secrets or enable unavailable external adapters.
