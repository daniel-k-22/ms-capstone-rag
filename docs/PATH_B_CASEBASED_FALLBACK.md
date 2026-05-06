# Path B — Case-Based Fallback Decision

## What It Is

Path B is the **automatic fallback** decision mode. It activates when Path A (true RAG with LLM) cannot run — either because no LLM provider is configured or because the LLM call fails. It can also be forced explicitly for comparison in evaluation runs.

Path B is **not** true Retrieval-Augmented Generation. It performs retrieval (ChromaDB), but instead of passing the retrieved evidence to an LLM for generation, it applies **weighted voting** over the decision labels of the retrieved cases. The most common label, weighted by retrieval similarity score and rank, becomes the system decision.

Path B is better described as **Case-Based Reasoning** — it identifies the majority decision among the most similar past cases and applies it to the new query.

---

## When Path B Fires

Path B runs in two situations:

**Automatically (fallback):**
```
Path A was attempted but:
  - no LLM provider is configured (llm_provider is None or "none")
  - LLM call threw an exception
  - LLM output could not be parsed
```

**Explicitly (for evaluation/comparison):**
```
request.use_llm == False
```
This can be set via the `--no-llm` flag in the evaluation script, or directly in the `DecisionRequest`. Used when you want to measure Path B accuracy in isolation as a baseline.

---

## Step-by-Step Flow

```
1. ChromaDB retrieves top-k similar scenarios
   (sentence-transformer embeddings, cosine similarity)
         │
         ▼
2. decide_from_retrieved_cases() performs weighted voting:
   - For each retrieved case:
       weight = retrieval_score + (1 / rank)
   - Aggregate weights per decision label
   - Aggregate weights per conflict type
   - Select the label and conflict with the highest total weight
   - Confidence = winning_weight / total_weight, clamped [0.55, 0.94]
         │
         ▼
3. (if use_feedback=True) recommend_decision_from_feedback() checks SQLite:
   - Retrieves similar past corrections via TF-IDF
   - Filters to corrections above similarity threshold (≥ 0.12)
   - Narrows to same conflict type if possible
   - Finds corrections where system_decision matches current decision
   - Returns the most common correct_decision as override
         │
         ├── Override found and differs from voted decision
         │       ▼
         │   decision = feedback override label
         │   confidence += 0.05 (capped at 0.93)
         │   explanation_source = "rag_feedback"
         │   self_healing_action = feedback reason string
         │
         └── No override (or no relevant correction found)
                 ▼
             decision = voted label
             explanation_source = "rag"
         │
         ▼
4. DecisionResponse built and returned
```

---

## Weighted Voting — The Core Logic

`decide_from_retrieved_cases()` in [src/decision.py](../src/decision.py) assigns each retrieved case a weight that combines how similar it is and how highly it was ranked:

```
For each retrieved case (rank 1, 2, 3, ...):
    weight = retrieval_score + (1 / rank)
```

The rank-based component (`1/rank`) gives extra weight to the top result even when similarity scores are close. All weights for the same decision label are summed, and the label with the highest total wins.

### Example with 3 retrieved cases

| Rank | Scenario | Decision label | Retrieval score | Weight |
|---|---|---|---|---|
| 1 | SCN-0042 | moderate_reorder | 0.74 | 0.74 + 1.00 = **1.74** |
| 2 | SCN-0118 | moderate_reorder | 0.63 | 0.63 + 0.50 = **1.13** |
| 3 | SCN-0207 | reorder_now | 0.55 | 0.55 + 0.33 = **0.88** |

**Label totals:**
```
moderate_reorder: 1.74 + 1.13 = 2.87  ← winner
reorder_now:      0.88
```

**Confidence calculation:**
```
total_weight = 2.87 + 0.88 = 3.75
confidence   = 2.87 / 3.75 = 0.765
clamped      = 0.77   (already in [0.55, 0.94])
```

**Conflict type voting** follows the same weighted logic — the conflict type with the highest total weight is assigned to the response.

---

## Feedback Override — Self-Healing in Path B

In Path B, feedback does **not** go to an LLM. Instead, stored corrections can **override** the voted decision through `recommend_decision_from_feedback()` in [src/feedback.py](../src/feedback.py).

### How the override works

```
1. Load all feedback records from SQLite.

2. Convert each record to a plain-text document:
   "Feedback memory 12. Query: Should I reorder X?
    Stock code: 23166. Conflict type: demand_supply_conflict.
    System decision was reorder_now. Correct decision is moderate_reorder.
    Planner feedback: supplier was delayed; aggressive order was risky."

3. TF-IDF vectorize all documents.
   Query = "{query} SKU {stock_code}"

4. Compute cosine similarity between query vector and all documents.

5. Stock code boost: if the feedback record matches the current stock_code,
   its similarity score receives a +0.35 bonus.
   → This prioritises corrections for the exact same product.

6. Filter: keep only records with similarity ≥ 0.12 (minimum threshold).

7. Narrow: if any filtered records share the same conflict type as the
   current query, restrict to those only.

8. Find records where system_decision == current voted decision.
   (Only corrections relevant to what the system just decided matter.)

9. Take the most common correct_decision (mode) among those records.

10. If the override label differs from the voted decision:
    - Replace decision with override label
    - Add +0.05 to confidence (capped at 0.93)
    - Set explanation_source = "rag_feedback"
    - Set self_healing_action = "feedback_override: N correction(s) changed
      {old} to {new}."
```

### Self-healing example

**Voted decision:** `reorder_now` (from weighted case voting)

**Stored corrections found:**
```
Feedback #8:  reorder_now → moderate_reorder  |  demand_supply_conflict  |  score 0.44
Feedback #23: reorder_now → moderate_reorder  |  demand_supply_conflict  |  score 0.38
Feedback #31: reorder_now → hold              |  balanced                |  score 0.15
```

**After filtering (score ≥ 0.12, same conflict type `demand_supply_conflict`):**
```
Feedback #8  and #23 qualify
Mode correct_decision = moderate_reorder
```

**Override fires:**
```
decision  = moderate_reorder   (was reorder_now)
confidence = 0.77 + 0.05 = 0.82 (capped at 0.93)
explanation_source = "rag_feedback"
self_healing_action = "feedback_override: 2 similar correction(s) changed
                       reorder_now to moderate_reorder."
```

---

## Output Fields Set by Path B

| Field | No override | With feedback override |
|---|---|---|
| `decision` | Weighted vote winner | Feedback correction label |
| `confidence` | Vote share, clamped [0.55, 0.94] | +0.05 boost, capped at 0.93 |
| `conflict_type` | Weighted vote winner | Same (voting result) |
| `explanation_source` | `"rag"` | `"rag_feedback"` |
| `feedback_used` | `False` | `True` |
| `self_healing_action` | `"none"` | `"feedback_override: N correction(s) changed X to Y."` |
| `llm_provider` | `"none"` | `"none"` |
| `estimated_cost_usd` | `0.00` | `0.00` |

---

## Why Path B Always Runs (Safety Guarantee)

Path B is the unconditional safety net. The `generate_decision()` function in [src/decision.py](../src/decision.py) guarantees a decision is always returned:

```python
decision: Optional[DecisionLabel] = None

# --- Path A ---
if request.use_llm and (request.llm_provider or "none").lower() != "none":
    try:
        ...
        decision = DecisionLabel(parsed["decision"])  # succeeds → Path A done
    except Exception:
        pass  # any failure → decision stays None → Path B fires

# --- Path B ---
if decision is None:   # catches: no provider, use_llm=False, LLM error, parse error
    decision, conflict, reason, confidence = decide_from_retrieved_cases(retrieved)
```

`decision` is guaranteed to be non-None after Path B — `decide_from_retrieved_cases()` always returns a valid label as long as at least one scenario was retrieved.

---

## Worked Example — End-to-End

**Scenario:** SKU 23166, CREAM CUPID HEARTS COAT HANGER, no LLM provider configured.

**Retrieved cases (ChromaDB):**

| Rank | Scenario | Decision | Score |
|---|---|---|---|
| 1 | SCN-0042 | moderate_reorder | 0.74 |
| 2 | SCN-0118 | moderate_reorder | 0.63 |
| 3 | SCN-0207 | reorder_now | 0.55 |

**Weighted vote:**
```
moderate_reorder:  1.74 + 1.13 = 2.87  ← winner
reorder_now:       0.88
confidence = 2.87 / 3.75 = 0.77
```

**Feedback check:**
```
2 stored corrections: reorder_now → moderate_reorder (same conflict type)
Score of best match: 0.44 (above threshold 0.12)
But voted decision is already moderate_reorder — no override needed.
```

**Final response:**
```
Decision:         moderate_reorder
Confidence:       0.77
Conflict:         demand_supply_conflict
Source:           rag
Feedback used:    False

Explanation:
For SKU 23166 (CREAM CUPID HEARTS COAT HANGER), forecast demand is 38 units
and inventory is 40 units. Supplier status is delayed with 8 days lead time.
Recommendation: moderate_reorder. RAG case-based decision selected from retrieved
scenario evidence. The strongest retrieved case was SCN-0042 for SKU 23166
with expected decision moderate_reorder and conflict type demand_supply_conflict.
```

---

## Comparison to Path A

| Dimension | Path A (true RAG) | Path B (case-based fallback) |
|---|---|---|
| Decision source | LLM generates the decision | Weighted vote over retrieved labels |
| LLM required | Yes — Ollama or OpenAI | No |
| Feedback use | Passed as LLM prompt context | Overrides voted label directly |
| `explanation_source` | `llm_decision` | `rag` or `rag_feedback` |
| Reasoning | LLM-generated, references retrieved cases | Formula-based — no reasoning text |
| Latency | 1–25 seconds (LLM call) | < 100 ms |
| Cost | $0.00 (Ollama) or ~$0.0003 (OpenAI) | $0.00 always |
| Handles novel conflicts | Yes — LLM can reason across unseen patterns | Limited — relies on retrieved label distribution |

---

## How to Force Path B for Evaluation

```bash
# Explicit Path B — evaluation script
python3 -m src.evaluation --limit 100 --no-llm

# Path B fires automatically when no provider is set
python3 -m src.evaluation --limit 100
# (use_llm=True but llm_provider=None → Path A skipped → Path B runs)
```

Via the API:
```bash
curl -X POST http://localhost:8000/decide \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Should I reorder CREAM CUPID HEARTS COAT HANGER?",
    "stock_code": "23166",
    "use_llm": false
  }'
```

---

## Evaluation Metrics Relevant to Path B

| Metric | What it measures |
|---|---|
| `is_correct` | Voted decision matches `expected_decision` from the labelling rules |
| `retrieval_hit` | The scenario's own ID appears in `retrieved_ids` (a direct retrieval match) |
| `feedback_used` | Whether the feedback override fired |
| `explanation_source` | `"rag"` (no override) or `"rag_feedback"` (override applied) |
| `latency_ms` | Very low — no LLM call |
| `cost_usd` | Always $0.00 |

In the 3-condition evaluation experiment:
- **Condition 1 (Baseline):** `use_rag=False, use_llm=False` — keyword retrieval only, no feedback
- **Condition 2 (RAG only):** `use_rag=True, use_llm=False` — Path B with ChromaDB retrieval
- **Condition 3 (Full RAG):** `use_rag=True, use_llm=True, provider=ollama` — Path A

Condition 2 isolates the value of semantic retrieval over keyword matching. The gap between Condition 2 and Condition 3 shows the value of LLM generation over case voting.

---

## File References

| File | Role in Path B |
|---|---|
| [src/decision.py](../src/decision.py) | `decide_from_retrieved_cases()` — weighted voting; `generate_decision()` — Path B fallback guard |
| [src/rag.py](../src/rag.py) | `retrieve_with_rag()` — ChromaDB retrieval (shared with Path A) |
| [src/feedback.py](../src/feedback.py) | `recommend_decision_from_feedback()` — feedback override logic |
| [src/schema.py](../src/schema.py) | `DecisionRequest` (`use_llm=False` to force Path B), `DecisionResponse` |
| [src/evaluation.py](../src/evaluation.py) | `--no-llm` flag forces Path B; evaluation records `explanation_source` |
