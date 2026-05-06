# How a User Question Works — End-to-End Walkthrough

This document explains exactly what happens from the moment a supply chain planner types a question in the Streamlit UI to the moment a structured decision appears on screen. Every possible path through the system is covered in detail.

---

## Table of Contents

1. The UI — What the Planner Sees
2. What Happens When the Button is Pressed
3. Step 1 — Load the Scenario Library
4. Step 2 — Retrieve Relevant Cases
5. Step 3 — Retrieve Feedback Memories
6. Decision Path Overview
7. Case A — RAG Only (No LLM, No Feedback)
8. Case B — RAG + Feedback (No LLM)
9. Case C — RAG + LLM (No Feedback)
10. Case D — RAG + LLM + Feedback (Full Pipeline)
11. Case E — LLM Fails, Automatic Fallback to Case-Based
12. Case F — RAG Disabled (Keyword Matching)
13. Case G — RAG Disabled, No LLM, No Feedback
14. What Every Field in the Response Means
15. Decision Labels — What Each One Means
16. Conflict Types — What Each One Means
17. Self-Healing — How a Correction Improves Future Decisions
18. Signal Priority Rules
19. How Confidence is Calculated
20. Full Worked Example Across All Paths

---

## 1. The UI — What the Planner Sees

When the planner opens `http://localhost:8501`, the Streamlit page renders the following controls:

```
Decision query        [text input]         default: "Should I reorder this product?"
Stock code            [text input]         default: empty  (optional)
Use RAG retrieval     [toggle]             default: ON
Use feedback memory   [toggle]             default: ON
Use LLM explanation   [toggle]             default: OFF
LLM provider          [dropdown]           options: none / ollama / openai
LLM model             [text input]         default: llama3.1:8b (if ollama) or gpt-4.1-nano
                      [Generate recommendation button]
```

### What each control does

**Decision query** — The natural language question. The system embeds this text and searches the scenario library for similar supply chain situations. Example questions that work well:

```
Should I reorder CREAM CUPID HEARTS COAT HANGER?
Is JUMBO BAG RED RETROSPOT at risk of shortage?
What should I do about SKU 85099B — supplier is delayed.
```

The query can be a full sentence or a short phrase. It does not need a specific format.

**Stock code** — An optional product identifier (e.g., `23166`). If provided, the system biases retrieval toward scenarios that match that SKU. If left blank, retrieval is purely query-text driven.

**Use RAG retrieval** — When ON, ChromaDB performs semantic similarity search using the embedded query vector. When OFF, the system falls back to keyword matching against product description text.

**Use feedback memory** — When ON, the system checks SQLite for past planner corrections relevant to this query. Corrections either inform the LLM prompt or can override the case-based decision.

**Use LLM explanation** — When ON and a provider is selected, the LLM reads the retrieved cases and feedback, then generates the decision with reasoning. When OFF, the system uses weighted voting over retrieved case labels (the case-based fallback).

**LLM provider** — Which LLM to call. `none` means no LLM is used regardless of the toggle. `ollama` uses a locally running Ollama instance at no token cost. `openai` uses the OpenAI API at cost per token.

**LLM model** — The specific model name. `llama3.1:8b` for Ollama. `gpt-4.1-nano` for OpenAI.

---

## 2. What Happens When the Button is Pressed

When the planner clicks **Generate recommendation**, the UI calls `generate_decision(request)` from `src/decision.py`. The function receives a `DecisionRequest` object containing all the settings the planner chose.

The pipeline runs in this sequence:

```
1. Load scenario library from disk (scenarios.parquet)
2. Retrieve top-k relevant scenarios (ChromaDB or keyword)
3. Retrieve top-3 feedback corrections (SQLite, if feedback is ON)
4. Attempt Path A: LLM decision (if use_llm=True and provider != none)
5. If Path A is skipped or fails: run Path B (weighted case voting + feedback override)
6. Build the explanation string
7. Return DecisionResponse to the UI
8. UI renders all fields on screen
```

The timer starts at step 1 and stops when the response is assembled. Latency is reported in milliseconds.

---

## 3. Step 1 — Load the Scenario Library

```python
scenarios = load_scenarios()  # loads data/processed/scenarios.parquet
```

The scenario library is a DataFrame of 400 synthetic supply chain cases, each with:

```
scenario_id        unique identifier (e.g., SCN-0042)
stock_code         product identifier (e.g., 23166)
description        product name (e.g., CREAM CUPID HEARTS COAT HANGER)
forecast_demand    estimated units demanded (e.g., 38)
inventory_level    simulated current stock (e.g., 40)
supplier_status    normal / delayed / unavailable / unknown
lead_time_days     simulated days to receive replenishment (e.g., 8)
conflict_type      shortage_risk / demand_supply_conflict / overstock_risk /
                   supplier_uncertainty / mixed_signal / balanced
expected_decision  reorder_now / moderate_reorder / hold / reduce_inventory / investigate
expected_reason    plain-English justification for that label
```

This library is what ChromaDB has indexed — each scenario was converted to a text document and stored as a 384-dimension vector.

---

## 4. Step 2 — Retrieve Relevant Cases

The system selects one of two retrieval modes based on the `use_rag` setting.

### When RAG is ON (default)

`retrieve_with_rag()` in `src/rag.py`:

1. Embeds the planner's query text into a 384-dimension vector using `sentence-transformers/all-MiniLM-L6-v2`.
2. ChromaDB performs cosine similarity search against all stored scenario vectors.
3. Returns the top-k scenarios (default k=5) ranked by similarity score.
4. If `use_feedback=True`, any scenarios referenced in recent feedback corrections receive a small score boost, so feedback-relevant cases rank higher.

Each returned scenario has a `rag_score` between 0 and 1 indicating how semantically similar it is to the query.

### When RAG is OFF

`retrieve()` in `src/decision.py`:

1. If a stock code was given, returns the first k scenarios matching that stock code.
2. Otherwise, splits the query into words and counts how many match each product description. Sorts by match count, then by forecast demand.

This is purely lexical — no embeddings, no semantic similarity.

---

## 5. Step 3 — Retrieve Feedback Memories

If `use_feedback=True`, the system calls `retrieve_feedback_memories()` from `src/feedback.py`:

```
1. Loads all corrections from data/feedback.sqlite.
2. Converts each correction into a short text document.
3. Runs TF-IDF similarity between the query text and all correction documents.
4. Returns the top-3 most relevant corrections as plain-text strings.
```

These strings describe what the planner corrected in a past similar situation, for example:

```
"System said reorder_now for a delayed-supplier scenario. Planner corrected to
moderate_reorder because aggressive ordering with 8-day lead time delay was risky."
```

If no corrections exist yet, `feedback_contexts` is an empty list and `feedback_used` stays False.

---

## 6. Decision Path Overview

After retrieval, the engine picks one of two decision paths:

```
use_llm=True AND provider != "none"
        │
        ▼
  Path A: LLM Decision
  (LLM reads cases + feedback → generates label, conflict, confidence, reason)
        │
        ├─ parse succeeds → return LLM decision
        │
        └─ LLM fails or parse fails → fall through to Path B
                │
                ▼
         Path B: Case-Based Fallback
         (weighted voting over retrieved labels + optional feedback override)
```

```
No provider configured OR LLM call fails
        │
        ▼
  Path B: Case-Based Fallback (automatic fallback)
  (weighted voting over retrieved labels + optional feedback override)
```

---

## 7. Case A — RAG Only (No LLM, No Feedback)

**Settings:** `use_rag=True`, `use_llm=False`, `use_feedback=False`

This is the simplest active path. The system retrieves similar scenarios and votes on their labels.

### What happens step by step

```
1. ChromaDB returns the top-5 scenarios most similar to the query.
2. Each retrieved scenario is assigned a weight:
      weight = rag_score + (1 / rank)
   Rank 1 gets +1.0, rank 2 gets +0.5, rank 3 gets +0.33, etc.
3. Weights are summed per decision label.
4. The label with the highest total weight wins.
5. Confidence = winner's weight / total weight, clamped to [0.55, 0.94].
6. The conflict type with the highest total weight is selected.
7. explanation_source = "rag"
8. feedback_used = False
9. self_healing_action = "none"
```

### Example

```
Query: "Should I reorder CREAM CUPID HEARTS COAT HANGER?"

Retrieved cases:
  SCN-0042 rank 1 | rag_score 0.74 | decision: moderate_reorder
  SCN-0118 rank 2 | rag_score 0.63 | decision: moderate_reorder
  SCN-0207 rank 3 | rag_score 0.55 | decision: reorder_now

Weight calculation:
  SCN-0042: 0.74 + 1/1 = 1.74  → moderate_reorder
  SCN-0118: 0.63 + 1/2 = 1.13  → moderate_reorder
  SCN-0207: 0.55 + 1/3 = 0.88  → reorder_now

Label totals:
  moderate_reorder: 1.74 + 1.13 = 2.87
  reorder_now:      0.88

Total weight: 3.75
Winner: moderate_reorder
Confidence: 2.87 / 3.75 = 0.765 → clamped to 0.77
```

**Output on screen:**

```
Decision:            moderate_reorder
Confidence:          0.77
Latency ms:          ~40 ms
Estimated LLM cost:  $0.00000000
Explanation:         For SKU 23166 (CREAM CUPID HEARTS COAT HANGER),
                     forecast demand is 38 units and inventory is 40 units.
                     Supplier status is delayed with 8 days lead time.
                     Recommendation: moderate_reorder. [case-based reasoning...]
Retrieval method:    rag_chromadb
Feedback used:       False
Self-healing action: none
Explanation source:  rag
```

**When to use this mode:**
- Evaluations requiring zero cost
- Environments without Ollama or OpenAI access
- Baseline comparison against the LLM path

---

## 8. Case B — RAG + Feedback (No LLM)

**Settings:** `use_rag=True`, `use_llm=False`, `use_feedback=True`

The case-based weighted vote runs first. Then the system checks whether any stored planner correction should override the voted decision.

### What happens step by step

```
1. ChromaDB retrieves top-k scenarios.
2. Weighted vote selects a decision label (same as Case A).
3. recommend_decision_from_feedback() is called with:
      query text
      primary scenario's stock_code
      the voted conflict_type
      the voted decision label
4. SQLite is searched for corrections where:
      - The correction was for the same conflict_type
      - TF-IDF similarity between query and stored feedback text ≥ 0.12
5. Two sub-cases apply.
```

### Sub-case B1 — No matching feedback found

The voted decision stands unchanged.

```
explanation_source = "rag"
feedback_used = False
self_healing_action = "none"
```

This produces the same result as Case A.

### Sub-case B2 — Matching feedback found AND it recommends a different decision

The stored correction overrides the voted label.

```
decision changed: voted_label → correct_decision_from_feedback
confidence boost: +0.05 (capped at 0.93)
explanation_source = "rag_feedback"
feedback_used = True
self_healing_action = "feedback_override: N similar correction(s) changed
                       [old_label] to [new_label]."
```

### Sub-case B3 — Matching feedback found AND it agrees with the vote

No override is applied, but the confidence still receives the +0.05 boost.

```
explanation_source = "rag_feedback"
feedback_used = True
self_healing_action = "feedback_override: ..."
confidence: boosted by 0.05
```

This indicates that stored planner knowledge reinforces the voted decision.

### Example (Sub-case B2 — override fires)

```
Query: "Should I reorder JUMBO BAG VINTAGE LEAF? Supplier is delayed."

Weighted vote result: reorder_now (confidence 0.72)

Feedback retrieval:
  Stored correction: reorder_now → moderate_reorder
  Reason: "Supplier delay of 12 days makes aggressive reordering risky."
  TF-IDF similarity: 0.34 (above threshold 0.12)
  Conflict type match: demand_supply_conflict ✓

Override applied:
  Decision: moderate_reorder (was reorder_now)
  Confidence: 0.72 + 0.05 = 0.77
  Explanation source: rag_feedback
  Self-healing action: "feedback_override: 1 similar correction(s)
                        changed reorder_now to moderate_reorder."
```

**When to use this mode:**
- Standard recommended mode for cost-free operation
- When planner corrections have been stored and self-healing is active
- Production-equivalent behaviour without LLM

---

## 9. Case C — RAG + LLM (No Feedback)

**Settings:** `use_rag=True`, `use_llm=True`, `llm_provider=ollama or openai`, `use_feedback=False`

The LLM reads the retrieved scenario cases and generates the decision with its own reasoning. No feedback corrections are passed.

### What happens step by step

```
1. ChromaDB retrieves top-k scenarios.
2. build_decision_reasoning_prompt() constructs the LLM prompt.
3. The prompt contains:
      - The planner's query
      - Each retrieved case with all signals (demand, inventory, supplier, lead time, conflict type, decision label, score)
      - The list of valid decision labels
      - The list of valid conflict types
      - Instructions to respond in EXACTLY the structured format
4. generate_llm_explanation() sends the prompt to the LLM provider.
5. The LLM responds in the required format:
      DECISION: <label>
      CONFLICT_TYPE: <conflict>
      CONFIDENCE: <score>
      REASON: <2-3 sentences>
6. parse_llm_decision() extracts the four fields using regex.
7. If parsing succeeds:
      explanation_source = "llm_decision"
      feedback_used = False
      self_healing_action = "none"
8. If parsing fails: fall through to Case-Based Fallback (Case B logic).
```

### LLM prompt (abridged)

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

Valid decision labels: reorder_now, moderate_reorder, hold, reduce_inventory, investigate
Valid conflict types: shortage_risk, demand_supply_conflict, overstock_risk,
                     supplier_uncertainty, mixed_signal, balanced

Respond in EXACTLY this format:
DECISION: <label>
CONFLICT_TYPE: <conflict>
CONFIDENCE: <number between 0.55 and 0.95>
REASON: <2-3 sentences>
```

### LLM response

```
DECISION: moderate_reorder
CONFLICT_TYPE: demand_supply_conflict
CONFIDENCE: 0.81
REASON: Cases SCN-0042 and SCN-0118 both show delayed-supplier scenarios with
inventory near the demand level, and both were resolved with moderate_reorder
rather than aggressive replenishment. The third case (reorder_now) used a normal
supplier and is less applicable to this delayed-supplier context.
```

### Why LLM is more powerful than voting

The LLM can do what weighted voting cannot:

```
Identify which retrieved cases are most relevant to the specific signal combination
Recognize when the top-ranked case has a disqualifying mismatch (e.g., different supplier status)
Incorporate the mix of demand, inventory, supplier, and lead time holistically
Generate a traceable explanation citing specific case IDs
```

**When to use this mode:**
- When nuanced reasoning across conflicting signals is required
- When explainability of the specific reasoning matters
- When Ollama is available (zero token cost)

---

## 10. Case D — RAG + LLM + Feedback (Full Pipeline)

**Settings:** `use_rag=True`, `use_llm=True`, `llm_provider=ollama or openai`, `use_feedback=True`

This is the complete pipeline and the academically most correct implementation of Conflict-Aware Self-Healing RAG. The LLM reads both retrieved scenario cases and past planner corrections before generating a decision.

### What happens step by step

```
1. ChromaDB retrieves top-k scenarios (with feedback-boosted scores if applicable).
2. retrieve_feedback_memories() returns the top-3 most relevant planner corrections.
3. build_decision_reasoning_prompt() constructs the full prompt including corrections.
4. The LLM prompt now contains:
      - The planner's query
      - All retrieved cases (same as Case C)
      - Past planner feedback corrections section:
        "Past planner feedback corrections (what planners fixed in similar situations)"
5. The LLM reads the corrections alongside the cases and can avoid repeating known mistakes.
6. The LLM responds in the structured format.
7. parse_llm_decision() parses the output.
8. If feedback corrections were included:
      feedback_used = True
      self_healing_action = "feedback_informed_llm_decision"
      explanation_source = "llm_decision"
```

### LLM prompt addition (feedback section)

```
Past planner feedback corrections (what planners fixed in similar situations):
- System said reorder_now for a delayed-supplier scenario. Planner corrected to
  moderate_reorder because aggressive ordering with an 8-day lead time was risky.
- System said reorder_now for SKU 22090. Planner corrected to moderate_reorder.
  Reason: supplier delay of 12 days creates cash-flow risk on aggressive orders.
```

### What the LLM does differently with feedback

Without feedback: The LLM reads the retrieved cases and reasons based on them alone.

With feedback: The LLM also reads what planners have corrected previously. If the cases were leaning toward `reorder_now` but the feedback says that label was wrong for delayed-supplier situations, the LLM can cite the correction in its reasoning and choose `moderate_reorder` instead.

### LLM response with feedback cited

```
DECISION: moderate_reorder
CONFLICT_TYPE: demand_supply_conflict
CONFIDENCE: 0.83
REASON: Cases SCN-0042 and SCN-0118 both suggest moderate_reorder for delayed-supplier
scenarios near the demand threshold. Past planner feedback also confirms that
reorder_now was corrected to moderate_reorder in similar delayed-supplier situations,
further supporting this recommendation.
```

The confidence is typically higher in this mode because the LLM is more certain after reading the confirmatory feedback.

**When to use this mode:**
- Recommended production mode when an LLM is available
- After planner corrections have been stored in feedback memory
- When explainability and self-learning are both required

---

## 11. Case E — LLM Fails, Automatic Fallback to Case-Based

This case covers what happens when Path A is attempted but cannot complete successfully.

### Failure scenarios

```
Scenario E1: Ollama is not running
  → generate_llm_explanation() raises a connection error
  → reason is set to "LLM decision failed (connection refused), falling back to case-based."
  → decision remains None
  → Path B runs immediately

Scenario E2: OpenAI API key is invalid
  → generate_llm_explanation() raises an authentication error
  → same fallback to Path B

Scenario E3: LLM returns output that does not match the structured format
  → parse_llm_decision() returns None
  → decision remains None
  → Path B runs immediately

Scenario E4: LLM returns an invalid decision label
  → parse_llm_decision() rejects it (label not in valid list)
  → returns None
  → Path B runs immediately
```

### What the planner sees in this case

The explanation field will contain a note about the LLM failure:

```
Explanation: For SKU 23166 (CREAM CUPID HEARTS COAT HANGER), ... 
             Recommendation: moderate_reorder.
             LLM decision failed (connection refused), falling back to case-based.
             RAG case-based decision selected from retrieved scenario evidence. ...
```

The decision itself is still valid — it comes from the case-based fallback. The failure is disclosed but does not cause the system to crash.

```
explanation_source = "rag" or "rag_feedback" (depending on whether feedback overrides)
```

**This means the planner always gets a recommendation.** The LLM is an enhancement; the system degrades gracefully when it is unavailable.

---

## 12. Case F — RAG Disabled (Keyword Matching)

**Settings:** `use_rag=False`, any LLM/feedback settings

When RAG is turned off, scenario retrieval uses keyword matching instead of semantic search.

### How keyword matching works

```
1. If a stock code is provided:
      Return the first top_k scenarios matching that exact stock code.
2. If no stock code:
      Split query into individual words.
      Count how many query words appear in each scenario's product description.
      Sort by match count descending, then by forecast_demand descending.
      Return the top_k results.
```

### Key difference from RAG

RAG understands semantic meaning. Keyword matching does not.

```
Query: "Is this item at risk of running out?"
  → RAG finds: shortage_risk and demand_supply_conflict scenarios (semantically similar)
  → Keyword: finds nothing useful (no words like "shortage" or "demand" match descriptions)

Query: "Should I reorder JUMBO BAG?"
  → RAG finds: scenarios with similar supply signals regardless of name
  → Keyword: finds scenarios with "JUMBO" and "BAG" in the description name
```

Keyword retrieval is useful when the query contains an exact product name and a stock code, and is less effective for general planning questions.

**retrieval_method** is set to `keyword` instead of `rag_chromadb`.

After retrieval, the same decision path options apply — the decision is still made by weighted voting (and optionally LLM + feedback) over whatever cases keyword search returned.

---

## 13. Case G — RAG Disabled, No LLM, No Feedback

**Settings:** `use_rag=False`, `use_llm=False`, `use_feedback=False`

This is the most minimal path. Pure keyword retrieval → pure label voting.

```
1. Keyword retrieval returns top_k scenarios by word match.
2. Weighted voting selects the decision label.
   (rank weight only — no rag_score available, so rag_score = 0.0 for all)
3. No feedback consulted.
4. No LLM called.
5. explanation_source = "rag"  (used as default label, even for keyword path)
6. feedback_used = False
7. self_healing_action = "none"
```

This path is appropriate for isolated debugging or unit testing of the scenario data directly.

---

## 14. What Every Field in the Response Means

After any path completes, the UI displays the following fields:

| Field | What it means |
|---|---|
| **Decision** | The recommended action label. One of five values (see Section 15). |
| **Confidence** | How confident the system is in this recommendation. Range: 0.55–0.94 for case-based; 0.55–0.95 for LLM. |
| **Latency ms** | Total time from button press to response, in milliseconds. |
| **Estimated LLM cost** | Token cost in USD if an OpenAI-compatible API was used. $0.00 for Ollama or no LLM. |
| **Explanation** | Plain-English summary including the SKU, demand, inventory, supplier status, lead time, and the reasoning behind the recommendation. |
| **Retrieval method** | `rag_chromadb` if ChromaDB was used; `keyword` if RAG was off. |
| **Feedback used** | `True` if planner corrections influenced this decision (either passed to LLM or used as override). |
| **Self-healing action** | Description of what self-healing did. `none` if no correction was applied; `feedback_informed_llm_decision` if feedback was passed to LLM; `feedback_override: ...` if a correction overrode the case-based vote. |
| **Explanation source** | `llm_decision` — LLM generated the decision. `rag` — case-based vote with no correction. `rag_feedback` — case-based vote with a correction applied. |
| **LLM provider/model** | Which LLM was called (e.g., `ollama / llama3.1:8b`). `none / none` if no LLM was used. |
| **Retrieved scenarios** | The scenario IDs (e.g., SCN-0042) returned by ChromaDB or keyword search. |
| **Retrieved RAG context** | Full text of each retrieved scenario with its signals and decision label. |
| **Feedback memory context** | Text summaries of the planner corrections that were retrieved and (if LLM path) passed into the prompt. |

---

## 15. Decision Labels — What Each One Means

| Label | Meaning | Typical signal combination |
|---|---|---|
| `reorder_now` | Replenish inventory immediately | High demand, low inventory, supplier normal |
| `moderate_reorder` | Reorder cautiously due to an active constraint | High demand, low-to-moderate inventory, supplier delayed |
| `hold` | Do not act now — current stock is sufficient | Normal demand, adequate inventory; or high demand but very high stock |
| `reduce_inventory` | Reduce stock or stop ordering | Very low demand, very high inventory (overstock) |
| `investigate` | Too much uncertainty — escalate to a human planner | Supplier unavailable or unknown |

---

## 16. Conflict Types — What Each One Means

| Conflict type | Meaning |
|---|---|
| `shortage_risk` | High demand, low inventory, reliable supplier — reorder urgently |
| `demand_supply_conflict` | High demand meets a delayed or constrained supplier — reorder cautiously |
| `overstock_risk` | Low demand but high inventory — risk of excess stock |
| `supplier_uncertainty` | Supplier status is unknown or unavailable — cannot replenish safely |
| `mixed_signal` | Multiple signals conflict with no clear dominant pattern |
| `balanced` | Signals are consistent and non-conflicting — lower decision urgency |

---

## 17. Self-Healing — How a Correction Improves Future Decisions

Self-healing is the process by which a single planner correction prevents the same mistake from recurring on future similar queries — without any model retraining.

### The full lifecycle

**Step 1 — System makes a mistake**

```
Query: "Should I reorder WALL ART BIG LOVE? Supplier is delayed."
System decision: reorder_now
Correct decision: moderate_reorder
```

**Step 2 — Planner submits a correction**

In the current prototype, corrections are added via command line:

```bash
python3 -m src.data.add_feedback \
  --query "Should I reorder WALL ART BIG LOVE?" \
  --system-decision reorder_now \
  --correct-decision moderate_reorder \
  --feedback "Supplier delay of 12 days makes aggressive reordering risky." \
  --conflict-type demand_supply_conflict \
  --stock-code 22090
```

**Step 3 — Correction stored in SQLite**

The correction record is written to `data/feedback.sqlite` with all fields including the query text, the wrong label, the correct label, the plain-English reason, and the conflict type.

**Step 4 — A new similar query arrives**

```
Query: "Should I reorder JUMBO BAG VINTAGE LEAF? Supplier is delayed."
```

**Step 5 — TF-IDF similarity finds the stored correction**

The query text matches the stored correction text at similarity 0.34 (above the 0.12 threshold). The conflict type `demand_supply_conflict` also matches.

**Step 6 — Self-healing fires (two different mechanisms)**

In Path A (LLM): The correction is included in the prompt. The LLM reads it and avoids the same mistake, citing the correction in its reasoning.

In Path B (case-based): The voted decision (`reorder_now`) is overridden to the corrected label (`moderate_reorder`). Confidence is boosted by 0.05.

**Step 7 — Correct decision is returned**

```
Decision: moderate_reorder  ✓
Self-healing action: feedback_override: 1 correction changed reorder_now to moderate_reorder
Feedback used: True
Explanation source: rag_feedback
```

One correction. Zero retraining. All future similar queries now benefit.

---

## 18. Signal Priority Rules

The scenario generation logic embeds a priority order into which decision is assigned. The same priority applies when interpreting what signal is driving the retrieved decision:

```
Rule 1 — Supplier unknown or unavailable → investigate
          (Supplier status overrides all demand-inventory signals.
           If you cannot replenish, everything else is irrelevant.)

Rule 2 — High demand (≥30 units), inventory < 120% of demand, supplier delayed
          → moderate_reorder
          (Demand is urgent but supplier constraint requires caution.)

Rule 3 — High demand (≥30 units), inventory < 120% of demand, supplier normal
          → reorder_now
          (Demand is urgent and supplier is reliable — act now.)

Rule 4 — Low demand (≤5 units), inventory > 600% of demand
          → reduce_inventory
          (Way too much stock relative to demand.)

Rule 5 — High demand (≥30 units), inventory > 600% of demand
          → hold
          (Even though demand is high, existing stock is far more than sufficient.)

Rule 6 — Everything else (demand 6-29 units, inventory 120%-600% of demand)
          → hold
          (Balanced situation — no action needed.)
```

---

## 19. How Confidence is Calculated

### Case-based path (Path B)

```
For each retrieved case:
  weight = rag_score + (1 / rank)

Sum weights per decision label.
Winner = label with highest total weight.
Confidence = winner_weight / total_weight
Clamped to [0.55, 0.94].

If feedback override or reinforcement was applied:
  confidence = min(0.93, confidence + 0.05)
```

The confidence floor of 0.55 means the system always expresses at least moderate confidence. Even a single retrieved case produces a 0.55 confidence score.

### LLM path (Path A)

The LLM itself outputs a confidence value between 0.55 and 0.95 as instructed. The prompt constrains the range explicitly so the LLM does not return 0.0 or 1.0 extremes.

---

## 20. Full Worked Example Across All Paths

**Query:** `Should I reorder CREAM CUPID HEARTS COAT HANGER?`  
**SKU:** `23166`  
**Signals:** Forecast demand = 38 units | Inventory = 40 units | Supplier = DELAYED | Lead time = 8 days  
**Expected correct decision:** `moderate_reorder` (conflict: `demand_supply_conflict`)

ChromaDB retrieves:
```
Rank 1 — SCN-0042 | demand=35, inventory=38, supplier=delayed → moderate_reorder | score 0.74
Rank 2 — SCN-0118 | demand=50, inventory=45, supplier=delayed → moderate_reorder | score 0.63
Rank 3 — SCN-0207 | demand=42, inventory=35, supplier=normal  → reorder_now     | score 0.55
Rank 4 — SCN-0031 | demand=30, inventory=28, supplier=normal  → reorder_now     | score 0.51
Rank 5 — SCN-0188 | demand=25, inventory=50, supplier=normal  → hold            | score 0.44
```

| Path | Result | Confidence | Source | Cost |
|---|---|---|---|---|
| **A** — RAG only (no LLM, no feedback) | moderate_reorder ✓ | 0.77 | rag | $0.00 |
| **B1** — RAG + feedback, no matching correction | moderate_reorder ✓ | 0.77 | rag | $0.00 |
| **B2** — RAG + feedback, correction reinforces vote | moderate_reorder ✓ | 0.82 | rag_feedback | $0.00 |
| **B3** — RAG + feedback, correction overrides different vote | moderate_reorder ✓ | boosted | rag_feedback | $0.00 |
| **C** — RAG + Ollama LLM, no feedback | moderate_reorder ✓ | 0.81 | llm_decision | $0.00 |
| **D** — RAG + Ollama LLM + feedback | moderate_reorder ✓ | 0.83 | llm_decision | $0.00 |
| **E** — LLM requested but fails | moderate_reorder ✓ | 0.77 | rag | $0.00 |
| **F** — Keyword retrieval + LLM | moderate_reorder (likely) | varies | llm_decision | $0.00 |
| **G** — Keyword only | moderate_reorder (likely) | varies | rag | $0.00 |

In this example, all paths produce the correct answer because the top two retrieved cases are both `moderate_reorder` with high similarity scores. The LLM path produces a richer explanation that explicitly cites the delayed supplier constraint across multiple cases.

---

## Summary — Which Settings to Use

| Goal | Recommended settings |
|---|---|
| Full RAG decision (default) | `use_rag=True`, `use_feedback=True`, `use_llm=True`, `provider=ollama` |
| Zero cost fallback (Path B) | `use_rag=True`, `use_feedback=True` — omit provider; Path B fires automatically |
| Baseline (no feedback, no LLM) | `use_rag=True`, `use_feedback=False` — omit provider for Path B |
| Specific SKU lookup | Set stock code field, any retrieval mode |
| Demonstration of self-healing | Run after `seed_feedback`, enable feedback memory |
| Force Path B for comparison | `use_rag=True`, `use_feedback=True`, `use_llm=False` (via API or `--no-llm` flag) |
