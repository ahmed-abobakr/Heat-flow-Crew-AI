# HeatFlow AI — Approved UI Copy

**Version:** 1.0.0  
**Applies to:** Delivery Fleet, CoolRoute, Construction Demo, and fallback/error states
**Status:** Approved by Product Manager on 2026-08-23

## Product limitation

> HeatFlow compares modeled environmental thermal exposure for operational planning. It is not medical advice, does not predict heat illness, and does not guarantee safety.

## Source and freshness labels

| Situation | Approved label |
|---|---|
| Live provider response | `Live thermal data from {source}. Observation/forecast time: {observation_time}. Retrieved: {retrieved_at}.` |
| Cached fallback | `Cached thermal data from {source}. Observation/forecast time: {observation_time}. Retrieved: {retrieved_at}.` |
| Simulated demo | `Simulated thermal data used for this demo. Observation time: {observation_time}.` |
| Demo route fallback | `Predefined demo route geometry is being used because live routing is unavailable.` |
| LLM/CrewAI fallback | `Agent unavailable. A deterministic policy selected the best validated option.` |

## Decision and comparison copy

| Situation | Approved label |
|---|---|
| Selected alternative | `Selected because it changes modeled thermal exposure by {exposure_delta} while changing travel time by {time_delta}, with {constraint_status}.` |
| No action | `No action: no valid alternative provided material improvement under the configured operational constraints.` |
| Material change | `A material thermal change was detected. HeatFlow re-evaluated the available validated alternatives.` |
| Invalid alternative | `Not eligible: {policy_reason}.` |
| Unscorable route | `Insufficient thermal data to calculate modeled exposure for this route.` |

## Scenario labels

> Demo scenario — delivery orders, traffic assumptions, route geometry, and modeled results are simulated unless clearly labelled otherwise.

> Demonstration scenario — not integrated with a live construction-management system.

## Prohibited copy

- “Safe route” or “safest route”
- “Prevents heat stroke”
- “Reduced real worker health risk by X%”
- “Real-time” when data freshness is cached or simulated
- “The AI calculated the temperature/exposure”
