# CoolRoute — Manual Demo Checklist (HF-11)

**Version:** 1.0  
**Task:** HF-11 — Implement CoolRoute tab and interaction flow  
**Owner:** UIE  
**Time zone used for display:** `Africa/Cairo`

Use this checklist to walk the two CoolRoute stories from a clean browser session with
demo providers only (no credentials, live APIs, or network required).

## Story 1 — Initial preference selection

1. Open the app and go to the **CoolRoute** tab.
2. Confirm the pre-run screens show:
   - the demo/journey disclosure (simulated route geometry and modeled results);
   - product limitation copy ("not medical advice … does not guarantee safety");
   - validated origin and destination coordinates;
   - `Run demo` enabled, `Simulate hotspot change` **disabled**.
3. Select **Balanced** and click `Run demo`.
   - Optimizer recommendation is `walk_route_balanced`, labelled **pending validation — not
     selected or applied**.
   - Summary shows scenario `pedestrian_cairo_walk`, active snapshot, fastest, coolest
     eligible, reference, and recommended route IDs.
   - Thermal provenance shows `Simulated thermal data` (never `Live`).
   - Candidate table lists exactly 3 routes with eligibility, reasons, walking time,
     distance, modeled exposure, high-heat minutes, weighted cost, rank, and deltas.
   - KPI comparison shows fastest, coolest eligible, reference, and recommendation rows.
   - Route view shows the segment fallback sequence (coordinates, distance, duration).
   - Activity timeline lists the ordered safe events (scenario, provider, route admission,
     scoring, optimization).
4. Reset, then re-run with **Cooler** → recommendation `walk_route_coolest`; **Faster** →
   `walk_route_fastest`.
5. `Reset demo` clears the view; the next run starts from a fresh state with no leakage.

## Story 2 — Simulated hotspot change (re-evaluation)

1. Run **Balanced** first (`walk_route_balanced`).
2. Click `Simulate hotspot change`.
   - A distinct new context appears: recommendation becomes `walk_route_coolest`.
   - Prior snapshot `pedestrian_thermal_initial` and current `pedestrian_thermal_changed`
     are both identified; prior comparisons are retained and **display-only**.
   - No screen claims the route was selected, authorized, or applied.
3. Confirm the candidate table still shows 3 routes with truthful freshness/provenance.

## Termination checks

- [ ] No screen ever says "Live"/"real-time" for cached or simulated data.
- [ ] Missing/incomplete values render as `Unavailable`, never `0`.
- [ ] Provider fallback (`Demo route geometry`, `Simulated thermal data`) is visible and
      labelled; no fallback is hidden.
- [ ] Terminology follows `docs/approved-ui-copy.md` (modeled exposure, relative risk,
      no-medical-advice) and includes no prohibited copy.
- [ ] No callback/route view implies an applied route; optimizer output is always marked
      *pending validation* until HF-12/HF-13 provide an authorized application result.
