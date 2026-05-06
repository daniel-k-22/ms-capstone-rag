# Runbook — Conflict-Aware Self-Healing RAG for Supply Chain Decision Support

Follow these steps in order. Each step depends on the one before it.

---

## Prerequisites

- Python 3.9+ installed
- `Inventory_Dataset.xlsx` present in the project root (already there)
- Terminal open at the project root:

```
/Users/daniel22/Desktop/Desktop/Education/Walsh_DBA/DBA/Capstone/code
```

---

## Step 1 — Activate the Virtual Environment

```bash
cd /Users/daniel22/Desktop/Desktop/Education/Walsh_DBA/DBA/Capstone/code
source .venv/bin/activate
```

**Verify:** Your terminal prompt should show `(.venv)` at the start.

```bash
which python3
# Expected: .../code/.venv/bin/python3
```

---

## Step 2 — Install Dependencies

Only needed the first time, or after a `requirements.txt` change.

```bash
pip install -r requirements.txt
```

**Verify:**

```bash
python3 -c "import chromadb, sentence_transformers, streamlit; print('OK')"
# Expected: OK
```

---

## Step 3 — Configure the Environment File

Copy the example and edit it. The default settings run entirely free with no API keys.

```bash
cp .env.example .env
```

Open `.env` and confirm these values (defaults are fine for zero-cost mode):

```
LLM_PROVIDER=none
LLM_MODEL=llama3.1:8b
OLLAMA_BASE_URL=http://localhost:11434
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_API_KEY=
```

> If you want LLM explanations, set `LLM_PROVIDER=ollama` (requires Ollama running locally)
> or `LLM_PROVIDER=openai` and fill in `OPENAI_API_KEY`.
> For the base demo, leave `LLM_PROVIDER=none`.

---

## Step 4 — Prepare the Raw Data

Reads `Inventory_Dataset.xlsx`, cleans it, and writes two parquet files:
- `data/processed/transactions.parquet`
- `data/processed/product_daily.parquet`

```bash
python3 -m src.data.prepare --format parquet
```

**Expected output:**

```
Wrote 541,909 transactions and 18,536 daily product rows.
Transactions: data/processed/transactions.parquet
Product daily: data/processed/product_daily.parquet
```

---

## Step 5 — Generate Synthetic Supply Chain Scenarios

Samples 400 products from the daily data, assigns random inventory levels and supplier
statuses, and labels each with a conflict type and decision.  
Writes: `data/processed/scenarios.parquet`

```bash
python3 -m src.data.generate_scenarios --format parquet --sample-size 400
```

**Expected output:**

```
Wrote 400 scenarios to data/processed/scenarios.parquet.
```

---

## Step 6 — Build the ChromaDB RAG Index

Embeds all 400 scenarios into a local vector store (ChromaDB) at `data/rag/chroma/`.
This is what the decision engine retrieves from at query time.

```bash
python3 -m src.data.build_rag_index
```

**Expected output:**

```
Built ChromaDB RAG index with 400 scenario documents.
ChromaDB path: data/rag/chroma
```

---

## Step 7 — Run the Baseline Evaluation

Evaluates the decision engine on 100 scenarios and prints accuracy, retrieval hit rate,
feedback usage, latency, and estimated cost.

```bash
python3 -m src.evaluation --limit 100
```

**Expected output** (a summary table like):

```
       is_correct  retrieval_hit  feedback_used  latency_ms  cost_usd
mean     0.76          0.92           0.00         12.4       0.0
max      1.00          1.00           0.00        150.0       0.0
```

> To test with LLM explanations (Ollama must be running):
> ```bash
> python3 -m src.evaluation --limit 20 --use-llm --llm-provider ollama --llm-model llama3.1:8b
> ```

---

## Step 8 — Run the Self-Healing Evaluation

Demonstrates feedback-driven learning. Trains on 80 scenarios (records corrections into
SQLite), then tests on 120 scenarios. Prints before/after accuracy and improvement rate.

```bash
python3 -m src.self_healing_evaluation --train-size 80 --test-size 120
```

**Expected output** (a single summary row like):

```
 train_size  test_size  accuracy_before_feedback  accuracy_after_feedback  improvement_rate  learned_corrections
         80        120                    0.6583                   0.9083            0.3797                    3
```

---

## Step 9 — Launch the Streamlit UI

Starts the interactive browser dashboard for live decision queries.

```bash
python3 -m streamlit run app/streamlit_app.py --server.port 8501 --server.fileWatcherType poll
```

Then open in your browser:

```
http://localhost:8501
```

**How to use the UI:**
1. Enter a decision query — e.g., `Should I reorder WHITE HANGING HEART T-LIGHT HOLDER?`
2. Optionally enter a stock code — e.g., `85123A`
3. Toggle **Use RAG retrieval** and **Use feedback memory** on (default)
4. Leave **Use LLM explanation** off for zero-cost mode
5. Click **Generate recommendation**
6. The UI shows: decision label, confidence, latency, explanation, retrieved scenarios, and feedback context

Press `Ctrl+C` in the terminal to stop the server.

---

## Quick Reference — Full Pipeline (copy-paste)

```bash
cd /Users/daniel22/Desktop/Desktop/Education/Walsh_DBA/DBA/Capstone/code
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python3 -m src.data.prepare --format parquet
python3 -m src.data.generate_scenarios --format parquet --sample-size 400
python3 -m src.data.build_rag_index
python3 -m src.evaluation --limit 100
python3 -m src.self_healing_evaluation --train-size 80 --test-size 120
python3 -m streamlit run app/streamlit_app.py --server.port 8501 --server.fileWatcherType poll
```

---

## Data Flow Diagram

```
Inventory_Dataset.xlsx
        │
        ▼
[Step 4] src.data.prepare
        │
        ├── data/processed/transactions.parquet
        └── data/processed/product_daily.parquet
                        │
                        ▼
             [Step 5] src.data.generate_scenarios
                        │
                        └── data/processed/scenarios.parquet
                                        │
                                        ▼
                             [Step 6] src.data.build_rag_index
                                        │
                                        └── data/rag/chroma/  (vector store)
                                                    │
                              ┌─────────────────────┤
                              ▼                     ▼
                   [Step 7] evaluation    [Step 8] self_healing_evaluation
                   (accuracy metrics)    (before/after learning metrics)
                              │
                              ▼
                   [Step 9] streamlit UI
                   (live decision queries)
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError` | Run `source .venv/bin/activate` then `pip install -r requirements.txt` |
| `FileNotFoundError: scenarios` | Run Steps 4 and 5 before Steps 6–9 |
| `FileNotFoundError: chroma` | Run Step 6 before Steps 7–9 |
| Streamlit port in use | Change `--server.port 8501` to `--server.port 8502` |
| Ollama connection refused | Start Ollama with `ollama serve` in a separate terminal |
