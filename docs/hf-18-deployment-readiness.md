# HF-18 Deployment Readiness Record

**Status:** Ready for release-owner Space handoff  
**Revision under test:** 9343470 plus the uncommitted HF-18 packaging worktree changes  
**Target:** One Hugging Face Gradio Space, Python 3.12, Gradio 5.50.0  
**Scope:** Repository packaging and offline readiness only. No remote Space was
created, no production Secret was entered, and no live provider was invoked.

## Packaging checks

| Check | Expected result | Recorded result |
|---|---|---|
| README Space metadata | sdk: gradio; sdk_version: 5.50.0; python_version: 3.12; app_file: app.py | PASS — automated metadata check |
| Runtime manifest | requirements.txt contains only runtime packages; requirements-dev.txt adds test/lint tooling | PASS — fresh Python 3.12 virtual environment installed requirements.txt |
| Entry point | app.py exports demo; importing it builds the Gradio UI without calling launch() | PASS — fresh runtime import completed with no .env |
| Repository hygiene | .env, virtual environments, logs, and local build artifacts are ignored; no real key/prompt/payload is tracked | PASS — ignore rules verified; no .env is tracked |

## Reproducible clean-environment verification

Create a clean local environment with the documented Python version, then install
the appropriate manifest:

    python -m venv .venv
    source .venv/bin/activate
    pip install -r requirements-dev.txt
    python -m pytest -q tests/unit/test_hf18_deployment_readiness.py
    python -m pytest -q
    ruff check src tests app.py
    ruff format --check src tests app.py
    git diff --check

The HF-18 deployment-readiness test copies only runtime source, fixtures, and
the selected HF-17 offline journey test into a temporary directory. It runs
with a stripped environment containing no .env, provider credential, or
inherited configuration; it also blocks socket connections during Space import.
The probe must build all four tabs and run a complete deterministic workflow.

For a strict deployment install check, create a second clean environment and run:

    pip install -r requirements.txt
    python -c "import app; assert app.demo is not None"

Do not set THERMAL_DATA_MODE=live in the no-secret probe. Explicit live
FortyGuard mode intentionally fails validation unless its HTTPS endpoint,
approval flag, and Secret are all present. Missing optional credentials instead
select deterministic demo mode.

## Recorded results

| Command / check | Result |
|---|---|
| Fresh Python 3.12 virtual environment: pip install -r requirements.txt | PASS — pinned Space runtime installed successfully. |
| Fresh-runtime no-secret import: env -i ... python -c "import app; assert app.demo is not None" | PASS — no .env was present and the Gradio application built successfully. |
| python -m pytest -q tests/unit/test_hf18_deployment_readiness.py | PASS — 2 passed in 7.69s. The stripped runtime had no inherited configuration and blocked socket connections during import; it built all four tabs and ran the HF-17 deterministic primary journey. |
| python -m pytest -q --ignore=tests/unit/test_hf18_deployment_readiness.py | PASS — 268 passed in 15.59s. Combined with the dedicated HF-18 test: 270 passing tests. |
| ruff check src tests app.py | PASS |
| ruff format --check src tests app.py | PASS — 74 files already formatted. |
| git diff --check | PASS |

The standard suite emitted 24 existing Gradio deprecation warnings for tuple
row_count usage, deferred before Gradio 6. They contain no sensitive data and
do not affect this release's Gradio 5.50.0 runtime.

## Provider capability and fallback record

| Capability | Deployment status | Safe behaviour |
|---|---|---|
| Demo thermal/routing/decision | Ready | Repository fixtures; no credentials or network required. |
| FortyGuard thermal adapter | Wired, release-owner configured | HTTPS-only, bounded/retried; truthful cached/simulated fallback on failure. |
| External routing | Not operational | No approved transport is bundled; provider-unavailable category and demo route fallback. |
| Remote LLM/CrewAI | Not operational | No production producer is bundled; bounded deterministic policy fallback. |

HF-16 timeout, retry, concurrency guard, audit, and safe-error controls remain
required for every external boundary. Startup must not make an outbound request.
Displayed provenance must remain LIVE, CACHED, or SIMULATED as supplied by the
active/fallback provider; labels are never inferred from the presence of a
Secret.

## HF-17 release evidence

[HF-17 test report](hf-17-test-report.md) records the accepted offline suite,
completed browser checklist, QA recommendation **Release**, and TL readiness
**Approved**. This readiness task must not reopen an HF-17 P0 defect.

## Release-owner handoff checklist

- [ ] Create or select the Hugging Face Gradio Space and push this repository.
- [ ] Confirm the Space builder reads the README metadata and installs the
  runtime manifest.
- [ ] Leave all Secrets empty to verify the deterministic demo first.
- [ ] If and only if FortyGuard use is approved, add FORTYGUARD_API_KEY in
  Space Secrets and set the non-secret live flags/HTTPS endpoint outside the
  repository.
- [ ] Do not enable external routing or remote LLM configuration until their
  production adapters are approved, implemented, and separately verified.
- [ ] Verify Delivery or CoolRoute in the browser, source/freshness labels,
  reset/rerun, fallback rendering, and the modeled-exposure disclaimer.
- [ ] Record the deployed revision, Space URL/access setting, check result, and
  release owner sign-off in the release system without copying credentials or
  raw provider payloads.
