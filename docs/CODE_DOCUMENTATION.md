# Code Documentation — Conflict-Aware Self-Healing Supply Chain RAG

Complete function-by-function reference for every source file in the project.

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [src/config.py](#srcconfigpy)
3. [src/schema.py](#srcschemapy)
4. [src/llm.py](#srcllmpy)
5. [src/rag.py](#srcragpy)
6. [src/decision.py](#srcdecisionpy)
7. [src/feedback.py](#srcfeedbackpy)
8. [src/evaluation.py](#srcevaluationpy)
9. [src/self_healing_evaluation.py](#srcself_healing_evaluationpy)
10. [src/api.py](#srcapipy)
11. [src/data/storage.py](#srcdatastoragepy)
12. [src/data/prepare.py](#srcdatapreparepy)
13. [src/data/generate_scenarios.py](#srcdatagenerate_scenariospy)
14. [src/data/build_rag_index.py](#srcdatabuild_rag_indexpy)
15. [src/data/add_feedback.py](#srcdataadd_feedbackpy)
16. [src/data/seed_feedback.py](#srcdataseed_feedbackpy)
17. [src/data/convert_format.py](#srcdataconvert_formatpy)
18. [src/data/view_parquet.py](#srcdataview_parquetpy)
19. [app/streamlit_app.py](#appstreamlit_apppy)

---

## Architecture Overview

The system implements a **two-path Retrieval-Augmented Generation (RAG) pipeline** for inventory decision support.

```
Raw Excel data
     │
     ▼ src/data/prepare.py
transactions.parquet + product_daily.parquet
     │
     ▼ src/data/generate_scenarios.py
scenarios.parquet  ──►  src/data/build_rag_index.py  ──►  ChromaDB
     │                                                         │
     └─────────────────────────────────────────────────────────┘
                                                               │
User query ──►  src/decision.py:generate_decision()  ◄────────┘
                    │                    │
         Path A (true RAG     Path B (case-based
          — default)             fallback only)
          src/llm.py             weighted voting
                    │                    │
              src/feedback.py  ◄─────────┘   (override / context)
                    │
              DecisionResponse
                    │
        ┌───────────┴───────────┐
   src/api.py              app/streamlit_app.py
  (FastAPI)                  (Streamlit UI)
```

**Data flow summary:**
- Raw transactions are prepared and aggregated into daily demand summaries.
- Demand summaries are used to generate synthetic labelled scenarios.
- Scenarios are indexed into ChromaDB using sentence-transformer embeddings (all-MiniLM-L6-v2) for semantic retrieval.
- Planner corrections are stored in SQLite and retrieved via TF-IDF similarity.
- At query time the decision engine retrieves relevant scenarios and feedback, then calls an LLM to generate the decision (Path A — default). Path B (weighted voting over case labels) runs automatically as a fallback when no LLM provider is configured or the LLM call fails.

**Decision generation — quick example:**

```
Query: "Should I reorder CREAM CUPID HEARTS COAT HANGER?" (SKU 23166)

Signals:
  forecast_demand = 38 units
  inventory_level = 40 units  →  only 5% buffer above demand
  supplier_status = delayed
  lead_time_days  = 8

ChromaDB retrieves 3 similar historical scenarios:
  SCN-0042 (score 0.74) → moderate_reorder   (demand_supply_conflict)
  SCN-0118 (score 0.63) → moderate_reorder   (demand_supply_conflict)
  SCN-0207 (score 0.55) → reorder_now        (shortage_risk)

Path B weighted vote:
  moderate_reorder: 1.74 + 1.13 = 2.87  ← winner
  reorder_now:      0.88
  → decision = moderate_reorder, confidence = 0.77

Path A (LLM):
  LLM reads all 3 cases + feedback context
  → DECISION: moderate_reorder | CONFIDENCE: 0.81
  → REASON: "Supplier delay makes aggressive reorder risky; moderate
             reorder aligns with two similar retrieved cases."

Self-healing (if past correction exists):
  Stored correction: reorder_now → moderate_reorder for demand_supply_conflict
  → Override fires if similarity ≥ 0.12
  → explanation_source = "rag_feedback"
```

**Six canonical decision scenarios:**

| Signals | Decision | Conflict |
|---|---|---|
| Supplier UNAVAILABLE or UNKNOWN | `investigate` | supplier_uncertainty |
| Demand ≥ 30, stock < 120% demand, supplier DELAYED | `moderate_reorder` | demand_supply_conflict |
| Demand ≥ 30, stock < 120% demand, supplier NORMAL | `reorder_now` | shortage_risk |
| Demand ≤ 5, stock > 600% demand | `reduce_inventory` | overstock_risk |
| Demand ≥ 30, stock > 600% demand | `hold` | mixed_signal |
| All other combinations | `hold` | balanced |

---

## src/config.py

**Purpose:** Central configuration — all file paths, LLM settings, and pricing constants used across the project. No functions, only module-level constants.

| Constant | Type | Description |
|---|---|---|
| `PROJECT_ROOT` | `Path` | Absolute path to the repo root, derived from this file's location. |
| `RAW_DATA_PATH` | `Path` | Path to `Inventory_Dataset.xlsx`. |
| `DATA_DIR` | `Path` | Root data directory (`data/`). |
| `PROCESSED_DIR` | `Path` | Processed datasets directory (`data/processed/`). |
| `RAG_DIR` | `Path` | RAG artefacts directory (`data/rag/`). |
| `CHROMA_PATH` | `Path` | ChromaDB persistence directory (`data/rag/chroma/`). |
| `CHROMA_COLLECTION_NAME` | `str` | Name of the ChromaDB collection: `"supply_chain_scenarios"`. |
| `DUCKDB_PATH` | `Path` | DuckDB database path (reserved for future use). |
| `FEEDBACK_DB_PATH` | `Path` | SQLite feedback store (`data/feedback.sqlite`). |
| `DEFAULT_TOP_K` | `int` | Default number of scenarios to retrieve (5). |
| `DEFAULT_DATA_FORMAT` | `str` | Default data file format (`"parquet"`). |
| `DEFAULT_LLM_PROVIDER` | `str` | Active LLM provider read from `LLM_PROVIDER` env var (default `"none"`). |
| `DEFAULT_LLM_MODEL` | `str` | Active model name read from `LLM_MODEL` env var (default `"llama3.1:8b"`). |
| `OLLAMA_BASE_URL` | `str` | Ollama API base URL (default `http://localhost:11434`). |
| `OPENAI_BASE_URL` | `str` | OpenAI-compatible API base URL. |
| `OPENAI_API_KEY` | `str` | API key read from `OPENAI_API_KEY` env var. |
| `LLM_PRICING` | `dict` | Per-million-token input/output prices keyed by `"provider:model"`. |

---

## src/schema.py

**Purpose:** Pydantic data models and enumerations shared across the decision pipeline. Defines the canonical vocabulary for supplier states, decision labels, and the request/response contract.

### Enumerations

#### `SupplierStatus(str, Enum)`
Possible supplier availability states.

| Value | Meaning |
|---|---|
| `NORMAL` | Supplier operating without issues. |
| `DELAYED` | Supplier operating but with delivery delays. |
| `UNAVAILABLE` | Supplier cannot fulfil orders. |
| `UNKNOWN` | Supplier status is not known. |

#### `DecisionLabel(str, Enum)`
Inventory decision actions the system can recommend.

| Value | Meaning |
|---|---|
| `REORDER_NOW` | Immediate replenishment required. |
| `MODERATE_REORDER` | Partial or cautious replenishment. |
| `HOLD` | No action needed; current stock is sufficient. |
| `REDUCE_INVENTORY` | Actively reduce excess stock. |
| `INVESTIGATE` | Situation is unclear; human review required. |

### Models

#### `Scenario(BaseModel)`
A single synthetic supply chain decision scenario used for RAG indexing and evaluation.

| Field | Type | Description |
|---|---|---|
| `scenario_id` | `str` | Unique identifier (e.g. `"SCN-0001"`). |
| `stock_code` | `str` | Product SKU. |
| `description` | `str` | Product name. |
| `forecast_demand` | `float` | Demand in units. |
| `inventory_level` | `float` | Current stock in units. |
| `supplier_status` | `SupplierStatus` | Supplier availability. |
| `lead_time_days` | `int` | Days until next delivery. |
| `conflict_type` | `str` | Category of demand/supply tension. |
| `expected_decision` | `DecisionLabel` | Ground-truth label for evaluation. |
| `expected_reason` | `str` | Human-readable reason for the label. |

#### `DecisionRequest(BaseModel)`
Input payload for a decision query.

| Field | Type | Default | Description |
|---|---|---|---|
| `query` | `str` | — | Free-text decision question from the planner. |
| `stock_code` | `Optional[str]` | `None` | Product SKU to focus retrieval. |
| `top_k` | `int` | `5` | Number of scenarios to retrieve (1–10). |
| `use_rag` | `bool` | `True` | Use ChromaDB semantic retrieval. |
| `use_feedback` | `bool` | `True` | Apply feedback memory. |
| `use_llm` | `bool` | `True` | Attempt Path A (LLM decision). Falls back to Path B automatically if no provider configured. |
| `llm_provider` | `Optional[str]` | `None` | Override LLM provider (`"ollama"` or `"openai"`). |
| `llm_model` | `Optional[str]` | `None` | Override LLM model name. |

#### `DecisionResponse(BaseModel)`
Structured output returned by the decision engine.

| Field | Type | Description |
|---|---|---|
| `decision` | `DecisionLabel` | Recommended action. |
| `confidence` | `float` | Score between 0.55 and 0.95. |
| `conflict_type` | `str` | Identified demand/supply tension type. |
| `explanation` | `str` | Business-readable narrative. |
| `explanation_source` | `str` | `"rag"`, `"rag_feedback"`, or `"llm_decision"`. |
| `retrieved_ids` | `list[str]` | Scenario IDs used as evidence. |
| `retrieval_method` | `str` | `"rag_chromadb"` or `"keyword"`. |
| `retrieved_context` | `list[str]` | Plain-text documents of retrieved scenarios. |
| `feedback_used` | `bool` | Whether feedback memory influenced the result. |
| `feedback_context` | `list[str]` | Feedback document strings used. |
| `self_healing_action` | `str` | Describes any self-healing override applied. |
| `latency_ms` | `float` | End-to-end response time in milliseconds. |
| `estimated_cost_usd` | `float` | Estimated LLM token cost in USD. |
| `llm_provider` | `str` | Provider used (`"none"` if Path B). |
| `llm_model` | `str` | Model used (`"none"` if Path B). |

---

## src/llm.py

**Purpose:** LLM prompt building, structured output parsing, and provider call logic. Supports Ollama (local, free) and OpenAI-compatible APIs (paid).

### Dataclass

#### `LLMResult`
Raw result returned by an LLM provider call.

| Field | Type | Description |
|---|---|---|
| `text` | `str` | Generated response text. |
| `provider` | `str` | Provider that produced this result. |
| `model` | `str` | Model name that produced this result. |
| `prompt_tokens` | `int` | Input tokens consumed. |
| `completion_tokens` | `int` | Output tokens generated. |
| `estimated_cost_usd` | `float` | Estimated cost in USD. |

### Module-level constant

#### `VALID_CONFLICT_TYPES`
`list[str]` — The six recognised conflict type strings:
`"shortage_risk"`, `"demand_supply_conflict"`, `"overstock_risk"`, `"supplier_uncertainty"`, `"mixed_signal"`, `"balanced"`.

### Functions

#### `build_decision_prompt(query, scenario, decision, confidence, conflict_type, decision_reason, retrieved_ids, retrieved_context) -> str`
Builds a **plain-text explanation prompt** from an already-determined decision. Used when the decision label has been selected by Path B and an LLM is being asked only to narrate the result in business language.

The prompt instructs the LLM not to change the decision label — it may only explain it. The output is sent to `generate_llm_explanation`.

**Parameters:**
- `query` — original user question
- `scenario` — primary retrieved scenario as a dict
- `decision` — already-chosen decision label string
- `confidence` — confidence score for the decision
- `conflict_type` — conflict type string
- `decision_reason` — technical reason from the decision engine
- `retrieved_ids` — list of retrieved scenario ID strings
- `retrieved_context` — optional list of RAG document strings

**Returns:** Formatted prompt string.

---

#### `generate_llm_explanation(prompt, provider, model) -> LLMResult`
Dispatches a prompt to the configured LLM provider and returns the raw result.

Routes to `_call_ollama` or `_call_openai_compatible` based on the resolved provider name. Raises `RuntimeError` if provider is `"none"`, raises `ValueError` for unrecognised providers.

**Parameters:**
- `prompt` — full prompt string
- `provider` — `"ollama"` or `"openai"` (falls back to `DEFAULT_LLM_PROVIDER`)
- `model` — model name (falls back to `DEFAULT_LLM_MODEL`)

**Returns:** `LLMResult` with generated text and token usage.

---

#### `estimate_cost(provider, model, prompt_tokens, completion_tokens) -> float`
Calculates the estimated USD cost for a provider/model/token-count combination using the `LLM_PRICING` table in config.

The lookup key is `"provider"` for Ollama/none or `"provider:model"` for OpenAI variants. Returns 0.0 for unknown keys. Result is rounded to 8 decimal places.

---

#### `estimate_tokens(text) -> int`
Approximates token count for providers that do not return usage metadata. Uses whitespace tokenisation — counts non-whitespace words. Returns at least 1.

---

#### `build_decision_reasoning_prompt(query, retrieved_cases, feedback_contexts, valid_labels) -> str`
Builds the **structured reasoning prompt** used by Path A (LLM decision). Unlike `build_decision_prompt`, here the LLM is asked to *make* the decision, not just explain one.

The prompt includes:
- the user query
- all retrieved scenario cases with their inventory signals and decision labels
- past planner feedback corrections
- the list of valid decision labels and conflict types

The LLM is instructed to respond in a strict `DECISION / CONFLICT_TYPE / CONFIDENCE / REASON` format parseable by `parse_llm_decision`.

**Parameters:**
- `query` — user's natural-language question
- `retrieved_cases` — list of scenario row dicts (from `DataFrame.to_dict("records")`)
- `feedback_contexts` — list of feedback memory document strings
- `valid_labels` — list of `DecisionLabel` string values

**Returns:** Formatted prompt string.

---

#### `parse_llm_decision(text, valid_labels, valid_conflicts) -> Optional[dict]`
Parses the structured LLM output from `build_decision_reasoning_prompt` using regex.

Extracts four fields: `DECISION`, `CONFLICT_TYPE`, `CONFIDENCE`, `REASON`. Returns `None` (triggering Path B fallback) if any field is missing or if the decision label is not in `valid_labels`. Confidence is clamped to [0.55, 0.95].

**Parameters:**
- `text` — raw LLM response string
- `valid_labels` — accepted decision label strings
- `valid_conflicts` — accepted conflict type strings

**Returns:** `dict` with keys `decision`, `conflict_type`, `confidence`, `reason`, or `None` on parse failure.

---

#### `_call_ollama(prompt, model) -> LLMResult` *(private)*
Sends a prompt to a locally running Ollama instance via `POST /api/generate` with `stream=False` and `temperature=0.2`. Uses `prompt_eval_count` and `eval_count` from the response payload for token counts, falling back to `estimate_tokens` if missing. Cost is always 0.0 for Ollama.

---

#### `_call_openai_compatible(prompt, model) -> LLMResult` *(private)*
Sends a prompt to an OpenAI-compatible `/chat/completions` endpoint. The prompt becomes the user message; a fixed system message sets the assistant role. Reads `OPENAI_API_KEY` and raises `RuntimeError` if it is not set. Uses `usage.prompt_tokens` and `usage.completion_tokens` from the response, calling `estimate_cost` for the USD figure.

---

## src/rag.py

**Purpose:** ChromaDB-backed retrieval for supply chain scenarios and feedback-score boosting. Scenarios are embedded with `sentence-transformers/all-MiniLM-L6-v2` and retrieved by cosine similarity.

### Class

#### `SentenceTransformerEmbeddingFunction(EmbeddingFunction[Documents])`
ChromaDB-compatible embedding function backed by a sentence-transformers model. Produces semantically meaningful 384-dimension dense vectors — capturing word meaning and context — significantly improving retrieval precision over hash-based approaches.

**Constructor:** `__init__(model_name=EMBEDDING_MODEL)`
- `model_name` — HuggingFace model identifier. Downloaded once on first use, then cached locally. Defaults to `all-MiniLM-L6-v2` from `src/config.py`.

**`__call__(input) -> Embeddings`**
Entry point called by ChromaDB when indexing or querying. Encodes a batch of documents using the loaded model with `normalize_embeddings=True`, returning a list of L2-normalised float vectors.

---

### Functions

#### `get_chroma_client() -> chromadb.PersistentClient`
Returns a persistent ChromaDB client pointed at `CHROMA_PATH`, creating the directory if needed.

---

#### `get_scenario_collection()`
Returns (or creates) the named ChromaDB collection using `SentenceTransformerEmbeddingFunction`. The collection is named `CHROMA_COLLECTION_NAME` and includes a description in its metadata.

---

#### `scenario_to_document(row) -> str`
Converts a scenario row (Series or dict) to a plain-text document string for ChromaDB indexing. Includes all key scenario fields — scenario ID, SKU, description, demand, inventory, supplier status, lead time, conflict type, expected decision, and reason — in a single sentence-format string.

---

#### `build_query_text(query, stock_code) -> str`
Augments a user query by appending the stock code in two forms (`SKU {code} stock code {code}`) to improve ChromaDB retrieval precision. Returns the query unchanged if no stock code is provided.

---

#### `build_rag_index(scenarios) -> int`
Indexes all scenario documents into ChromaDB using sentence-transformer embeddings. Deletes and recreates the collection on every call to ensure the embedding function and stored vectors are always in sync — reusing an old collection built with a different embedding function causes silent retrieval failures. Returns the count of documents added.

**Parameter:** `scenarios` — full scenarios DataFrame.

---

#### `retrieve_with_rag(query, scenarios, stock_code, top_k, use_feedback) -> tuple[DataFrame, list[str], list[float]]`
Core retrieval function. Performs the following steps:

1. Builds the collection and index if not already present.
2. Augments the query with `build_query_text`.
3. Queries ChromaDB for `max(top_k * 3, top_k)` candidates.
4. Converts distances to scores: `score = 1 / (1 + distance)`.
5. Adds a **+0.25 stock-code boost** for scenarios matching the query's SKU.
6. If `use_feedback=True`, calls `retrieve_feedback_memories` and applies a **feedback boost** (up to +0.30) to scenarios referenced in highly-similar feedback records (score ≥ 0.12).
7. Ranks all candidates by final score, selects top-k.
8. Returns the matched scenario rows from the full DataFrame, their document strings, and their scores.

**Returns:** `(retrieved_df, context_documents, retrieval_scores)`

---

## src/decision.py

**Purpose:** Live decision engine implementing the two-path RAG pipeline. Orchestrates retrieval, LLM calls, feedback lookups, and constructs the final `DecisionResponse`.

### Functions

#### `load_scenarios() -> pd.DataFrame`
Loads the processed `scenarios` file via `load_processed`. Raises `FileNotFoundError` with a helpful message directing the user to run `generate_scenarios` first.

---

#### `retrieve(request, scenarios) -> pd.DataFrame`
Keyword-based fallback retrieval used when `request.use_rag=False`.

1. If `request.stock_code` is set, filters scenarios to exact SKU matches and returns up to `top_k` rows.
2. Otherwise, tokenises the query and scores descriptions by term-overlap count.
3. Sorts by overlap score and forecast demand descending, returns top-k rows.

---

#### `retrieve_context(request, scenarios) -> tuple[DataFrame, list[str], str]`
Routes retrieval to ChromaDB RAG or keyword fallback based on `request.use_rag`.

- **RAG path:** Calls `retrieve_with_rag`, then annotates each context string with its retrieval score before returning.
- **Keyword path:** Calls `retrieve`, builds context strings inline.

**Returns:** `(retrieved_df, context_strings, retrieval_method_name)`

---

#### `decide_from_retrieved_cases(retrieved) -> tuple[DecisionLabel, str, str, float]`
**Path B core logic.** Performs weighted voting over the retrieved scenario case labels.

For each retrieved scenario (ranked 1..n):
- `weight = retrieval_score + 1/rank`

Accumulates weights per decision label and per conflict type. Selects the maximum-weight label for each. Confidence is computed as the winning label's weight share, clamped to [0.55, 0.94].

Constructs a reason string describing the primary retrieved case and the full weight breakdown.

**Returns:** `(DecisionLabel, conflict_type_str, reason_str, confidence_float)`

---

#### `generate_decision(request) -> DecisionResponse`
**Main entry point.** Runs the full two-path decision pipeline.

**Setup:**
- Records start time.
- Loads scenarios.
- Calls `retrieve_context` to get retrieved cases.
- Retrieves feedback memories for LLM context (if `use_feedback=True`).

**Path A — true RAG (default)** (runs when a provider is configured):
1. Builds `build_decision_reasoning_prompt` with retrieved cases and feedback contexts.
2. Calls `generate_llm_explanation`.
3. Parses output with `parse_llm_decision`.
4. On success: sets `decision`, `conflict`, `confidence`, `reason`, marks `explanation_source = "llm_decision"`.
5. On failure (any exception or parse returning `None`): falls through automatically to Path B.

**Path B — case-based fallback (automatic fallback only)** (runs when no provider is configured or Path A fails):
1. Calls `decide_from_retrieved_cases` to get weighted-vote decision.
2. If `use_feedback=True`, calls `recommend_decision_from_feedback`.
3. If feedback recommends a different label, overrides `decision`, appends feedback reason, sets `explanation_source = "rag_feedback"`, boosts confidence by +0.05 (capped at 0.93).

**Finalisation:**
- Constructs a business-readable explanation string from the primary scenario facts.
- Measures latency.
- Returns a fully populated `DecisionResponse`.

---

## src/feedback.py

**Purpose:** Planner correction storage, TF-IDF retrieval, and self-healing decision adjustment. Corrections are persisted in SQLite and retrieved using cosine similarity over TF-IDF vectors.

### Functions

#### `init_feedback_store() -> None`
Creates the `feedback` SQLite table if it does not exist, and adds any missing optional columns (`stock_code`, `conflict_type`, `retrieval_method`) using `ALTER TABLE`. Safe to call multiple times — uses `CREATE TABLE IF NOT EXISTS` and checks `PRAGMA table_info` before altering.

**Schema columns:** `feedback_id`, `created_at`, `query`, `retrieved_ids`, `system_decision`, `correct_decision`, `feedback`, `latency_ms`, `cost_usd`, `stock_code`, `conflict_type`, `retrieval_method`.

---

#### `record_feedback(query, retrieved_ids, system_decision, correct_decision, feedback, latency_ms, cost_usd, stock_code, conflict_type, retrieval_method) -> None`
Inserts one planner correction into the SQLite feedback store. Calls `init_feedback_store` first to ensure the table exists. Timestamps each record with the current UTC ISO timestamp. `retrieved_ids` is stored as a comma-separated string.

---

#### `load_feedback() -> pd.DataFrame`
Loads all feedback records from SQLite ordered by `feedback_id`. Calls `init_feedback_store` to guarantee the table exists before querying.

---

#### `clear_feedback() -> None`
Deletes all rows from the `feedback` table without dropping the table. Used before self-healing evaluation to establish a clean baseline.

---

#### `feedback_to_document(row) -> str`
Converts a feedback record (Series or dict) to a plain-text document for TF-IDF indexing. Includes feedback ID, query, stock code, conflict type, retrieved scenario IDs, the system decision, the correct decision, and the planner's explanation.

---

#### `retrieve_feedback_memories(query, stock_code, top_k) -> tuple[DataFrame, list[str], list[float]]`
Retrieves the most relevant feedback corrections for a query using TF-IDF cosine similarity.

Steps:
1. Loads all feedback via `load_feedback`. Returns empty structures if none exist.
2. Converts all records to documents with `feedback_to_document`.
3. Fits a bigram TF-IDF vectoriser over the document corpus.
4. Transforms the query (augmented with the stock code) and computes cosine similarities.
5. Applies a **+0.35 stock-code boost** for records matching the query SKU.
6. Returns the top-k records by score, with their documents and scores.

Used by `retrieve_with_rag` for score boosting and by `generate_decision` to build LLM context.

---

#### `recommend_decision_from_feedback(query, stock_code, conflict_type, current_decision, min_score) -> tuple`
Checks whether stored corrections should override the current case-based decision (Path B self-healing).

Steps:
1. Calls `retrieve_feedback_memories` for up to 5 candidates.
2. Filters to corrections with similarity ≥ `min_score` (default 0.12).
3. Narrows to corrections with the same `conflict_type` if any exist.
4. Among remaining records, filters to those where `system_decision == current_decision`.
5. Takes the mode of `correct_decision` as the recommended label.
6. Validates the label against `DecisionLabel` enum values.
7. Returns `(recommended_label, reason_string, candidate_context_documents)` or `(None, reason, contexts)` if no valid correction is found.

---

## src/evaluation.py

**Purpose:** Standard evaluation runner. Iterates over a scenario sample, calls `generate_decision` for each, and reports aggregate accuracy, retrieval, feedback, latency, and cost metrics.

### Functions

#### `main(limit, use_rag, use_feedback, use_llm, llm_provider, llm_model) -> None`
Loads up to `limit` scenarios and evaluates each one:

1. Constructs a `DecisionRequest` with query `"Should I reorder {description}?"` and the scenario's stock code.
2. Calls `generate_decision`.
3. Records whether the system decision matches `expected_decision`, plus retrieval hit (whether the scenario's own ID appears in `retrieved_ids`), feedback usage, latency, and cost.
4. Prints a summary table (mean and max) for `is_correct`, `retrieval_hit`, `feedback_used`, `latency_ms`, `cost_usd`.

**CLI usage:**
```
python3 -m src.evaluation --limit 100
python3 -m src.evaluation --limit 20 --use-llm --llm-provider ollama --llm-model llama3.1:8b
```

CLI arguments: `--limit`, `--no-rag`, `--no-feedback`, `--use-llm`, `--llm-provider`, `--llm-model`.

---

## src/self_healing_evaluation.py

**Purpose:** Before/after demonstration of feedback-driven accuracy improvement. Deliberately introduces known errors, stores corrections, then measures how much the system learns.

### Module-level constant

#### `ERROR_PRONE_BASELINE`
`dict[str, str]` — Mapping from conflict type to a deliberately wrong decision label used to simulate a biased baseline system:
- `"supplier_uncertainty"` → `"moderate_reorder"` (correct: `"investigate"`)
- `"demand_supply_conflict"` → `"reorder_now"` (correct: `"moderate_reorder"`)
- `"overstock_risk"` → `"hold"` (correct: `"reduce_inventory"`)

### Functions

#### `baseline_decision(conflict_type, expected_decision) -> str`
Returns the deliberately wrong decision for conflict types in `ERROR_PRONE_BASELINE`, or the correct decision for all others. Used to simulate baseline errors during the training phase.

---

#### `run_self_healing_demo(train_size, test_size, clear_existing) -> None`
Full before/after self-healing evaluation.

**Phase 1 — Training:**
For each training scenario where `baseline_decision` differs from `expected_decision`, calls `record_feedback` to store the correction in SQLite.

**Phase 2 — Testing:**
For each test scenario:
- **Before:** compares `baseline_decision` to expected.
- **After:** looks up the learned correction in `_learn_conflict_corrections(train)` and applies it if one exists.

Computes and prints a one-row summary DataFrame with:
`train_size`, `test_size`, `accuracy_before_feedback`, `accuracy_after_feedback`, `improvement_rate`, `learned_corrections`.

**CLI usage:**
```
python3 -m src.self_healing_evaluation --train-size 80 --test-size 120
```

---

#### `_learn_conflict_corrections(train) -> dict[tuple[str, str], str]` *(private)*
Builds a correction map from training scenarios. For each `(conflict_type, baseline_decision)` pair where the baseline is wrong, collects all expected decisions and takes the mode. Returns a dict mapping `(conflict_type, wrong_decision)` to the learned correct decision.

---

## src/api.py

**Purpose:** FastAPI application exposing the decision engine as an HTTP endpoint. Single file, single route.

### Application

`app = FastAPI(title="Self-Healing Supply Chain RAG")`

### Routes

#### `POST /decision` → `DecisionResponse`
Accepts a `DecisionRequest` body and returns a `DecisionResponse`. Directly delegates to `generate_decision(request)`. All request validation is handled by Pydantic; all decision logic is in `decision.py`.

---

## src/data/storage.py

**Purpose:** Utilities for saving and loading processed data files in Parquet or CSV format. All processed files live under `PROCESSED_DIR`. Provides format normalisation and automatic format-fallback on load.

### Constant

`SUPPORTED_FORMATS = {"parquet", "csv"}`

### Functions

#### `normalize_format(file_format) -> str`
Normalises a format string to a clean lowercase extension without a leading dot. Falls back to `DEFAULT_DATA_FORMAT` when `None` is passed. Raises `ValueError` for unsupported formats.

---

#### `processed_path(name, file_format) -> Path`
Returns the expected file path for a processed dataset. Strips any existing extension from `name` using `Path.stem` before appending the normalised format extension. Example: `processed_path("scenarios")` → `data/processed/scenarios.parquet`.

---

#### `save_processed(df, name, file_format) -> Path`
Saves a DataFrame to `PROCESSED_DIR` in the requested format. Creates parent directories if needed. Delegates to `df.to_parquet` or `df.to_csv` based on resolved extension. Returns the path written.

---

#### `load_processed(name, file_format) -> pd.DataFrame`
Loads a processed dataset. If the preferred format file does not exist, calls `_find_existing_processed_file` to try alternative formats. Raises `FileNotFoundError` with a list of available files if none exist. Delegates reading to `load_table`.

---

#### `load_table(path) -> pd.DataFrame`
Loads a Parquet or CSV file from any path using `pd.read_parquet` or `pd.read_csv`. Raises `ValueError` for unsupported extensions.

---

#### `list_processed_files() -> list[str]`
Returns a sorted list of all processed file names (not paths) present on disk across all supported formats.

---

#### `_find_existing_processed_file(name) -> Optional[Path]` *(private)*
Searches for an existing file for the given name stem across supported formats in priority order (`DEFAULT_DATA_FORMAT` first, then `"parquet"`, then `"csv"`). Returns the first match, or `None`.

---

## src/data/prepare.py

**Purpose:** Data preparation pipeline. Reads `Inventory_Dataset.xlsx`, cleans it, and produces `transactions.parquet` and `product_daily.parquet`.

### Functions

#### `load_transactions() -> pd.DataFrame`
Reads `Inventory_Dataset.xlsx` and cleans the raw transaction data:
- Drops rows with missing `Description`.
- Converts `InvoiceNo` and `StockCode` to strings.
- Strips whitespace from `Description`.
- Computes `Revenue = Quantity * UnitPrice`.
- Parses `InvoiceDate` to datetime and extracts `InvoiceDay` as a date.

Returns the cleaned transactions DataFrame.

---

#### `build_product_daily(df) -> pd.DataFrame`
Aggregates positive-quantity transactions (returns are excluded) into daily product sales summaries. Groups by `StockCode`, `Description`, and `InvoiceDay`, summing `Quantity` as `units_sold` and `Revenue` as `revenue`. Sorts by SKU and day.

---

#### `main(file_format) -> None`
Runs the full pipeline: calls `load_transactions` and `build_product_daily`, saves both DataFrames via `save_processed`, and prints a row-count summary.

**CLI usage:** `python3 -m src.data.prepare --format parquet`

---

## src/data/generate_scenarios.py

**Purpose:** Synthetic supply chain scenario generator. Samples products from the daily demand summary, randomises supply chain signals, and applies rule-based labelling to create the case library used by ChromaDB.

### Functions

#### `label_scenario(demand, inventory, supplier) -> tuple[str, DecisionLabel, str]`
Rule-based labelling function. Applies rules in priority order to assign a conflict type, decision label, and reason string to a scenario:

| Priority | Condition | Conflict Type | Decision |
|---|---|---|---|
| 1 | `supplier` is `UNAVAILABLE` or `UNKNOWN` | `supplier_uncertainty` | `INVESTIGATE` |
| 2 | High demand + low inventory + `DELAYED` supplier | `demand_supply_conflict` | `MODERATE_REORDER` |
| 3 | High demand + low inventory | `shortage_risk` | `REORDER_NOW` |
| 4 | Low demand + high inventory | `overstock_risk` | `REDUCE_INVENTORY` |
| 5 | High demand + high inventory | `mixed_signal` | `HOLD` |
| 6 | Otherwise | `balanced` | `HOLD` |

Thresholds: demand_high ≥ 30, demand_low ≤ 5, inventory_low < demand × 1.2, inventory_high > demand × 6.

---

#### `main(sample_size, file_format) -> None`
Generates synthetic scenarios:
1. Loads `product_daily`, groups by `StockCode` to get average daily demand.
2. Filters to products with positive average demand, sorts by demand descending, takes top 1000.
3. Randomly samples up to `sample_size` products (with `random_state=42`).
4. For each product: randomises demand (±50–250% of average), inventory (20–800% of demand), supplier status, and lead time (1–21 days).
5. Calls `label_scenario` and assigns a sequential `scenario_id` (`SCN-NNNN`).
6. Saves the resulting DataFrame via `save_processed`.

**CLI usage:** `python3 -m src.data.generate_scenarios --sample-size 400 --format parquet`

---

## src/data/build_rag_index.py

**Purpose:** CLI script to build the ChromaDB index from the processed scenarios file.

### Functions

#### `main() -> None`
Parses `--format` argument, loads the scenarios file via `load_processed`, and calls `build_rag_index` from `src.rag`. Prints the document count and ChromaDB path on completion.

**CLI usage:** `python3 -m src.data.build_rag_index`

---

## src/data/add_feedback.py

**Purpose:** CLI script to manually insert a single planner correction into the feedback store. Intended for real-world correction entry during planner review sessions.

### Functions

#### `main() -> None`
Parses the following required CLI arguments and calls `record_feedback`:
- `--query` — the original decision query
- `--retrieved-ids` — comma-separated scenario IDs
- `--system-decision` — the label the system produced
- `--correct-decision` — the correct label according to the planner
- `--feedback` — plain-English explanation of the correction
- `--stock-code` *(optional)*
- `--conflict-type` *(optional)*
- `--retrieval-method` *(optional, default `"manual"`)*

**CLI usage:**
```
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

## src/data/seed_feedback.py

**Purpose:** CLI script to bulk-seed simulated planner corrections for testing and evaluation. Covers the three conflict types where the baseline commonly errs.

### Functions

#### `main() -> None`
Parses `--limit` (default 40) and `--clear` arguments. Optionally clears existing feedback. For each scenario in the sample:

- `supplier_uncertainty` → seeds correction from `moderate_reorder` to expected decision
- `demand_supply_conflict` → seeds correction from `reorder_now` to expected decision
- `overstock_risk` → seeds correction from `hold` to expected decision
- Other conflict types → skipped

Prints the count of feedback memories seeded.

**CLI usage:** `python3 -m src.data.seed_feedback --limit 80 --clear`

---

## src/data/convert_format.py

**Purpose:** CLI script to convert processed data files between Parquet and CSV formats.

### Functions

#### `convert_processed_file(name, output_format) -> None`
Loads a processed file in its current format (using `load_processed` auto-detection) and saves it in the target format via `save_processed`. Prints the row count and output path.

---

#### `main() -> None`
Parses a list of file name stems (default: `["transactions", "product_daily", "scenarios"]`) and a required `--format` argument, then calls `convert_processed_file` for each.

**CLI usage:**
```
python3 -m src.data.convert_format --format csv
python3 -m src.data.convert_format scenarios --format csv
```

---

## src/data/view_parquet.py

**Purpose:** CLI script to preview a processed Parquet or CSV file in the terminal.

### Functions

#### `view_data_file(path, rows) -> pd.DataFrame`
Loads a processed file by path (relative paths are resolved against `PROCESSED_DIR`). Prints the file path, shape (rows × columns), column names with dtypes, and the first `rows` rows. Raises `FileNotFoundError` with available files if the path does not exist.

---

#### `view_parquet(path, rows) -> pd.DataFrame`
Alias for `view_data_file` retained for backwards compatibility.

---

#### `main() -> None`
Parses `file` (positional) and `--rows` (default 10) arguments, then calls `view_data_file`.

**CLI usage:**
```
python3 -m src.data.view_parquet scenarios.parquet --rows 10
python3 -m src.data.view_parquet scenarios.csv --rows 5
```

---

## app/streamlit_app.py

**Purpose:** Browser-based user interface for the decision system. Single-page Streamlit app where a planner can enter a query and receive a structured recommendation.

### UI Inputs

| Widget | Default | Description |
|---|---|---|
| Text input — query | `"Should I reorder this product?"` | Free-text decision question. |
| Text input — stock code | `""` | Optional SKU to focus retrieval. |
| Toggle — Use RAG retrieval | `True` | Enables ChromaDB semantic retrieval. |
| Toggle — Use feedback memory | `True` | Applies stored planner corrections. |
| Toggle — Use LLM explanation | `True` | Path A LLM decision (default). Falls back to Path B if no provider set. |
| Selectbox — LLM provider | `"none"` | `"none"`, `"ollama"`, or `"openai"`. |
| Text input — LLM model | `"llama3.1:8b"` / `"gpt-4.1-nano"` | Model name for the selected provider. |

### Behaviour

On clicking **Generate recommendation**:
1. Constructs a `DecisionRequest` from the UI inputs.
2. Calls `generate_decision(request)`.
3. On `FileNotFoundError` (scenarios not generated yet): displays an error message.
4. On success: displays metrics (decision, confidence, latency, estimated cost), the explanation paragraph, and captions for retrieval method, feedback usage, self-healing action, explanation source, and LLM details.
5. Expanders show the full retrieved RAG context and feedback memory context.

**Run command:**
```
python3 -m streamlit run app/streamlit_app.py --server.port 8501 --server.fileWatcherType poll
```
