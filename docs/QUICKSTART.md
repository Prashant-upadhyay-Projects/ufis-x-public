# UFIS-X v4: Quickstart

## 1. Install

```bash
# Clone or unpack the repo, then:
cd ufis_x
python -m venv .venv && source .venv/bin/activate    # optional
pip install -r requirements.txt
```

Optional NLP extras (FinBERT, sentence-transformers, ChromaDB):
```bash
pip install transformers sentence-transformers torch chromadb faiss-cpu langchain
```

## 2. Environment

```bash
cp .env.example .env
# Edit .env: add FRED_API_KEY (free) for real macro data.
# The key is auto-loaded from .env at startup (src/utils/config.py::_load_dotenv);
# everything else has a sensible default or fallback.
```

> After changing the FRED key, clear `data/raw/fred` and `data/raw/market`
> parquet caches, or stale synthetic series will be reused.

## 3. Run a pipeline

UFIS has **two** runnable pipelines.

**(a) Two-Brain + Tempo daily briefing, the live product surface:**
```bash
python -m src                 # LIVE by default: real FRED + yfinance + RSS
python -m src --mode snapshot # deterministic offline (fixed Aug-2024 episode)
```
UTF-8 console output and `.env` loading are automatic. Writes
`artifacts/ufis_run_<ts>/{briefing,tempo_plan,thesis_ab}.json`.

**(b) v4 "phases" platform, banking / IM / PE / IB:**
```bash
python -m src.main
```

Output: a JSON summary of macro state, ACL routing, and decisions for
every module. Persisted to `artifacts/platform_runs/`.

```bash
# Filter to a single mode:
python -m src.main --mode private_equity --skip-banking --skip-im --skip-ib
```

## 4. Run the dashboard

```bash
streamlit run src/dashboard/app.py
```

Opens at `http://localhost:8501`. Six institutional tabs:
1. Macro Pulse
2. Banking Risk
3. Portfolio Intelligence
4. Deal Intelligence
5. AI Intelligence Hub
6. Governance

## 5. Run the API

```bash
uvicorn src.api.main:app --reload --port 8000
```

Interactive docs at `http://localhost:8000/docs`.

Sample calls:
```bash
# Latest macro state
curl http://localhost:8000/api/macro

# Score a single customer
curl -X POST http://localhost:8000/api/banking/score \
     -H "Content-Type: application/json" \
     -d '{"customer_id": "C001", "pd_score": 0.42}'

# Stress test a PD across all regimes
curl "http://localhost:8000/api/banking/stress?pd_score=0.42"

# Investment banking transaction readiness
curl http://localhost:8000/api/investment_banking/readiness

# Query institutional memory
curl -X POST http://localhost:8000/api/rag/query \
     -H "Content-Type: application/json" \
     -d '{"query": "Lehman 2008 credit freeze", "top_k": 3}'
```

## 6. Run tests

```bash
pytest tests/ -v
```

All 48 tests should pass on a clean install.

## 7. Docker

```bash
# Build & run both API and dashboard:
docker compose -f docker/docker-compose.yml up --build
```

API at `:8000`, dashboard at `:8501`.

## 8. Train a fresh credit model

```bash
# From repo root
python -m src.banking.credit_model
# → Trains baseline + augmented variants of LR / XGBoost / LightGBM
# → Prints the comparison table (PR-AUC lift from macro features)
# → Persists to artifacts/models/
```

## Troubleshooting

**"FRED_API_KEY missing, using synthetic series for DGS10"**
→ The key in `.env` is auto-loaded; this warning means it is absent or empty.
   Add a free key (fredaccount.stlouisfed.org/apikeys) to `.env`, then clear
   `data/raw/fred` so the synthetic cache is not reused.

**"yfinance not installed, falling back to synthetic data"**
→ Either install yfinance or run with synthetic data (results stay coherent).

**"SHAP unavailable, using mock contributions"**
→ `pip install shap` to get real explanations.

**Dashboard says "No regime transitions in recent history"**
→ The synthetic data may not have varied enough. Run `python -m src.main`
once to populate the cache, then refresh the dashboard.
