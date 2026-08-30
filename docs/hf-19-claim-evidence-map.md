# HF-19 Claim-to-Evidence Map

**Version:** 1.0  
**Status:** Prepared for rehearsal  
**Evidence baseline:** [HF-17 test report](hf-17-test-report.md) and
[HF-18 deployment readiness](hf-18-deployment-readiness.md).

| Evaluation claim | Demo step and visible UI fact | Supporting repository evidence | Forbidden overclaim |
|---|---|---|---|
| The app works offline with no credentials. | Opening provenance says simulated/cached; Delivery and CoolRoute run in no-secret mode. | HF-18 clean-environment probe; `tests/unit/test_hf18_deployment_readiness.py`. | That a live provider was required or used. |
| Thermal data affects operational choices. | Delivery material change and CoolRoute hotspot change show new snapshot/context and re-evaluation. | HF-17 primary journey; `delivery_thermal_changed` and `pedestrian_thermal_changed` acceptance assertions. | That the product predicts health outcomes. |
| Choices are metric and constraint driven. | Candidate rows show modeled exposure/time/trade-off, eligibility, selected action/option, and policy result. | HF-17 policy/optimizer coverage; `docs/mvp-contract.md`. | That an LLM invented a plan or measured exposure. |
| Agent use is bounded and truthful. | Safe event says fallback is active in the default build; About shows bounded agent seam. | HF-16 decision/fallback/audit coverage and approved UI copy. | That a remote CrewAI producer ran when `LLM_ENABLED=false`. |
| Fallback is reliable and visible. | Source/freshness and demo-routing/fallback labels remain displayed. | HF-17 failure-drill matrix; `docs/approved-ui-copy.md`. | That fallback output is live/current or hidden. |
| Construction demonstrates reuse, not a production integration. | Fixed original/alternative schedules and demo-only disclaimer. | HF-17 Construction acceptance; `data/construction_demo.json`. | That it connects to a construction-management system. |
| State changes only after authorization. | Selected action/option and safe lifecycle/policy evidence after a run or changed snapshot. | HF-16/HF-17 decision-executor and stale-decision coverage. | That a recommendation is applied before policy validation. |
| Reset isolates a new run. | Reset then rerun Delivery/CoolRoute/Construction without cross-tab leakage. | HF-17 manual checklist and UI acceptance tests. | That sessions persist across restart or users. |

## Evidence usage rules

- The presenter points to a current UI fact first, then names the supporting
  artifact only if asked.
- Captures must originate from the revision recorded in the rehearsal record.
- Evidence may contain safe IDs and status labels only; never include Secrets,
  provider payloads, prompts, raw exceptions, or private reasoning.
