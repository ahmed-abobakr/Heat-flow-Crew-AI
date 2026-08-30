# HF-19 Presentation Capture Manifest

**Version:** 1.0  
**Status:** Pending manual capture during approved rehearsal  
**Storage rule:** Keep captures in the approved presentation channel or attach
them to the release record. Do not commit provider payloads, credentials,
prompts, raw exceptions, or private agent reasoning.

| Capture ID | Required transition | Must visibly include | Status / location |
|---|---|---|---|
| CAP-01 | Delivery initial result | Provenance, baseline/current/recommended comparison, candidates, selected action/option, and policy/safe event. | Pending |
| CAP-02 | Delivery material-change result | Changed snapshot, re-evaluation, selected action/option, and truthful fallback/provenance. | Pending |
| CAP-03 | CoolRoute preference result | At least Balanced and Cooler/Faster comparison with fastest/coolest/reference/recommended rows. | Pending |
| CAP-04 | CoolRoute hotspot result | Changed snapshot, traceable action or no-action, provenance, and safe event. | Pending |
| CAP-05 | Construction and About | Fixed schedule comparison, demo-only wording, architecture path, and no-database/session-local statement. | Pending |
| CAP-06 | Reset or fallback recovery | Reset/rerun controls or an approved fallback label with no raw error. | Pending |

Before approval, PM/BO/TL verify every capture uses the recorded revision and
data mode, follows [approved UI copy](approved-ui-copy.md), and contains no
sensitive material.
