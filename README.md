# HeatFlow AI

HeatFlow AI is an offline-safe Gradio MVP for comparing **modeled thermal exposure** across delivery and walking alternatives. It provides relative environmental comparisons, not medical advice or safety guarantees.

## Local run

Requires Python 3.11+.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python app.py
```

The default configuration starts with repository-backed simulated data and needs no API keys. For a Hugging Face Space, add any live provider keys only as Space Secrets; never commit `.env`.

## Quality commands

```bash
python -m pytest
ruff check src app.py tests/unit/test_config.py
ruff format --check src app.py tests/unit/test_config.py
```

Configuration defaults are versioned in `data/mvp_policy_config.json`. Environment overrides use uppercase field names; nested policy fields use `__`, for example `DELIVERY__MAX_DELIVERY_EXTRA_TRAVEL_MINUTES=12`.
