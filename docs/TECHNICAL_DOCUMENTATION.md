# Conflict-Aware Self-Healing RAG for Supply Chain Decision Support

Technical documentation for the Masters-phase prototype.

---

## Table of Contents

1. Project Summary
2. Business Problem
3. Key Terms
4. What the System Does
5. What the System Does Not Do
6. System Architecture
7. Decision Pipeline — Two Paths Explained
8. Folder and File Structure
9. File-by-File Explanation
10. Dataset Explanation
11. Data Preparation
12. Scenario Generation
13. Decision Labels and Conflict Types
14. ChromaDB Vector Database and RAG Retrieval
15. LLM-Based Decision Making (True RAG)
16. Case-Based Fallback Decision (No LLM)
17. Feedback-Driven Self-Healing
18. Evaluation and Metrics
19. Required Software and Hardware
20. Setup Instructions
21. Run the Complete Pipeline
22. Run the Streamlit UI
23. Run the API
24. Data Format Commands
25. Feedback Commands
26. LLM Commands
27. Cost Explanation
28. Research Question Mapping
29. Troubleshooting
30. Future Work

---

## 1. Project Summary

This project is a prototype supply chain decision-support system built for a Masters-level research capstone.

It answers inventory planning questions such as:

```
Should this product be reordered?
Should inventory be held?
Is this product at risk of shortage?
Is this product overstocked?
Is supplier uncertainty too high for an automatic decision?
```

The system implements **Retrieval-Augmented Generation (RAG)** in the full sense of the term:

- **Retrieval**: ChromaDB retrieves the most similar past supply chain scenarios for the user query.
- **Augmented**: The retrieved cases and planner feedback corrections are passed as context.
- **Generation**: A Large Language Model (LLM) reads that context and **generates the decision**, reasoning across conflicting signals such as high demand, low inventory, and supplier delay.

The system also includes a **feedback-driven self-healing** mechanism. When a planner corrects a decision, that correction is stored as feedback memory. In the LLM decision path, feedback is passed directly into the LLM prompt so the LLM can avoid repeating the same mistake. In the case-based fallback path, feedback memory can override the retrieved decision.

The system implements two paths:

| Path | Role | LLM involvement | Cost |
|---|---|---|---|
| **Path A — true RAG (default)** | LLM reads retrieved cases + feedback and generates the decision | Required — Ollama (free) or OpenAI (paid) | Ollama: free. OpenAI: paid per token. |
| **Path B — case-based fallback (automatic)** | Weighted voting over retrieved case labels + feedback override when no LLM is configured or LLM call fails | None | Free |

Path A is the default and intended mode. Path B activates automatically as a fallback when no LLM provider is configured or when the LLM call fails.

---

## 2. Business Problem

Supply chain planners make decisions using multiple signals that can conflict with each other:

```
demand
inventory level
supplier availability
supplier delay
lead time
past decisions and corrections
business judgment
```

Example of a conflict:

```
Demand is high.
Inventory is low.
Supplier is delayed.
```

A simple system might respond:

```
reorder_now
```

But a better decision-support system should reason about the supplier delay and recommend:

```
moderate_reorder
```

Another example:

```
Demand is high.
Inventory is also high.
```

The system should not automatically reorder just because demand is high. It should recognize that existing stock is sufficient and recommend:

```
hold
```

This project addresses the conflict problem by retrieving similar historical scenarios, passing them to an LLM with feedback context, and letting the LLM reason to an appropriate decision.

---

## 3. Key Terms

### Supply Chain

The network of activities involved in moving products from suppliers to customers, including purchasing, inventory management, warehousing, transportation, demand planning, supplier coordination, and customer fulfilment.

### Inventory

The products or materials available for sale or use. In this project, inventory levels are simulated because the original dataset contains sales transactions but not actual warehouse stock.

### Demand

How much customers want or buy a product. In this project, demand is estimated from historical product sales.

### Supplier Status

Whether a supplier can provide more stock. Statuses used: `normal`, `delayed`, `unavailable`, `unknown`.

### Lead Time

The number of days required to receive stock after placing an order. Longer lead time increases replenishment risk.

### Conflict

A situation where different supply chain signals suggest different actions. Example: high demand suggests reorder, but supplier delay suggests caution.

### Decision Support System

A system that helps a human make better decisions. It does not replace the human — it provides evidence-based recommendations.

### RAG (Retrieval-Augmented Generation)

A technique where a system first retrieves relevant information, then uses a generative model (LLM) to produce an answer grounded in that retrieved information.

In this project:

```
Retrieval  →  ChromaDB returns similar supply chain scenarios
Augmented  →  Retrieved cases + planner feedback corrections are added as context
Generation →  LLM reads the context and generates the decision and reasoning
```

### Vector Database

A database that stores documents as numerical vectors so that similarity search can find the closest matching documents for any query. This project uses ChromaDB.

### Embedding

A numerical vector representation of text. Example:

```
"high demand and supplier delay" → [0.12, -0.04, 0.31, ...]
```

This project uses `sentence-transformers/all-MiniLM-L6-v2` to produce semantically meaningful 384-dimension vectors. The model is downloaded once and cached locally — no API key required.

### LLM (Large Language Model)

A language model capable of reading context and generating natural language output. Examples: OpenAI GPT models, Claude, Llama, Mistral. In this project, the LLM reads retrieved supply chain cases and feedback, then reasons to produce a structured decision.

### Self-Healing

The system's ability to improve from planner feedback. Corrections are stored and used in future similar queries — either as context passed to the LLM, or as overrides in the case-based fallback.

---

## 4. What the System Does

```
Loads the Excel dataset
Cleans transaction data
Creates daily product demand summaries
Generates synthetic supply chain conflict scenarios
Converts scenarios into text documents
Builds a ChromaDB RAG index
Retrieves similar scenario cases for a query
Retrieves relevant planner feedback corrections
Passes retrieved cases and feedback to an LLM
LLM reasons across the signals and generates a structured decision (label, conflict type, confidence, reason)
Falls back to weighted case voting + feedback override when no LLM is configured
Evaluates accuracy, retrieval hit rate, latency, cost, and self-healing improvement rate
Provides a Streamlit browser interface
Provides a FastAPI endpoint
```

---

## 5. What the System Does Not Do

```
Connect to a live ERP system
Connect to a real supplier database
Use real warehouse stock levels
Authenticate users
Deploy to cloud production
Fine-tune an LLM on supply chain data
Replace human planners
```

These are future enhancements beyond the Masters prototype scope.

---

## 6. System Architecture

```
Inventory_Dataset.xlsx
        |
        v
Data preparation
        |
        v
transactions.parquet
product_daily.parquet
        |
        v
Synthetic scenario generation
        |
        v
scenarios.parquet
        |
        v
Scenario text documents
        |
        v
ChromaDB vector database  ←─────────────────────┐
        |                                         |
        v                                         |
User query                                        |
        |                                         |
        v                                         |
Retrieve top-k similar scenarios (ChromaDB)       |
        |                                         |
        v                                         |
Retrieve relevant feedback corrections (SQLite)   |
        |                                         |
        v                                         |
┌─────────────────────────────────┐               |
│   PATH A: LLM Decision          │               |
│   (use_llm=True, provider set)  │               |
│                                 │               |
│   LLM receives:                 │               |
│   - User query                  │               |
│   - Retrieved scenario cases    │               |
│   - Feedback corrections        │               |
│                                 │               |
│   LLM outputs:                  │               |
│   - DECISION label              │               |
│   - CONFLICT_TYPE               │               |
│   - CONFIDENCE score            │               |
│   - REASON                      │               |
│                                 │               |
│   explanation_source:           │               |
│   "llm_decision"                │               |
└─────────────────────────────────┘               |
        |                                         |
        | (if LLM unavailable or parse fails)     |
        v                                         |
┌─────────────────────────────────┐               |
│   PATH B: Case-Based Fallback   │               |
│   (automatic — no provider set) │               |
│                                 │               |
│   Weighted voting over          │               |
│   retrieved case labels         │               |
│        +                        │               |
│   Feedback override if          │               |
│   similar correction exists     │               |
│                                 │               |
│   explanation_source:           │               |
│   "rag" or "rag_feedback"       │               |
└─────────────────────────────────┘               |
        |                                         |
        v                                         |
Final structured DecisionResponse ────────────────┘
```

---

## 7. Decision Pipeline — Two Paths Explained

### Scenario Used in the Examples Below

To make both paths concrete, all examples in this section use the same query:

```
Query:   "Should I reorder CREAM CUPID HEARTS COAT HANGER?"
SKU:     23166
Signals: Forecast demand = 38 units | Inventory = 40 units |
         Supplier = DELAYED | Lead time = 8 days
Expected decision: moderate_reorder  (demand_supply_conflict)
```

ChromaDB retrieves the top-3 most similar historical scenarios:

```
Rank 1 — SCN-0042 | SKU: 23166 | CERAMIC STORAGE JAR
         demand=35, inventory=38, supplier=delayed → moderate_reorder
         Retrieval score: 0.74

Rank 2 — SCN-0118 | SKU: 85099B | JUMBO BAG RED RETROSPOT
         demand=50, inventory=45, supplier=delayed → moderate_reorder
         Retrieval score: 0.63

Rank 3 — SCN-0207 | SKU: 22086 | JUMBO SHOPPER BAG
         demand=42, inventory=35, supplier=normal → reorder_now
         Retrieval score: 0.55
```

---

### Path A: LLM Decision (True RAG)

This is the primary path and the academically correct implementation of RAG.

Step by step:

```
1. ChromaDB retrieves the top-k most similar scenario cases for the user query.
2. SQLite feedback memory retrieves the top-3 most relevant past planner corrections.
3. The system builds a structured prompt containing:
      - the user query
      - all retrieved scenario cases with their signals and decision labels
      - all retrieved feedback corrections
      - the list of valid decision labels and conflict types
4. The LLM reads the prompt and generates a structured response in this exact format:
      DECISION: <label>
      CONFLICT_TYPE: <conflict>
      CONFIDENCE: <score>
      REASON: <2-3 sentences>
5. The system parses the LLM output into a structured DecisionResponse.
6. explanation_source is set to "llm_decision".
7. feedback_used is True if feedback corrections were available and passed to the LLM.
```

**Example — LLM prompt (abridged):**

```
You are a supply chain decision-support system.

User query:
Should I reorder CREAM CUPID HEARTS COAT HANGER?

Retrieved similar supply chain cases:
Case 1: SCN-0042 | SKU 23166 | CERAMIC STORAGE JAR
  Forecast demand: 35 units | Inventory: 38 units
  Supplier status: delayed | Lead time: 7 days
  Conflict type: demand_supply_conflict | Decision label: moderate_reorder
  Retrieval score: 0.74

Case 2: SCN-0118 | SKU 85099B | JUMBO BAG RED RETROSPOT
  Forecast demand: 50 units | Inventory: 45 units
  Supplier status: delayed | Lead time: 9 days
  Conflict type: demand_supply_conflict | Decision label: moderate_reorder
  Retrieval score: 0.63

Case 3: SCN-0207 | SKU 22086 | JUMBO SHOPPER BAG
  Forecast demand: 42 units | Inventory: 35 units
  Supplier status: normal | Lead time: 5 days
  Conflict type: shortage_risk | Decision label: reorder_now
  Retrieval score: 0.55

Past planner feedback corrections:
- Feedback: system said reorder_now for a delayed-supplier scenario,
  planner corrected to moderate_reorder because aggressive ordering
  was risky with an 8-day lead time delay.

Valid decision labels: reorder_now, moderate_reorder, hold, reduce_inventory, investigate
Valid conflict types: shortage_risk, demand_supply_conflict, overstock_risk,
                     supplier_uncertainty, mixed_signal, balanced

Respond in EXACTLY this format:
DECISION: <label>
CONFLICT_TYPE: <conflict>
CONFIDENCE: <number between 0.55 and 0.95>
REASON: <2-3 sentences>
```

**Example — LLM output:**

```
DECISION: moderate_reorder
CONFLICT_TYPE: demand_supply_conflict
CONFIDENCE: 0.81
REASON: Cases SCN-0042 and SCN-0118 show that delayed-supplier scenarios with
inventory near the demand threshold should use moderate reorder rather than
aggressive replenishment. Past feedback confirms that reorder_now was corrected
to moderate_reorder in a similar situation with supplier delay.
```

This is true RAG because:

```
The LLM does not guess — it reads the retrieved evidence.
The LLM reasons across conflicting signals rather than voting mechanically.
The LLM incorporates past planner corrections directly into its reasoning.
The decision is generated with explicit justification, not hard-coded or voted.
```

---

### Path B: Case-Based Fallback (Automatic Fallback Only)

This path runs automatically when no LLM provider is configured, or when the LLM call fails or the output cannot be parsed. It is not the default — Path A is. Path B ensures the system always returns a decision even without an LLM.

Step by step:

```
1. ChromaDB retrieves the top-k most similar scenario cases.
2. Each retrieved case is assigned a weight:
      weight = retrieval_score + (1 / rank)
3. Decision label weights are aggregated across all retrieved cases.
4. The label with the highest total weight is selected.
5. Confidence = winning label's weight share, clamped to [0.55, 0.94].
6. Feedback memory is checked for a correction matching the current decision + conflict type.
7. If a correction exists above the similarity threshold, the decision is overridden.
8. explanation_source is set to "rag" or "rag_feedback".
```

**Example — weighted voting calculation (same query as above):**

```
Case weights:
  SCN-0042 (rank 1): score 0.74 + 1/1 = 1.74  → label: moderate_reorder
  SCN-0118 (rank 2): score 0.63 + 1/2 = 1.13  → label: moderate_reorder
  SCN-0207 (rank 3): score 0.55 + 1/3 = 0.88  → label: reorder_now

Aggregated label weights:
  moderate_reorder: 1.74 + 1.13 = 2.87
  reorder_now:      0.88

Total weight: 3.75
Winner: moderate_reorder
Confidence: 2.87 / 3.75 = 0.765  →  clamped to 0.77
```

**Without feedback:** decision = `moderate_reorder`, confidence = 0.77, source = `rag`

**With feedback override (if applicable):** if a stored correction maps `reorder_now → moderate_reorder` for `demand_supply_conflict` and similarity ≥ 0.12, the override fires. Here the vote already agrees with the correction, so no change occurs. The confidence gets a +0.05 boost and source becomes `rag_feedback`.

This path runs at zero cost and produces consistent results. It is appropriate for evaluation runs, testing, and environments without LLM access.

---

## 8. Folder and File Structure

```
code/
  Inventory_Dataset.xlsx       ← original UCI Online Retail dataset
  README.md
  requirements.txt
  .env.example

  app/
    streamlit_app.py           ← browser-based user interface

  data/
    processed/
      transactions.parquet
      product_daily.parquet
      scenarios.parquet
      scenarios.csv
    rag/
      chroma/                  ← ChromaDB vector index (persisted on disk)
    feedback.sqlite            ← planner feedback corrections (SQLite)

  docs/
    TECHNICAL_DOCUMENTATION.md

  notebooks/
    view_parquet_files.ipynb

  src/
    api.py                     ← FastAPI endpoint
    config.py                  ← paths and settings
    decision.py                ← decision pipeline (LLM + fallback)
    evaluation.py              ← standard evaluation runner
    feedback.py                ← feedback storage and retrieval
    llm.py                     ← LLM prompt building, parsing, and API calls
    rag.py                     ← ChromaDB retrieval logic
    schema.py                  ← Pydantic data models
    self_healing_evaluation.py ← before/after feedback evaluation

    data/
      add_feedback.py          ← manually add a correction
      build_rag_index.py       ← build the ChromaDB index
      convert_format.py        ← convert between Parquet and CSV
      generate_scenarios.py    ← generate synthetic scenarios
      prepare.py               ← clean and process the Excel dataset
      seed_feedback.py         ← seed sample feedback corrections for testing
      storage.py               ← load/save processed data files
      view_parquet.py          ← inspect Parquet or CSV files
```

---

## 9. File-by-File Explanation

### `Inventory_Dataset.xlsx`

The original UCI Online Retail transaction dataset. Contains customer purchase records used to estimate product demand.

### `src/config.py`

Stores all project paths and settings: data directories, ChromaDB path, feedback database path, LLM provider defaults, and pricing configuration.

### `src/data/prepare.py`

Reads the Excel file, removes invalid rows, and produces cleaned Parquet files: `transactions.parquet` and `product_daily.parquet`.

### `src/data/generate_scenarios.py`

Creates synthetic supply chain decision scenarios. Uses programmatic logic to assign conflict types and decision labels to training and evaluation examples. This script creates the case library that ChromaDB indexes. It is not the live decision engine.

### `src/data/build_rag_index.py`

Builds the ChromaDB vector index from the generated scenarios. Converts each scenario into a text document and stores its embedding vector.

### `src/rag.py`

Handles all ChromaDB retrieval logic. Converts scenarios to text documents, builds the index, and retrieves the top-k most similar scenarios for a query. Also retrieves feedback memories and applies score boosts to scenarios referenced in relevant past corrections.

### `src/llm.py`

All LLM-related logic lives here:

- `build_decision_reasoning_prompt()` — builds the structured prompt for LLM decision-making, including retrieved cases and feedback corrections
- `parse_llm_decision()` — parses the LLM's structured output into decision label, conflict type, confidence, and reason
- `generate_llm_explanation()` — sends a prompt to the configured LLM provider and returns the raw result
- `VALID_CONFLICT_TYPES` — shared list of valid conflict type strings
- `estimate_cost()` — calculates token cost for OpenAI-compatible providers
- Provider implementations: `_call_ollama()` and `_call_openai_compatible()`

### `src/decision.py`

The live decision engine. Implements both decision paths:

- **Path A (LLM)**: retrieves cases and feedback, builds the reasoning prompt, calls the LLM, parses the structured output into a `DecisionResponse`
- **Path B (case-based fallback)**: weighted voting over retrieved case labels, with optional feedback override

### `src/feedback.py`

Stores and retrieves planner feedback corrections in SQLite. Converts feedback records into text documents for TF-IDF similarity search. Provides `retrieve_feedback_memories()` for LLM context and `recommend_decision_from_feedback()` for the case-based override.

### `src/evaluation.py`

Runs the standard evaluation loop over scenarios. Reports decision accuracy, retrieval hit rate, feedback usage, latency, and cost. Supports LLM evaluation with `--use-llm`.

### `src/self_healing_evaluation.py`

Runs a before/after feedback evaluation to demonstrate self-healing. Intentionally creates an error-prone baseline, stores corrections, then measures improvement on test scenarios.

### `app/streamlit_app.py`

Browser-based UI. Lets the user enter a query, select a stock code, toggle RAG, feedback, and LLM options, and view the full decision response.

### `src/api.py`

FastAPI endpoint at `POST /decision`. Accepts a `DecisionRequest` JSON body and returns a `DecisionResponse`.

---

## 10. Dataset Explanation

The primary dataset is the UCI Online Retail dataset.

Columns:

```
InvoiceNo     → order or invoice number
StockCode     → product identifier
Description   → product name
Quantity      → units sold or returned
InvoiceDate   → transaction date and time
UnitPrice     → price per unit
CustomerID    → customer identifier
Country       → customer country
```

The dataset does not include actual warehouse inventory, real supplier status, real lead times, or human-approved reorder decisions. Because these fields are missing, the project generates synthetic scenarios to populate the case library.

---

## 11. Data Preparation

```bash
python3 -m src.data.prepare --format parquet
```

What happens:

```
Reads the Excel file
Removes rows with missing product descriptions
Converts invoice and stock IDs to strings
Calculates revenue
Extracts the invoice day
Groups product sales by day
Saves transactions.parquet and product_daily.parquet
```

---

## 12. Scenario Generation

```bash
python3 -m src.data.generate_scenarios --format parquet --sample-size 400
```

Each scenario contains:

```
scenario_id         unique identifier
stock_code          product identifier
description         product name
forecast_demand     estimated demand units
inventory_level     simulated inventory units
supplier_status     normal / delayed / unavailable / unknown
lead_time_days      simulated replenishment lead time
conflict_type       type of supply chain conflict
expected_decision   the correct decision label for this scenario
expected_reason     plain-English reason for the expected decision
```

These scenarios form the case library that ChromaDB indexes and the LLM reasons over.

---

## 13. Decision Labels and Conflict Types

### Decision Labels

```
reorder_now         Replenish inventory immediately
moderate_reorder    Reorder cautiously given an existing constraint
hold                Do not take major action now
reduce_inventory    Reduce stock or avoid additional ordering
investigate         Too much uncertainty — escalate to a human planner
```

### Conflict Types

```
shortage_risk           High demand, low inventory, short supply
demand_supply_conflict  High demand, but supplier is delayed or unavailable
overstock_risk          Low demand, high inventory
supplier_uncertainty    Supplier status unknown — high replenishment risk
mixed_signal            Multiple conflicting signals with no clear pattern
balanced                Signals are consistent — lower conflict
```

---

## 14. ChromaDB Vector Database and RAG Retrieval

ChromaDB is the vector database used for scenario retrieval.

How it works:

```
1. Each scenario is converted into a plain-text document describing its signals and expected decision.
2. The document is embedded using sentence-transformers (all-MiniLM-L6-v2), producing a 384-dimension semantic vector.
3. The vector is stored in ChromaDB on disk at data/rag/chroma/.
4. When a user submits a query, the query is embedded with the same model.
5. ChromaDB returns the top-k scenarios whose vectors are closest to the query vector (cosine similarity).
6. Scenarios linked to relevant feedback corrections receive a retrieval score boost.
```

Embedding model: `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions, runs on CPU, downloaded once and cached locally).
Configurable via the `EMBEDDING_MODEL` environment variable or `src/config.py`.

---

## 15. LLM-Based Decision Making (True RAG)

This is the primary decision path when `use_llm=True` and a provider is configured.

### What the LLM receives

The prompt (`build_decision_reasoning_prompt` in `src/llm.py`) contains:

```
The user query
Each retrieved scenario case with:
  - scenario ID and SKU
  - forecast demand and inventory level
  - supplier status and lead time
  - conflict type
  - decision label
  - retrieval score
Past planner feedback corrections (if any were retrieved)
The list of valid decision labels
The list of valid conflict types
```

### What the LLM is asked to do

```
Read each retrieved case and its signals carefully.
Consider the demand, inventory, supplier, and conflict type together.
Use any feedback corrections to avoid repeating known mistakes.
Choose the decision label that best fits this specific situation.
Output a structured response.
```

### LLM output format

The LLM is instructed to respond in exactly this format:

```
DECISION: <label>
CONFLICT_TYPE: <conflict>
CONFIDENCE: <number between 0.55 and 0.95>
REASON: <2-3 sentences referencing the retrieved cases and any feedback>
```

### Parsing

`parse_llm_decision()` in `src/llm.py` extracts the four fields using regex. If the output cannot be parsed or the decision label is not in the valid list, the function returns `None` and the system falls back to Path B automatically.

### What this achieves

Unlike weighted voting, the LLM can:

```
Identify which retrieved case is most relevant to the specific query signals
Reason about combinations of signals not perfectly covered by any single retrieved case
Incorporate past feedback corrections into its reasoning
Explain its reasoning in traceable terms
```

### `explanation_source` values

```
llm_decision       LLM successfully generated and the output was parsed
rag                Case-based fallback ran, no feedback override
rag_feedback       Case-based fallback ran, feedback override applied
```

---

## 16. Case-Based Fallback Decision (Path B — Automatic Fallback)

This path activates automatically when no LLM provider is configured, when the LLM call fails, or when the output cannot be parsed. It is not the intended default — Path A (LLM decision) is. Path B guarantees the system always returns a valid decision.

### How it works

```
1. Each retrieved scenario is assigned a weight:
      weight = retrieval_score + (1 / rank)
2. Decision label weights are aggregated across all retrieved cases.
3. The label with the highest total weight is selected.
4. Confidence is calculated as the winning label's share of total weight, clamped to [0.55, 0.94].
5. Feedback memory is checked for a correction that matches the current decision and conflict type.
6. If a matching correction exists above the similarity threshold, the decision is overridden.
7. If a feedback override was applied, confidence receives a +0.05 boost, capped at 0.93.
```

### When to use this path

```
Default evaluation runs (zero cost, fast)
Environments without LLM access
Comparison baseline against the LLM path
```

---

## 17. Feedback-Driven Self-Healing

Feedback memory is how the system learns from planner corrections.

### How feedback is stored

Feedback is stored in SQLite at `data/feedback.sqlite`.

Each record contains:

```
query                 the original user question
retrieved_ids         scenario IDs retrieved by RAG
system_decision       what the system recommended
correct_decision      what the planner says is correct
feedback              plain-English correction explanation
stock_code            product identifier
conflict_type         conflict type of the query
retrieval_method      e.g. rag_chromadb
latency_ms            response time in milliseconds
cost_usd              estimated cost if LLM was used
created_at            timestamp
```

### How feedback is used in the LLM path (Path A)

```
Before building the decision prompt, the system retrieves the top-3 most
relevant feedback corrections from SQLite using TF-IDF similarity search.

The corrections are included in the LLM prompt as:
"Past planner feedback corrections (what planners fixed in similar situations)"

The LLM reads these corrections and avoids repeating the same mistakes.

feedback_used is set to True if corrections were available.
self_healing_action is set to "feedback_informed_llm_decision".
```

### How feedback is used in the case-based path (Path B)

```
After weighted voting selects a decision, the system checks whether a similar
correction exists for that decision and conflict type.

If a matching correction is found above the similarity threshold:
  - The decision is overridden to the corrected label.
  - self_healing_action records the correction reason.
  - explanation_source is set to "rag_feedback".
```

### Worked Example — Self-Healing in Action

This example shows the full before-and-after lifecycle of a self-healing correction.

**Step 1 — First query (no feedback yet):**

```
Query:   "Should I reorder WALL ART BIG LOVE? (SKU: 22090)"
Signals: Demand = 45 units | Inventory = 38 units | Supplier = DELAYED | Lead time = 12 days

Retrieved cases vote:
  SCN-0031: demand=50, inventory=40, supplier=delayed → moderate_reorder (weight 1.68)
  SCN-0099: demand=42, inventory=35, supplier=normal  → reorder_now     (weight 1.24)
  SCN-0155: demand=38, inventory=30, supplier=normal  → reorder_now     (weight 0.85)

Weighted vote result:
  reorder_now:      2.09  ← winner
  moderate_reorder: 1.68

System decision: reorder_now   (incorrect — supplier delay was ignored)
```

**Step 2 — Planner reviews and corrects:**

```
Planner sees the decision and disagrees.
The supplier is delayed by 12 days — ordering aggressively now means stock
will arrive late and could create a cash-flow problem.

Planner submits correction:
  system_decision:  reorder_now
  correct_decision: moderate_reorder
  feedback:         "Supplier delay of 12 days makes aggressive reordering risky.
                     Use moderate reorder to limit exposure."
  conflict_type:    demand_supply_conflict
  stock_code:       22090
```

**Step 3 — Feedback stored in SQLite:**

```sql
INSERT INTO feedback (
  query, system_decision, correct_decision, feedback,
  stock_code, conflict_type
) VALUES (
  'Should I reorder WALL ART BIG LOVE?',
  'reorder_now', 'moderate_reorder',
  'Supplier delay of 12 days makes aggressive reordering risky. Use moderate reorder.',
  '22090', 'demand_supply_conflict'
);
```

**Step 4 — A new similar query arrives:**

```
Query:   "Should I reorder JUMBO BAG VINTAGE LEAF? (SKU: 22085)"
Signals: Demand = 40 units | Inventory = 35 units | Supplier = DELAYED | Lead time = 10 days

Retrieved cases vote:
  reorder_now:      1.95  ← winner by vote
  moderate_reorder: 1.41

Without feedback: decision = reorder_now  (same mistake would repeat)
```

**Step 5 — Self-healing fires:**

```
Feedback retrieval:
  TF-IDF query matches the stored correction (similar delayed-supplier wording)
  Similarity score: 0.34  (above threshold 0.12)
  Conflict type match: demand_supply_conflict ✓
  Stored correction: reorder_now → moderate_reorder

Override applied:
  decision changed:       reorder_now  →  moderate_reorder
  self_healing_action:    "feedback_override: 1 similar correction(s)
                           changed reorder_now to moderate_reorder."
  explanation_source:     rag_feedback
  confidence boost:       +0.05  (capped at 0.93)

Final decision: moderate_reorder  ✓  (correct)
```

**Summary:** One planner correction was enough to fix a recurring mistake across all future similar delayed-supplier queries — without any model retraining.

---

## 17b. Decision Scenarios — Quick Reference

The table below shows the expected system decision for each combination of supply chain signals. These cover the six canonical conflict types the system is designed to handle.

| Scenario | Demand | Inventory vs Demand | Supplier | Decision | Conflict Type |
|---|---|---|---|---|---|
| Supplier unknown | Any | Any | UNAVAILABLE or UNKNOWN | `investigate` | `supplier_uncertainty` |
| High demand, tight stock, slow supplier | ≥ 30 units | < 120% of demand | DELAYED | `moderate_reorder` | `demand_supply_conflict` |
| High demand, tight stock, reliable supplier | ≥ 30 units | < 120% of demand | NORMAL | `reorder_now` | `shortage_risk` |
| Low demand, excess stock | ≤ 5 units | > 600% of demand | Any | `reduce_inventory` | `overstock_risk` |
| High demand but already well-stocked | ≥ 30 units | > 600% of demand | Any | `hold` | `mixed_signal` |
| Normal demand and stock | 6–29 units | 120%–600% of demand | Any | `hold` | `balanced` |

> **Key insight:** Supplier status is checked first (Rule 1) because it overrides all demand-inventory logic. An unknown supplier means you cannot safely replenish regardless of how urgent demand looks.

### Self-healing evaluation

```bash
python3 -m src.self_healing_evaluation --train-size 80 --test-size 120
```

This evaluation:

```
1. Creates an error-prone baseline by running without feedback.
2. Stores corrections from training scenarios.
3. Re-runs on test scenarios with feedback active.
4. Reports accuracy_before_feedback, accuracy_after_feedback, and improvement_rate.
```

Recent result:

```
accuracy_before_feedback:  0.5333
accuracy_after_feedback:   1.0000
improvement_rate:          0.8750
learned_corrections:       2
```

---

## 18. Evaluation and Metrics

### Standard evaluation

```bash
python3 -m src.evaluation --limit 100
```

Reports:

| Metric | Description |
|---|---|
| `is_correct` | System decision matches expected label |
| `retrieval_hit` | Expected scenario appears in retrieved top-k |
| `feedback_used` | Feedback memory influenced the decision |
| `latency_ms` | Response time in milliseconds |
| `cost_usd` | Estimated LLM API cost |
| `explanation_source` | Which path produced the decision |

Recent result (Path B — case-based fallback, no LLM provider configured):

```
decision accuracy:    0.76
retrieval hit rate:   0.85
cost:                 $0.00
```

### Self-healing evaluation

Reports:

| Metric | Description |
|---|---|
| `accuracy_before_feedback` | Accuracy before any corrections are stored |
| `accuracy_after_feedback` | Accuracy after corrections are applied |
| `improvement_rate` | (after - before) / before |
| `learned_corrections` | Number of distinct corrections stored |

### Improvement rate formula

```
improvement_rate = (accuracy_after_feedback - accuracy_before_feedback) / accuracy_before_feedback
```

---

## 19. Required Software and Hardware

### Software

```
Python 3.11+
pip
```

Install packages:

```bash
pip install -r requirements.txt
```

Optional:

```
Ollama — for local LLM decision-making (free)
OpenAI-compatible API key — for paid LLM comparison
Jupyter — for notebook-based data inspection
```

### Hardware

Path B fallback mode (no LLM provider configured):

```
CPU only
8 GB RAM recommended
No GPU required
No internet required
No API cost
```

Ollama LLM mode:

```
16 GB RAM recommended
GPU helpful but not required
No token cost
```

OpenAI-compatible API mode:

```
Internet required
API key required
Token cost applies
```

---

## 20. Setup Instructions

```bash
cd /Users/daniel22/Desktop/Desktop/Education/Walsh_DBA/DBA/Capstone/code

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
```

---

## 21. Run the Complete Pipeline

Run these commands in order:

```bash
# Step 1 — Clean and process the dataset
python3 -m src.data.prepare --format parquet

# Step 2 — Generate synthetic scenarios
python3 -m src.data.generate_scenarios --format parquet --sample-size 400

# Step 3 — Build the ChromaDB RAG index
python3 -m src.data.build_rag_index

# Step 4 — Seed planner feedback corrections for testing
python3 -m src.data.seed_feedback --limit 80 --clear

# Step 5 — Run standard evaluation (Path B fallback, no LLM provider — zero cost baseline)
python3 -m src.evaluation --limit 100 --no-llm

# Step 6 — Run self-healing evaluation
python3 -m src.self_healing_evaluation --train-size 80 --test-size 120
```

Steps 1 through 6 must run in this order. Each step depends on the output of the previous step.

---

## 22. Run the Streamlit UI

```bash
python3 -m streamlit run app/streamlit_app.py --server.port 8501 --server.fileWatcherType poll
```

Open `http://localhost:8501` in a browser.

The UI lets you configure:

```
query text
stock code (optional)
RAG on/off
feedback memory on/off
LLM on/off
LLM provider (none / ollama / openai)
LLM model
```

---

## 23. Run the API

```bash
python3 -m uvicorn src.api:app --reload --port 8000
```

Endpoint: `POST /decision`

Example request body:

```json
{
  "query": "Should I reorder a product with high demand and supplier delay?",
  "top_k": 5,
  "use_rag": true,
  "use_feedback": true,
  "use_llm": true,
  "llm_provider": "ollama",
  "llm_model": "llama3.1:8b"
}
```

---

## 24. Data Format Commands

Generate CSV instead of Parquet:

```bash
python3 -m src.data.prepare --format csv
python3 -m src.data.generate_scenarios --format csv --sample-size 400
```

Convert between formats:

```bash
python3 -m src.data.convert_format --format csv
python3 -m src.data.convert_format --format parquet
```

Inspect files:

```bash
python3 -m src.data.view_parquet scenarios.parquet --rows 10
python3 -m src.data.view_parquet scenarios.csv --rows 10
```

---

## 25. Feedback Commands

Seed sample feedback for testing:

```bash
python3 -m src.data.seed_feedback --limit 80 --clear
```

Add one manual correction:

```bash
python3 -m src.data.add_feedback \
  --query "Should I reorder WALL ART BIG LOVE?" \
  --retrieved-ids SCN-0003 \
  --system-decision reorder_now \
  --correct-decision moderate_reorder \
  --feedback "Supplier delay makes aggressive reordering risky." \
  --stock-code 23531 \
  --conflict-type demand_supply_conflict
```

---

## 26. LLM Commands

Use local Ollama (free):

```bash
ollama pull llama3.1:8b
python3 -m src.evaluation --limit 20 --use-llm --llm-provider ollama --llm-model llama3.1:8b
```

Use OpenAI-compatible API (paid):

```bash
export OPENAI_API_KEY="your_api_key_here"
python3 -m src.evaluation --limit 20 --use-llm --llm-provider openai --llm-model gpt-4.1-nano
```

---

## 27. Cost Explanation

| Component | Cost |
|---|---|
| ChromaDB RAG retrieval | Free |
| SQLite feedback storage and retrieval | Free |
| Case-based fallback decision | Free |
| LLM decision via Ollama | Free (local compute) |
| LLM decision via OpenAI | Paid per token |

Path A (true RAG with LLM) is the default mode. Running without an LLM provider configured automatically falls back to Path B at $0.00 cost. Use `--no-llm` to explicitly force Path B for baseline comparison.

---

## 28. Research Question Mapping

**RQ1: Can RAG integrate supply chain data for decision support?**

Yes. Scenario documents are built from the UCI retail dataset and synthetic signals, indexed in ChromaDB, and retrieved by similarity for every query. The retrieved cases form the evidence base for the LLM decision.

**RQ2: Can the system handle conflicting signals?**

Yes. Retrieved cases carry conflict type labels and full signal data. The LLM reads all signals — demand, inventory, supplier status, lead time — and reasons across them to produce a decision appropriate for the specific conflict pattern. The case-based fallback aggregates across conflict-labelled cases by weighted score.

**RQ3: Can feedback enable self-healing?**

Yes. In the LLM path, planner corrections are retrieved and passed directly into the LLM prompt, allowing the LLM to incorporate past mistakes into its reasoning. In the case-based path, corrections override the weighted voting decision when a similar correction is found above the similarity threshold. Self-healing evaluation shows improvement from 53% to 100% accuracy on corrected patterns.

**RQ4: Can cost and latency be optimised?**

Yes. Path A (true RAG) uses Ollama for LLM decisions at zero token cost using local compute. When no LLM provider is configured, the system automatically falls back to Path B (case-based) at zero cost — ChromaDB retrieval is always local. OpenAI is provided as an optional paid comparison. Evaluation conditions are designed to measure all three points on the cost/accuracy curve.

---

## 29. Troubleshooting

**Excel file missing:**

```
Ensure Inventory_Dataset.xlsx is in the code/ folder.
```

**Parquet read error:**

```bash
pip install pyarrow
```

**ChromaDB index empty:**

```bash
python3 -m src.data.build_rag_index
```

**Streamlit fails to start:**

```bash
python3 -m streamlit run app/streamlit_app.py --server.port 8501 --server.fileWatcherType poll
```

**Ollama LLM fails:**

```
Ensure Ollama is installed and running.
Pull the model: ollama pull llama3.1:8b
```

**OpenAI LLM fails:**

```
Check OPENAI_API_KEY environment variable.
Check model name and billing access.
```

**LLM output cannot be parsed (falls back to case-based):**

```
This is expected behaviour. The system automatically falls back to the case-based
path when the LLM does not respond in the required structured format.
Reduce model temperature if this happens frequently.
```

---

## 30. Future Work

```
Compare ChromaDB retrieval against FAISS
Connect real inventory data from an ERP system
Connect real supplier status data
Balance synthetic scenario distribution across conflict types
Run human planner evaluation study
Add user authentication for a deployed version
Evaluate LLM decision accuracy against case-based baseline systematically
```

---

## One-Sentence Summary

This project is a Conflict-Aware Self-Healing RAG system for supply chain decision support, where ChromaDB retrieves similar historical scenarios and planner feedback corrections, and an LLM reasons across that retrieved evidence to generate an explainable inventory decision — with a zero-cost case-based fallback when no LLM is configured.
