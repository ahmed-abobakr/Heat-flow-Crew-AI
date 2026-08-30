---
title: HeatFlow AI
emoji: 🌡️
colorFrom: orange
colorTo: red
sdk: gradio
sdk_version: 5.50.0
python_version: 3.12
app_file: app.py
fullWidth: true
---

# HeatFlow AI

HeatFlow AI is an offline-safe Gradio MVP for comparing **modeled thermal exposure** across delivery and walking alternatives. It provides relative environmental comparisons, not medical advice or safety guarantees.

It is packaged as one Hugging Face Gradio Space: one Python process, repository-backed demo fixtures, and temporary in-memory/session state. There is no database, migration, background worker, queue, broker, or hosted model. Restarting the Space clears active session state.

## Run locally

Use Python 3.12. The production Space installs only `requirements.txt`; local verification also needs the developer manifest.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
python app.py
```

The default starts with repository-backed simulated data and needs no API keys or network access. `app.py` exposes the Gradio `demo` object for Spaces; `launch()` runs only when invoked as a local script.

## Quality commands

```bash
python -m pytest
ruff check src tests app.py
ruff format --check src tests app.py
git diff --check
```

## Configuration and Secrets

Configuration defaults are versioned in `data/mvp_policy_config.json`. Environment overrides use uppercase field names; nested policy fields use `__`, for example `DELIVERY__MAX_DELIVERY_EXTRA_TRAVEL_MINUTES=12`. In Hugging Face, add sensitive values through **Settings → Repository secrets** only. Never commit `.env`, copy a secret into this README, or put a provider response in the repository.

| Capability | Default and public configuration | Secret(s) | Current MVP behaviour |
|---|---|---|---|
| Deterministic demo | `DEMO_MODE=true`, `THERMAL_DATA_MODE=auto`, `ROUTING_PROVIDER=demo`, `LLM_ENABLED=false` | None | Required startup-safe path. Uses repository simulated/cached fixtures and deterministic policy selection. |
| FortyGuard thermal data | Set `DEMO_MODE=false`, `THERMAL_DATA_MODE=live`, `FORTYGUARD_INTEGRATION_ENABLED=true`, and an approved absolute HTTPS `FORTYGUARD_BASE_URL` | `FORTYGUARD_API_KEY` | Production HTTP adapter is wired. Invalid explicit live settings fail during startup without serializing secrets; request failures time out/retry and fall back truthfully to demo/cached data. |
| External routing | `ROUTING_PROVIDER=external` | `ROUTING_API_KEY` | **Configured but unavailable.** No approved vendor transport is bundled, so the app records the unavailable provider category and uses demo route geometry. Do not present this as a live integration. |
| Remote LLM/CrewAI | `LLM_ENABLED=true`, `LLM_MODEL`, `LLM_BASE_URL` | `LLM_API_KEY` | **Configured but unavailable.** No production remote producer is bundled. The bounded decision seam uses the deterministic, policy-validated fallback. |

Missing optional credentials preserve demo mode. Explicit live FortyGuard mode requires all listed values, an HTTPS endpoint, and approval flag; otherwise startup rejects the configuration with a safe actionable setting name. Provider keys are handled as redacted settings and must never appear in UI output, audit events, or logs.

## Deploy to Hugging Face Spaces

1. Create a Gradio Space and push this repository. The YAML metadata at the top of this README selects `app.py`, Python 3.12, and the tested Gradio version.
2. Leave Secrets unset for the reproducible demo. If a release owner has approved a live FortyGuard integration, add only `FORTYGUARD_API_KEY` as a Space Secret and set its non-secret flags/endpoint as documented above.
3. Do not enable external routing or the remote LLM until their production adapters have been implemented, approved, and exercised.
4. Open the Space and run a deterministic Delivery Fleet or CoolRoute demo. Results must show source/freshness labels (`SIMULATED`, `CACHED`, or `LIVE`) and the modeled-exposure disclaimer.
5. If a provider is unavailable, retain the labeled deterministic fallback. Use the per-tab Reset control before rerunning a demo; reset state is session-local.

Publishing a remote Space, entering production Secrets, and invoking live providers are release-owner actions, not automated repository steps. The reproducible deployment evidence and handoff checklist are in [docs/hf-18-deployment-readiness.md](docs/hf-18-deployment-readiness.md).

## Limitations and architecture

This MVP compares modeled environmental thermal exposure. It does not give medical advice, guarantee safety, or claim that simulated/cached observations are current. The decision flow is provider data → deterministic thermal/exposure calculation → bounded agent seam or deterministic fallback → policy validation → authorized in-memory state. External calls remain server-side, bounded, and failure-tolerant; UI activity shows safe operational events rather than provider payloads, prompts, stack traces, or hidden reasoning.
