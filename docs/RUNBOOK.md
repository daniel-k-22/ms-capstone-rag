# Runbook — Conflict-Aware Self-Healing RAG for Supply Chain Decision Support

**Project:** Conflict-Aware Self-Healing RAG for Supply Chain Decision Support
**Programme:** Doctor of Business Administration — Walsh University
**Student:** Daniel Raj
**Date:** May 2026

Follow these steps in order. Each step depends on the one before it.

---

## Prerequisites

Before starting, confirm the following are in place:

| Requirement | Check |
|---|---|
| Python 3.9+ installed | `python3 --version` |
| `Inventory_Dataset.xlsx` in project root | `ls Inventory_Dataset.xlsx` |
| Ollama installed | `ollama --version` |
| `llama3.1:8b` model pulled | `ollama list` |
| Ollama server running | `ollama serve` (separate terminal) |
| `.venv` exists | `ls .venv` |

**Project root:**
```
/Users/daniel22/Desktop/Desktop/Education/Walsh_DBA/DBA/Capstone/code
```

---

## Installing Ollama (first time only)

```bash
brew install ollama
```

Pull the model (downloads ~4.7 GB):

```bash
ollama pull llama3.1:8b
```

Start the Ollama server in a dedicated terminal and leave it running:

```bash
ollama serve
```

Verify it is up:

```bash
curl http://localhost:11434
# Expected: Ollama is running
```

---

## Step 1 — Activate the Virtual Environment

```bash
cd /Users/daniel22/Desktop/Desktop/Education/Walsh_DBA/DBA/Capstone/code
source .venv/bin/activate
```

Your terminal prompt should show `(.venv)` at the start.

If the `.venv` does not exist yet:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## Step 2 — Configure the Environment File

```bash
cp .env.example .env
```

Open `.env` and set these values for Ollama mode:

```
LLM_PROVIDER=ollama
LLM_MODEL=llama3.1:8b
OLLAMA_BASE_URL=http://localhost:11434
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_API_KEY=
```

> For zero-cost mode without LLM: set `LLM_PROVIDER=none`

---

## Step 3 — Prepare the Raw Data

Reads `Inventory_Dataset.xlsx`, cleans it, and writes processed files.

```bash
python -m src.data.prepare --format parquet
```

**Expected output:**

```
Wrote transactions and daily product rows.
Transactions: data/processed/transactions.parquet
Product daily: data/processed/product_daily.parquet
```

---

## Step 4 — Generate Synthetic Scenarios

Samples 400 products, assigns inventory/supplier signals, and labels each scenario.

```bash
python -m src.data.generate_scenarios --format parquet --sample-size 400
```

**Expected output:**

```
Wrote 400 scenarios to data/processed/scenarios.parquet.
```

---

## Step 5 — Build the ChromaDB RAG Index

Embeds all 400 scenarios into the local ChromaDB vector store.

First run downloads the embedding model (`all-MiniLM-L6-v2`, ~90 MB) and caches it locally.

```bash
python -m src.data.build_rag_index
```

**Expected output:**

```
Built ChromaDB RAG index with 400 scenario documents.
ChromaDB path: data/rag/chroma
```

**Verify the index was created:**

```bash
ls data/rag/chroma/
# Should show chroma directory with files inside
```

---

## Step 6 — Run the Standard Evaluation

Evaluates the decision engine on all 400 scenarios with the Ollama LLM.

```bash
python -m src.evaluation
```

This calls the local LLM for each scenario — allow 10–20 minutes on a laptop.

**Expected output (actual May 2026 results):**

```
       is_correct  retrieval_hit  feedback_used  latency_ms  cost_usd
mean         0.83           0.99            0.0    4456.50       0.0
max          True           True          False    5943.29       0.0
```

> For a quick test without LLM (zero cost, instant):
> ```bash
> python -m src.evaluation --limit 100 --no-llm
> ```

---

## Step 7 — Run the Self-Healing Evaluation

Demonstrates feedback-driven learning — accuracy before and after planner corrections.

```bash
python -m src.self_healing_evaluation
```

**Expected output (actual May 2026 results):**

```
 train_size  test_size  accuracy_before_feedback  accuracy_after_feedback  improvement_rate  learned_corrections
         80        120                    0.4917                      1.0            1.0339                    2
```

---

## Step 8 — Launch the API Server

Start the FastAPI backend. Keep this running in its own terminal.

```bash
PYTHONPATH=/Users/daniel22/Desktop/Desktop/Education/Walsh_DBA/DBA/Capstone/code \
  .venv/bin/uvicorn src.api:app --reload --port 8000
```

Open interactive API docs in browser:

```
http://localhost:8000/docs
```

**Example request body for `POST /decision`:**

```json
{
  "query": "Should I reorder LOVE HOT WATER BOTTLE? Demand is high and supplier is delayed.",
  "stock_code": "23356",
  "top_k": 5,
  "use_rag": true,
  "use_feedback": true,
  "use_llm": false,
  "llm_provider": "none",
  "llm_model": ""
}
```

> Set `use_llm: false` for instant response. Set `use_llm: true` with `llm_provider: "ollama"` for LLM-powered reasoning (~5–10 seconds per query).

---

## Step 9 — Launch the Streamlit UI

```bash
PYTHONPATH=/Users/daniel22/Desktop/Desktop/Education/Walsh_DBA/DBA/Capstone/code \
  streamlit run app/streamlit_app.py
```

Open in browser:

```
http://localhost:8501
```

**How to use:**
1. Enter a decision query in plain English
2. Optionally enter a stock code (e.g., `23356`)
3. Toggle RAG retrieval and feedback memory on (default)
4. For LLM mode: toggle **Use LLM explanation**, set provider to `ollama`, model to `llama3.1:8b`
5. Click **Generate recommendation**

---

## Full Pipeline — Quick Reference

```bash
# Terminal 1 — Ollama server (leave running)
ollama serve

# Terminal 2 — project commands
cd /Users/daniel22/Desktop/Desktop/Education/Walsh_DBA/DBA/Capstone/code
source .venv/bin/activate

cp .env.example .env                                      # then set LLM_PROVIDER=ollama

python -m src.data.prepare --format parquet
python -m src.data.generate_scenarios --format parquet --sample-size 400
python -m src.data.build_rag_index
python -m src.evaluation
python -m src.self_healing_evaluation

PYTHONPATH=$(pwd) uvicorn src.api:app --reload --port 8000   # API
PYTHONPATH=$(pwd) streamlit run app/streamlit_app.py          # UI
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError: No module named 'src'` | Prefix command with `PYTHONPATH=$(pwd)` |
| `ModuleNotFoundError` for any package | Run `source .venv/bin/activate` then `pip install -r requirements.txt` |
| `FileNotFoundError: scenarios` | Run Steps 3 and 4 first |
| `FileNotFoundError: chroma` | Run Step 5 first |
| Ollama connection refused | Start `ollama serve` in a separate terminal |
| Laptop freezing during evaluation | Use `--no-llm` flag, or pull `llama3.2:1b` for a lighter model |
| Streamlit port in use | Add `--server.port 8502` to the command |
| ChromaDB index empty | Re-run Step 5: `python -m src.data.build_rag_index` |

---

## Utility Commands

**Add a manual planner correction:**

```bash
python -m src.data.add_feedback \
  --query "Should I reorder WALL ART BIG LOVE?" \
  --retrieved-ids SCN-0003 \
  --system-decision reorder_now \
  --correct-decision moderate_reorder \
  --feedback "Supplier delay makes aggressive reordering risky." \
  --stock-code 23531 \
  --conflict-type demand_supply_conflict
```

**Inspect scenarios file:**

```bash
python -m src.data.view_parquet scenarios.parquet --rows 10
```

**Convert between Parquet and CSV:**

```bash
python -m src.data.convert_format --format csv
python -m src.data.convert_format --format parquet
```
