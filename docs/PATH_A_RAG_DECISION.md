# Path A — True RAG Decision (LLM Decision Path)

## What It Is

Path A is the **default and primary decision mode** of the system. It is true Retrieval-Augmented Generation in the full sense of the term:

1. **Retrieval** — ChromaDB retrieves the most similar historical supply chain scenarios for the planner's query.
2. **Augmented** — Retrieved cases and past planner feedback corrections are assembled into a structured prompt.
3. **Generation** — An LLM reads all of that context and **generates the decision**, reasoning across conflicting signals such as high demand, low inventory, and supplier delay.

The key distinction from Path B is that the LLM **makes the decision itself** by reading the evidence. It does not simply narrate a decision made elsewhere.

---

## When Path A Fires

Path A runs when **both** conditions are met:

```
request.use_llm == True       (default — True in DecisionRequest)
AND
request.llm_provider is set   (e.g. "ollama" or "openai")
```

Without a configured provider, the system automatically falls back to Path B. Path A never blocks — it degrades gracefully.

---

## Step-by-Step Flow

```
1. Planner submits a query
         │
         ▼
2. ChromaDB retrieves top-k similar scenarios
   (sentence-transformer embeddings, cosine similarity)
         │
         ▼
3. SQLite retrieves relevant past feedback corrections
   (TF-IDF similarity on stock code + conflict type + description)
         │
         ▼
4. build_decision_reasoning_prompt() assembles:
   - user query
   - top-k retrieved scenario cases (all signals + decision labels)
   - feedback corrections (what planners fixed in similar past situations)
   - valid label list and conflict type list
         │
         ▼
5. generate_llm_explanation() sends the prompt to the LLM
   (Ollama local or OpenAI API)
         │
         ▼
6. parse_llm_decision() extracts four structured fields:
   DECISION | CONFLICT_TYPE | CONFIDENCE | REASON
         │
         ├── parse succeeds
         │       ▼
         │   DecisionResponse built
         │   explanation_source = "llm_decision"
         │
         └── parse fails or LLM call throws
                 ▼
             Falls through to Path B automatically
```

---

## What the LLM Receives — Full Prompt Structure

The prompt is built by `build_decision_reasoning_prompt()` in [src/llm.py](../src/llm.py). It contains four sections:

### Section 1 — User query
```
User query:
Should I reorder CREAM CUPID HEARTS COAT HANGER?
```

### Section 2 — Retrieved scenario cases
Each retrieved case carries the full set of supply chain signals and its known correct decision label:

```
Case 1: SCN-0042 | SKU 23166 | CREAM CUPID HEARTS COAT HANGER
  Forecast demand: 38 units | Inventory: 40 units
  Supplier status: delayed | Lead time: 8 days
  Conflict type: demand_supply_conflict | Decision label: moderate_reorder
  Retrieval score: 0.74

Case 2: SCN-0118 | SKU 18901 | REGENCY CAKESTAND 3 TIER
  Forecast demand: 50 units | Inventory: 45 units
  Supplier status: delayed | Lead time: 11 days
  Conflict type: demand_supply_conflict | Decision label: moderate_reorder
  Retrieval score: 0.63

Case 3: SCN-0207 | SKU 22086 | JUMBO BAG RED RETROSPOT
  Forecast demand: 42 units | Inventory: 35 units
  Supplier status: normal | Lead time: 5 days
  Conflict type: shortage_risk | Decision label: reorder_now
  Retrieval score: 0.55
```

### Section 3 — Past feedback corrections
Planner corrections from similar past decisions:

```
Past planner feedback corrections:
- Correction: reorder_now → moderate_reorder for demand_supply_conflict.
  Product: CREAM CUPID HEARTS COAT HANGER. Reason: supplier was delayed;
  aggressive reorder risked the order arriving late.
```

If no corrections exist for this query, this section reads: `No past corrections available.`

### Section 4 — Instruction and output format
```
Your task:
- Read each retrieved case and its decision label carefully.
- Consider demand, inventory, supplier status, lead time, and conflict type signals.
- Use past feedback corrections to avoid repeating known mistakes.
- Choose the decision label that best fits this specific situation.

Valid decision labels: reorder_now, moderate_reorder, hold, reduce_inventory, investigate
Valid conflict types: shortage_risk, demand_supply_conflict, overstock_risk,
                     supplier_uncertainty, mixed_signal, balanced

Respond in EXACTLY this format with no other text:

DECISION: <label>
CONFLICT_TYPE: <conflict>
CONFIDENCE: <number between 0.55 and 0.95>
REASON: <2-3 sentences referencing the retrieved cases and any feedback corrections>
```

---

## What the LLM Returns — Expected Output

```
DECISION: moderate_reorder
CONFLICT_TYPE: demand_supply_conflict
CONFIDENCE: 0.81
REASON: Two of three retrieved cases with delayed suppliers recommend
moderate_reorder. Aggressive reordering is risky when lead time is 8 days
and the supplier is already delayed — consistent with past feedback correction
for this SKU pattern.
```

---

## Parsing the LLM Output

`parse_llm_decision()` in [src/llm.py](../src/llm.py) uses regex to extract the four fields:

| Field | Regex pattern | Fallback on failure |
|---|---|---|
| `DECISION` | `r"DECISION:\s*([a-z_]+)"` | Returns `None` → Path B |
| `CONFLICT_TYPE` | `r"CONFLICT_TYPE:\s*([a-z_]+)"` | Defaults to `"mixed_signal"` |
| `CONFIDENCE` | `r"CONFIDENCE:\s*([0-9.]+)"` | Returns `None` → Path B |
| `REASON` | `r"REASON:\s*(.+)"` (dotall) | Returns `None` → Path B |

- If `DECISION` is not in the valid label list → returns `None` → Path B fires.
- `CONFIDENCE` is clamped to [0.55, 0.95] to prevent over- or under-confident outputs.
- If any required field is missing → returns `None` → Path B fires automatically.

---

## How Feedback Is Used in Path A

In Path A, feedback does not override the decision — the LLM **incorporates** it directly into its reasoning.

```
Feedback retrieval flow:

1. retrieve_feedback_memories() queries SQLite for stored planner corrections
   - Searches by stock_code (exact match → +0.35 score boost)
   - Searches by TF-IDF similarity on query text
   - Returns top-3 feedback documents as plain-text strings

2. Feedback strings are injected into the LLM prompt
   (Section 3 of the prompt above)

3. The LLM reads them alongside the retrieved cases and reasons:
   "Past feedback shows planners corrected reorder_now → moderate_reorder
    in this conflict pattern. I will apply that lesson here."

4. The LLM decision already reflects the correction — no separate override step.
```

When feedback is used, `feedback_used = True` and `self_healing_action = "feedback_informed_llm_decision"` in the response.

---

## Output Fields Set by Path A

| Field | Value |
|---|---|
| `decision` | LLM-generated label (e.g. `moderate_reorder`) |
| `confidence` | LLM-generated float, clamped [0.55, 0.95] |
| `conflict_type` | LLM-generated conflict type |
| `explanation` | Business narrative built from primary scenario facts + LLM reason |
| `explanation_source` | `"llm_decision"` |
| `feedback_used` | `True` if feedback was passed to the LLM |
| `self_healing_action` | `"feedback_informed_llm_decision"` or `"none"` |
| `llm_provider` | `"ollama"` or `"openai"` |
| `llm_model` | e.g. `"llama3.1:8b"` or `"gpt-4.1-nano"` |
| `estimated_cost_usd` | $0.00 for Ollama; token-based for OpenAI |

---

## LLM Provider Configuration

Path A supports two providers:

### Ollama (recommended — free, local)

```bash
# Install Ollama and pull a model
ollama pull llama3.1:8b

# Run via evaluation script
python3 -m src.evaluation --limit 100 --llm-provider ollama --llm-model llama3.1:8b

# Run via API
curl -X POST http://localhost:8000/decide \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Should I reorder CREAM CUPID HEARTS COAT HANGER?",
    "stock_code": "23166",
    "use_llm": true,
    "llm_provider": "ollama",
    "llm_model": "llama3.1:8b"
  }'
```

Ollama runs locally with no API key and no token cost. Temperature is set to 0.2 for consistent outputs.

### OpenAI (optional — paid)

```bash
# Set API key in environment
export OPENAI_API_KEY=sk-...

# Run via API
curl -X POST http://localhost:8000/decide \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Should I reorder CREAM CUPID HEARTS COAT HANGER?",
    "stock_code": "23166",
    "use_llm": true,
    "llm_provider": "openai",
    "llm_model": "gpt-4.1-nano"
  }'
```

---

## Worked Example — End-to-End

**Scenario:** SKU 23166, CREAM CUPID HEARTS COAT HANGER

| Signal | Value |
|---|---|
| Forecast demand | 38 units |
| Inventory level | 40 units (only 5% buffer above demand) |
| Supplier status | delayed |
| Lead time | 8 days |

**Step 1 — ChromaDB retrieves 3 similar cases:**

| Rank | Scenario | Key signals | Known decision | Score |
|---|---|---|---|---|
| 1 | SCN-0042 | demand=38, inv=40, supplier=delayed | moderate_reorder | 0.74 |
| 2 | SCN-0118 | demand=50, inv=45, supplier=delayed | moderate_reorder | 0.63 |
| 3 | SCN-0207 | demand=42, inv=35, supplier=normal | reorder_now | 0.55 |

**Step 2 — SQLite returns one feedback correction:**

```
Past correction: reorder_now → moderate_reorder for demand_supply_conflict.
Product matched: CREAM CUPID HEARTS COAT HANGER. Planner note: supplier was
delayed; aggressive reorder risked arriving late.
```

**Step 3 — LLM receives the full prompt and reasons:**

```
LLM reasoning:
- Two of three retrieved cases (SCN-0042, SCN-0118) have delayed suppliers
  and both chose moderate_reorder.
- Past feedback explicitly corrected reorder_now → moderate_reorder for
  this exact conflict pattern.
- Inventory is tight (40 units against 38 demand), but supplier delay
  makes aggressive replenishment risky.
→ Decision: moderate_reorder
```

**Step 4 — LLM output:**

```
DECISION: moderate_reorder
CONFLICT_TYPE: demand_supply_conflict
CONFIDENCE: 0.81
REASON: Two of three retrieved cases with delayed suppliers chose moderate_reorder.
Past feedback corrections confirm that aggressive reordering is risky when lead
time is 8 days and the supplier is already delayed.
```

**Step 5 — Final response to planner:**

```
Decision:         moderate_reorder
Confidence:       0.81
Conflict:         demand_supply_conflict
Source:           llm_decision
Feedback used:    True

Explanation:
For SKU 23166 (CREAM CUPID HEARTS COAT HANGER), forecast demand is 38 units
and inventory is 40 units. Supplier status is delayed with 8 days lead time.
Recommendation: moderate_reorder. Two of three retrieved cases with delayed
suppliers chose moderate_reorder. Past feedback confirms that aggressive
reordering is risky with this conflict pattern.
```

---

## Cost and Latency

| Provider | Token cost | Latency (typical) | GPU required |
|---|---|---|---|
| Ollama (llama3.1:8b, CPU) | $0.00 | 8–25 seconds | No |
| Ollama (llama3.1:8b, GPU) | $0.00 | 1–5 seconds | Optional |
| OpenAI (gpt-4.1-nano) | ~$0.0003 per call | 1–3 seconds | No |

Cost per OpenAI call is estimated from the prompt (~600 tokens) and completion (~100 tokens) at the `gpt-4.1-nano` pricing rate stored in `src/config.py`.

---

## Evaluation — How to Test Path A

```bash
# Run evaluation with Ollama (Path A — true RAG)
python3 -m src.evaluation --limit 100 --llm-provider ollama --llm-model llama3.1:8b

# Compare to Path B baseline (no LLM)
python3 -m src.evaluation --limit 100 --no-llm
```

The evaluation records `explanation_source` per row, so you can isolate Path A results (where `explanation_source == "llm_decision"`) from Path B fallback results.

---

## Why Path A Is True RAG

Traditional RAG systems retrieve context and pass it to an LLM which **generates** the answer. Path A follows this definition exactly:

| RAG component | Path A implementation |
|---|---|
| **Retrieval** | ChromaDB queries sentence-transformer vector index; returns top-k similar scenarios |
| **Augmented context** | Retrieved scenario documents + SQLite feedback corrections |
| **Generation** | LLM reads all context and generates DECISION, CONFLICT_TYPE, CONFIDENCE, REASON |

Path B (case-based voting) performs retrieval but not generation — it is better described as Case-Based Reasoning. Path A is the architecturally correct RAG implementation.

---

## File References

| File | Role in Path A |
|---|---|
| [src/decision.py](../src/decision.py) | `generate_decision()` — orchestrates Path A flow |
| [src/rag.py](../src/rag.py) | `retrieve_with_rag()` — ChromaDB retrieval step |
| [src/llm.py](../src/llm.py) | `build_decision_reasoning_prompt()`, `generate_llm_explanation()`, `parse_llm_decision()` |
| [src/feedback.py](../src/feedback.py) | `retrieve_feedback_memories()` — feedback context for LLM prompt |
| [src/schema.py](../src/schema.py) | `DecisionRequest` (`use_llm=True` default), `DecisionResponse` |
| [src/config.py](../src/config.py) | `DEFAULT_LLM_PROVIDER`, `DEFAULT_LLM_MODEL`, `LLM_PRICING` |
