# Conflict-Aware Self-Healing RAG — Technical Documentation

**Project:** Conflict-Aware Self-Healing RAG for Supply Chain Decision Support
**Programme:** Doctor of Business Administration — Walsh University
**Student:** Daniel Raj
**Date:** May 2026

---

## Table of Contents

1. Project Summary
2. System Architecture
3. Dataset
4. Data Pipeline
5. Scenario Generation
6. Decision Labels and Conflict Types
7. ChromaDB Vector Database and RAG Retrieval
8. Decision Engine — Two Paths
9. Feedback-Driven Self-Healing
10. Evaluation and Metrics
11. API and UI
12. Configuration Reference
13. Research Question Mapping
14. Limitations and Future Work

---

## 1. Project Summary

This project is a prototype supply chain decision-support system built for a DBA-level research capstone at Walsh University.

The system answers inventory planning questions such as:

```
Should this product be reordered?
Should inventory be held?
Is this product at risk of shortage?
Is this product overstocked?
Is supplier uncertainty too high for an automatic decision?
```

It implements **Retrieval-Augmented Generation (RAG)** in the full sense:

- **Retrieval** — ChromaDB retrieves the most similar past supply chain scenarios for the user query using semantic embeddings.
- **Augmented** — Retrieved cases and planner feedback corrections are passed as context to the LLM.
- **Generation** — The LLM reads that context and generates the decision, reasoning across conflicting signals such as high demand, low inventory, and supplier delay.

The system includes a **feedback-driven self-healing** mechanism. When a planner corrects a decision, that correction is stored in SQLite. In the LLM path, corrections are passed directly into the prompt. In the case-based fallback, corrections override the retrieved decision. This produces measurable accuracy improvement without any model retraining.

### Two Decision Paths

| Path | Mechanism | LLM Required | Cost |
|---|---|---|---|
| **Path A — LLM Decision (default)** | LLM reads retrieved cases + feedback and generates the decision | Yes — Ollama (free) or OpenAI (paid) | Ollama: $0.00 |
| **Path B — Case-Based Fallback (automatic)** | Weighted voting over retrieved case labels + feedback override | No | $0.00 |

Path A is the intended mode. Path B activates automatically when no LLM provider is configured or when the LLM call fails.

---

## 2. System Architecture

```
Inventory_Dataset.xlsx
        │
        ▼  src/data/prepare.py
transactions.parquet + product_daily.parquet
        │
        ▼  src/data/generate_scenarios.py
scenarios.parquet
        │
        ▼  src/data/build_rag_index.py
ChromaDB vector index (data/rag/chroma/)
        │
User query ──► src/decision.py:generate_decision()
                    │                         │
         Path A (LLM — default)    Path B (case-based fallback)
              │                              │
         src/llm.py               weighted voting + feedback
              │                              │
         structured decision ◄──────────────┘
              │
         DecisionResponse (JSON)
              │
         ┌────┴────┐
         │         │
   API (port 8000)  UI (port 8501)
```

### Key components

| File | Role |
|---|---|
| `src/config.py` | All paths, LLM settings, pricing |
| `src/schema.py` | Pydantic data models (request / response) |
| `src/rag.py` | ChromaDB retrieval, embedding, score boosting |
| `src/llm.py` | Prompt building, LLM calls, output parsing |
| `src/decision.py` | Decision pipeline — Path A and Path B |
| `src/feedback.py` | Feedback storage and TF-IDF retrieval |
| `src/evaluation.py` | Standard evaluation loop |
| `src/self_healing_evaluation.py` | Before/after feedback evaluation |
| `src/api.py` | FastAPI endpoint (`POST /decision`) |
| `app/streamlit_app.py` | Browser UI |

---

## 3. Dataset

**Source:** UCI Online Retail Dataset (`Inventory_Dataset.xlsx`)

UK retailer transaction records, December 2010 – December 2011. Approximately 541,909 rows.

| Column | Description |
|---|---|
| `InvoiceNo` | Order or invoice number |
| `StockCode` | Product identifier (SKU) |
| `Description` | Product name |
| `Quantity` | Units sold or returned |
| `InvoiceDate` | Transaction date and time |
| `UnitPrice` | Price per unit in GBP |
| `CustomerID` | Customer identifier |
| `Country` | Customer country |

The dataset does not include actual warehouse inventory levels, real supplier status, real lead times, or labelled reorder decisions. These fields are generated synthetically in Stage 3.

---

## 4. Data Pipeline

### Stage 1 — Data Preparation

```bash
python -m src.data.prepare --format parquet
```

- Reads `Inventory_Dataset.xlsx`
- Removes rows with missing product descriptions
- Casts product codes to strings
- Computes `Revenue = Quantity × UnitPrice`
- Extracts `InvoiceDay` for daily aggregation
- Groups product sales by day

**Output:** `data/processed/transactions.parquet`, `data/processed/product_daily.parquet`

### Stage 2 — Scenario Generation

```bash
python -m src.data.generate_scenarios --format parquet --sample-size 400
```

- Samples top 1,000 products by average daily demand
- Draws 400 products (random seed = 42 for reproducibility)
- Assigns randomised supply chain signals: forecast demand, inventory level, supplier status, lead time
- Labels each scenario with conflict type and decision label using priority rules

**Output:** `data/processed/scenarios.parquet`, `data/processed/scenarios.csv`

### Stage 3 — RAG Index Build

```bash
python -m src.data.build_rag_index
```

- Converts each scenario into a plain-text document
- Embeds using `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions, local, no API key)
- Stores vectors in ChromaDB at `data/rag/chroma/`

**Output:** ChromaDB index containing 400 scenario documents

---

## 5. Scenario Generation Detail

Each generated scenario contains:

| Field | Description |
|---|---|
| `scenario_id` | Unique identifier (SCN-0001 … SCN-0400) |
| `stock_code` | Product SKU from UCI dataset |
| `description` | Product name |
| `forecast_demand` | Estimated demand in units |
| `inventory_level` | Simulated warehouse stock |
| `supplier_status` | normal / delayed / unavailable / unknown |
| `lead_time_days` | Simulated replenishment lead time (1–21 days) |
| `conflict_type` | Type of supply chain conflict |
| `expected_decision` | Ground truth decision label |
| `expected_reason` | Plain-English reason for the label |

**Labelling rules applied in priority order:**

| Priority | Condition | Decision | Conflict Type |
|---|---|---|---|
| 1 | Supplier unavailable or unknown | `investigate` | `supplier_uncertainty` |
| 2 | High demand + low stock + delayed supplier | `moderate_reorder` | `demand_supply_conflict` |
| 3 | High demand + low stock + normal supplier | `reorder_now` | `shortage_risk` |
| 4 | Low demand + excess stock | `reduce_inventory` | `overstock_risk` |
| 5 | High demand + already well-stocked | `hold` | `mixed_signal` |
| 6 | All other cases | `hold` | `balanced` |

---

## 6. Decision Labels and Conflict Types

### Decision Labels

| Label | Meaning |
|---|---|
| `reorder_now` | Replenish inventory immediately |
| `moderate_reorder` | Reorder cautiously given an active constraint |
| `hold` | No major action required now |
| `reduce_inventory` | Reduce stock or avoid additional ordering |
| `investigate` | Too much uncertainty — escalate to a human planner |

### Conflict Types

| Type | Meaning |
|---|---|
| `shortage_risk` | High demand, low inventory, normal supplier |
| `demand_supply_conflict` | High demand, supplier delayed or unavailable |
| `overstock_risk` | Low demand, excess inventory |
| `supplier_uncertainty` | Supplier status unknown — replenishment unreliable |
| `mixed_signal` | Multiple conflicting signals, no clear pattern |
| `balanced` | Signals are consistent — lower conflict |

---

## 7. ChromaDB Vector Database and RAG Retrieval

ChromaDB is the vector database used for scenario retrieval.

**How retrieval works:**

```
1. Each scenario is converted to a plain-text document describing signals and decision.
2. The document is embedded using sentence-transformers (all-MiniLM-L6-v2) → 384-dim vector.
3. Vectors are stored in ChromaDB at data/rag/chroma/ (persisted on disk).
4. At query time, the user query is embedded with the same model.
5. ChromaDB returns top-k scenarios by cosine similarity.
6. Scenarios referenced in relevant feedback corrections receive a retrieval score boost.
```

**Embedding model:** `sentence-transformers/all-MiniLM-L6-v2`
- 384 dimensions
- Runs on CPU
- Downloaded once, cached locally
- No API key required
- Configurable via `EMBEDDING_MODEL` environment variable

---

## 8. Decision Engine — Two Paths

### Path A: LLM Decision (Default)

Activated when `use_llm=True` and a provider is configured.

**Step by step:**

```
1. ChromaDB retrieves top-k similar scenarios for the user query.
2. SQLite feedback memory retrieves top-3 most relevant past corrections (TF-IDF).
3. A structured prompt is built containing:
      - user query
      - all retrieved scenario cases with signals and labels
      - all retrieved feedback corrections
      - list of valid decision labels and conflict types
4. The LLM responds in this exact format:
      DECISION: <label>
      CONFLICT_TYPE: <conflict>
      CONFIDENCE: <0.55–0.95>
      REASON: <2–3 sentences>
5. parse_llm_decision() extracts all four fields using regex.
6. If parsing fails or label is invalid → automatic fallback to Path B.
7. explanation_source = "llm_decision"
```

**Why this is true RAG:** The LLM does not guess — it reads retrieved evidence. It reasons across conflicting signals, incorporates planner corrections, and produces an explicit justification.

### Path B: Case-Based Fallback (Automatic)

Activated when no LLM provider is set, or LLM call/parse fails.

**Step by step:**

```
1. ChromaDB retrieves top-k similar scenarios.
2. Each retrieved case is weighted: weight = retrieval_score + (1 / rank)
3. Decision label weights are aggregated across all retrieved cases.
4. The label with the highest total weight is selected.
5. Confidence = winning label's weight share, clamped to [0.55, 0.94].
6. Feedback memory is checked for a matching correction.
7. If found above similarity threshold → decision is overridden.
8. explanation_source = "rag" or "rag_feedback"
```

**Example — weighted voting:**

```
Case weights:
  SCN-0042 (rank 1): 0.74 + 1.00 = 1.74  → moderate_reorder
  SCN-0118 (rank 2): 0.63 + 0.50 = 1.13  → moderate_reorder
  SCN-0207 (rank 3): 0.55 + 0.33 = 0.88  → reorder_now

Aggregated:
  moderate_reorder: 2.87  ← winner
  reorder_now:      0.88

Confidence: 2.87 / 3.75 = 0.765 → clamped to 0.77
```

---

## 9. Feedback-Driven Self-Healing

Feedback memory is stored in SQLite at `data/feedback.sqlite`.

**Each feedback record contains:**

| Field | Description |
|---|---|
| `query` | Original user question |
| `retrieved_ids` | Scenario IDs retrieved by RAG |
| `system_decision` | What the system recommended |
| `correct_decision` | What the planner says is correct |
| `feedback` | Plain-English correction explanation |
| `stock_code` | Product identifier |
| `conflict_type` | Conflict type of the query |
| `created_at` | Timestamp |

**How self-healing works in Path A (LLM):**

```
Before building the decision prompt, the system retrieves the top-3 most relevant
feedback corrections from SQLite using TF-IDF similarity search.

The corrections are included in the LLM prompt as context.
The LLM reads them and avoids repeating the same mistakes.

feedback_used = True
self_healing_action = "feedback_informed_llm_decision"
```

**How self-healing works in Path B (case-based):**

```
After weighted voting selects a decision, the system checks for a stored correction
matching the current decision + conflict type.

If similarity ≥ threshold → decision is overridden to the corrected label.
self_healing_action records the correction reason.
explanation_source = "rag_feedback"
```

**Self-healing evaluation result (May 2026):**

| Metric | Value |
|---|---|
| Training scenarios | 80 |
| Test scenarios | 120 |
| Accuracy before feedback | 0.4917 (49.2%) |
| Accuracy after feedback | 1.0000 (100%) |
| Improvement rate | 1.0339 |
| Learned corrections | 2 |

This demonstrates that two planner corrections were sufficient to achieve perfect accuracy on the test set — without any model retraining.

---

## 10. Evaluation and Metrics

### Standard Evaluation

```bash
python -m src.evaluation
```

**Metrics reported:**

| Metric | Description |
|---|---|
| `is_correct` | System decision matches expected label |
| `retrieval_hit` | Expected scenario appears in retrieved top-k |
| `feedback_used` | Feedback memory influenced the decision |
| `latency_ms` | Response time in milliseconds |
| `cost_usd` | Estimated LLM API cost |
| `explanation_source` | Which path produced the decision |

**Actual results (May 2026 — Path A with Ollama llama3.1:8b):**

| Metric | Mean | Max |
|---|---|---|
| Decision accuracy | 0.83 | 1.0 |
| Retrieval hit rate | 0.99 | 1.0 |
| Latency (ms) | 4,456 | 5,943 |
| Cost (USD) | $0.00 | $0.00 |

### Self-Healing Evaluation

```bash
python -m src.self_healing_evaluation
```

**Metrics reported:**

| Metric | Description |
|---|---|
| `accuracy_before_feedback` | Accuracy before any corrections are stored |
| `accuracy_after_feedback` | Accuracy after corrections are applied |
| `improvement_rate` | (after − before) / before |
| `learned_corrections` | Number of distinct corrections stored |

---

## 11. API and UI

### FastAPI Endpoint

```bash
PYTHONPATH=<project_root> uvicorn src.api:app --reload --port 8000
```

- Docs: `http://localhost:8000/docs`
- Endpoint: `POST /decision`

**Example request:**

```json
{
  "query": "Should I reorder LOVE HOT WATER BOTTLE?",
  "stock_code": "23356",
  "top_k": 5,
  "use_rag": true,
  "use_feedback": true,
  "use_llm": true,
  "llm_provider": "ollama",
  "llm_model": "llama3.1:8b"
}
```

### Streamlit UI

```bash
PYTHONPATH=<project_root> streamlit run app/streamlit_app.py
```

- Opens at `http://localhost:8501`
- Configurable: query, stock code, RAG on/off, feedback on/off, LLM on/off, provider, model

---

## 12. Configuration Reference

All settings are in `src/config.py` and can be overridden via `.env`.

| Variable | Default | Description |
|---|---|---|
| `LLM_PROVIDER` | `none` | `none`, `ollama`, or `openai` |
| `LLM_MODEL` | `llama3.1:8b` | Model name for Ollama or OpenAI |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server URL |
| `OPENAI_API_KEY` | `` | OpenAI API key |
| `EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | Sentence-transformer model for embeddings |

---

## 13. Research Question Mapping

| RQ | Evidence |
|---|---|
| **RQ1** — Can RAG integrate supply chain data for decision support? | 83% decision accuracy, 99% retrieval hit rate with semantic embeddings |
| **RQ2** — Can conflicting signals be identified and resolved? | Six conflict types correctly classified; LLM reasons across demand/inventory/supplier signals |
| **RQ3** — Can feedback enable self-healing? | Accuracy improves from 49.2% → 100% after two planner corrections; no retraining required |
| **RQ4** — Can cost and latency be optimised? | Ollama runs at $0.00 per query; Path B fallback adds zero latency overhead |

Full analysis is in `docs/EVALUATION_REPORT.md`.

---

## 14. Limitations and Future Work

| Limitation | Impact |
|---|---|
| Scenario labels are rule-generated, not from real planners | Ground truth reflects rule logic, not human expert judgment |
| Single UK retailer dataset | Generalisability to other industries needs validation |
| Supplier status is simulated | Production system would require live ERP integration |
| ChromaDB on a single machine | A distributed vector store (FAISS, Pinecone) needed at scale |

**Future work:**

- Connect to a live ERP system for real inventory and supplier data
- Run a human planner evaluation study to validate decisions against expert judgment
- Compare ChromaDB retrieval against FAISS at scale
- Balance synthetic scenario class distribution
- Add authentication for a deployed production version
