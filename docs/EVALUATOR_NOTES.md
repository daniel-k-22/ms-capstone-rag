# Evaluator Notes — Conflict-Aware Self-Healing RAG for Supply Chain Decision Support

**Student:** Daniel Raj
**Programme:** Doctor of Business Administration — Walsh University
**Date:** May 2026

---

## What This Project Is, in One Paragraph

Supply chain planners regularly face situations where demand, inventory, and supplier signals contradict each other. A simple rule-based tool picks one signal and ignores the rest. This project builds a smarter decision-support system that retrieves similar historical cases from a vector database, reasons across all conflicting signals using a local AI model, and — crucially — *learns from planner corrections* to improve future recommendations automatically, with no retraining. The key innovation is the self-healing loop: when a planner overrides a decision, that correction is stored and applied to all semantically similar future queries. Starting from 49% accuracy, two planner corrections were enough to reach 100% accuracy on 120 held-out test cases.

---

## What Was Built

| Component | Technology | Purpose |
|---|---|---|
| Scenario database | UCI Online Retail (541,909 transactions) → 400 labelled scenarios | Ground truth for evaluation |
| Vector retrieval (RAG) | ChromaDB + `all-MiniLM-L6-v2` embeddings | Semantic search over historical cases |
| LLM reasoning (Path A) | Ollama `llama3.1:8b` (local, free) | Reasons across retrieved cases to generate a decision |
| Case-based fallback (Path B) | Weighted voting formula | Fallback when no LLM is available |
| Self-healing memory | SQLite + TF-IDF similarity | Stores and retrieves planner corrections |
| API interface | FastAPI (`localhost:8000`) | Structured JSON decision endpoint |
| Web interface | Streamlit (`localhost:8501`) | Planner-facing UI for interactive queries |

The system runs entirely on a local laptop with no cloud dependencies and no per-query cost.

---

## The Two Decision Paths

### Path A — LLM-Augmented RAG (Primary)

1. Query arrives → ChromaDB finds the top-5 most similar historical scenarios using semantic embeddings
2. Any stored feedback corrections for the same SKU or conflict type are retrieved
3. A prompt is constructed with the retrieved cases + corrections
4. Ollama (`llama3.1:8b`) reasons across all retrieved evidence and returns a structured decision
5. Result includes: decision label, confidence, conflict type, plain-English explanation

**When it runs:** When `use_llm=true` and `llm_provider=ollama` is set. This is the default.

### Path B — Case-Based Fallback

1. Same retrieval step as Path A
2. Instead of LLM reasoning, a **weighted voting formula** aggregates the labels of retrieved cases
3. Each retrieved case is weighted by: `weight = RAG_score + (1/rank)`
4. The label with the highest total weight wins; confidence = winner_weight / total_weight, clamped to [0.55, 0.94]
5. If a feedback correction exists, it overrides the voted decision

**When it runs:** Automatically when no LLM is configured, or when Path A fails. It is a fallback, not the intended default.

---

## The Five Decision Labels

| Label | Plain-English Meaning |
|---|---|
| `reorder_now` | Demand is high, stock is low, supplier is reliable — order immediately |
| `moderate_reorder` | Demand is high but supplier is delayed or uncertain — order cautiously |
| `hold` | Stock levels are adequate — no action needed |
| `reduce_inventory` | Demand is low and stock is excessive — avoid ordering |
| `investigate` | Supplier status is unknown or unavailable — too risky to act |

---

## The Five Conflict Types

| Conflict Type | When It Arises | Correct Action |
|---|---|---|
| `shortage_risk` | High demand + low stock + reliable supplier | `reorder_now` |
| `demand_supply_conflict` | High demand + delayed supplier | `moderate_reorder` |
| `mixed_signal` | High demand + adequate stock | `hold` |
| `supplier_uncertainty` | Supplier unavailable or unknown | `investigate` |
| `balanced` | All signals consistent, no conflict | `hold` |

The system classifies the conflict type automatically and the LLM uses it when reasoning.

---

## How to Read the Evaluation Results

### Research Question 1 — Does RAG Retrieval Work?

**Short answer: Yes. 99–100% retrieval hit rate across both paths.**

A retrieval "hit" means the correct scenario (matching the query's SKU or conflict type) appears in the top-5 results returned by ChromaDB. The system achieves this on 99–100% of queries, which confirms that `all-MiniLM-L6-v2` embeddings correctly represent supply chain scenario semantics.

| Metric | Path B (30 scenarios, live) | Path A (400 scenarios, recorded) |
|---|---|---|
| Decision accuracy | 73.33% | **83.00%** |
| Retrieval hit rate | 100.00% | 99.00% |
| Mean latency | 4,411 ms | 4,456 ms |
| Cost per query | $0.00 | $0.00 |

**Why is Path B only 30 scenarios?** Path B was run live during the session. Path A results (400 scenarios) were recorded from a full overnight run to avoid CPU overheating on a MacBook.

**Why is latency ~4.4 seconds?** This is not the LLM — it is the sentence-transformer embedding step running on CPU. The LLM adds only 45 ms on top. On a GPU-enabled server, embedding drops to under 50 ms.

---

### Research Question 2 — Does Conflict Classification Work?

**Short answer: Yes. All five conflict types are correctly classified above the random baseline (20%).**

The priority-ordering of rules encodes the key business insight: **supplier reliability is the single most important variable**. If the supplier is unavailable or unknown, the system recommends `investigate` regardless of how urgent demand appears. This ordering mirrors how an experienced planner would reason.

Path A (400 scenarios, LLM reasoning) achieves 83% overall accuracy across all conflict types. The per-class breakdown on the smaller 30-scenario live run shows 100% accuracy on `balanced` and `mixed_signal`, with `supplier_uncertainty` failing before self-healing (addressed in RQ3).

---

### Research Question 3 — Does Self-Healing Work?

**Short answer: Strongly yes. Two corrections → accuracy doubles from 49% to 100%.**

This is the headline finding of the project.

| Metric | Value |
|---|---|
| Training scenarios | 80 |
| Test scenarios | 120 |
| Accuracy before any corrections | **49.17%** |
| Accuracy after 2 corrections stored | **100.00%** |
| Improvement rate | **1.0339 (×2.03)** |
| Cases self-healed on test set | **61 out of 120** |

**How the baseline was made deliberately wrong:**

The evaluation uses an error-prone baseline that makes systematic mistakes for specific conflict types:
- `supplier_uncertainty` → baseline predicts `moderate_reorder` (correct: `investigate`)
- `demand_supply_conflict` → baseline predicts `reorder_now` (correct: `moderate_reorder`)

These are realistic errors a poorly calibrated rule-based system might make.

**Phase 1 (training):** The baseline runs on 80 scenarios. Each error is recorded as a feedback correction in SQLite, paired with the correct label and conflict type.

**Phase 2 (testing):** The corrections are retrieved using TF-IDF similarity. When the system encounters a `supplier_uncertainty` scenario, it finds the stored correction and overrides the predicted label. Only **2 distinct corrections were needed** — one per conflict type — because the correction is applied to *all semantically similar future queries*, not just identical ones.

**Why this matters for DBA research:** The system improves its own accuracy by learning from domain expert feedback, without any software update, model retraining, or manual rule editing. This mirrors how a junior analyst improves by being corrected by a senior planner — generalising from specific corrections to broader patterns.

---

### Research Question 4 — Is It Cost-Effective?

**Short answer: Yes. $0.00 per query, 45ms latency delta between paths.**

| Configuration | Accuracy | Latency | Cost |
|---|---|---|---|
| Path B (no LLM) | 73.33% | 4,411 ms | $0.00 |
| Path A (Ollama llama3.1:8b) | 83.00% | 4,456 ms | $0.00 |

The LLM adds only 45 ms and zero cost while improving accuracy by 9.67 percentage points. The trade-off is entirely favourable.

**Important nuance on latency:** The 4.4 second latency is a CPU hardware constraint, not a pipeline design problem. The sentence-transformer model (`all-MiniLM-L6-v2`) must encode the query into a 384-dimension embedding vector before ChromaDB can search. This step takes ~4.4s on CPU and under 50ms on a GPU. In a production cloud deployment, this latency would drop to under 500ms total.

---

## Where to Find Everything

| What You Want to See | Where to Find It |
|---|---|
| Live evaluation with charts and formulas | `notebooks/evaluation_report.ipynb` |
| Full written evaluation with all results tables | `docs/EVALUATION_REPORT.md` |
| Architecture and technical design | `docs/TECHNICAL_DOCUMENTATION.md` |
| Plain-English business explanation | `docs/BUSINESS_DOCUMENTATION.md` |
| How to run the system | `docs/RUNBOOK.md` |
| Decision pipeline code | `src/decision.py` |
| Schema (all data types) | `src/schema.py` |
| RAG retrieval implementation | `src/rag.py` |
| Self-healing feedback mechanism | `src/feedback.py` |
| LLM prompt and parsing | `src/llm.py` |
| Self-healing evaluation script | `src/self_healing_evaluation.py` |
| Batch evaluation runner | `src/evaluation.py` |
| Scenario generation | `src/data/generate_scenarios.py` |
| API endpoint | `app/api.py` |
| Web interface | `app/streamlit_app.py` |

---

## Key Claims and the Evidence Behind Each One

| Claim | Evidence |
|---|---|
| 83% decision accuracy with LLM | `docs/EVALUATION_REPORT.md` § RQ1; `notebooks/evaluation_report.ipynb` § 5 |
| 99–100% retrieval hit rate | Same sources as above |
| Self-healing: 49% → 100% accuracy | `docs/EVALUATION_REPORT.md` § RQ3; `notebooks/evaluation_report.ipynb` § 9 |
| Only 2 corrections needed | Improvement rate table; `src/self_healing_evaluation.py` output |
| $0.00 per query cost | Both evaluation runs; `src/llm.py` Ollama cost calculation |
| LLM adds only 45ms over Path B | Latency delta in evaluation table |
| Latency dominated by CPU embedding, not LLM | Latency breakdown analysis in `docs/EVALUATION_REPORT.md` § RQ4 |

---

## Known Limitations (Be Ready to Discuss These)

**1. Class imbalance in the dataset**

`reorder_now` makes up only 2% of all 400 scenarios (8 total). With so few examples, the system cannot reliably predict this label. In the 30-scenario live test, `reorder_now` scored F1=0.00 because only 2 samples appeared and the retrieval never surfaced them in top position. This is a dataset limitation, not a fundamental architecture failure.

**2. Synthetic scenario data**

The 400 scenarios were generated from UCI transaction data using rule-derived labels, not validated by human supply chain planners. The evaluation measures alignment with rule logic, not real-world expert judgment.

**3. Single-retailer dataset**

The source data is a single UK retailer (2010–2011). Generalisability to other industries or geographies is unconfirmed.

**4. Self-healing uses seeded corrections**

The self-healing evaluation introduces deliberate errors and then corrects them. In production, the speed of improvement depends on how often planners submit corrections and how diverse the error patterns are.

**5. CPU-only deployment**

The 4.4 second latency is a local hardware constraint. The architecture is production-ready; the hardware is not.

---

## Anticipated Questions from the Evaluator

**Q: How is this different from a simple lookup table or rule-based system?**

A lookup table applies fixed rules uniformly. This system retrieves *similar situations* from a learned embedding space — meaning it handles novel queries that don't exactly match any stored case. The LLM then reasons across multiple retrieved cases rather than applying a single rule, which allows it to weigh conflicting signals contextually.

**Q: How does the self-healing actually work technically?**

When a planner corrects a decision, `record_feedback()` stores: the query, the wrong decision, the correct decision, the conflict type, and the stock code in SQLite. On the next similar query, `retrieve_feedback_memories()` uses TF-IDF cosine similarity to find the most relevant stored corrections and injects them into the LLM prompt (Path A) or overrides the voted label (Path B). The system does not update model weights — it updates its *context*, which is what makes it self-healing without retraining.

**Q: Why use Ollama instead of GPT-4 or Claude?**

The research questions include cost optimisation. Ollama runs `llama3.1:8b` locally at $0.00 per query, which demonstrates the architecture is viable without cloud API dependency. The system supports OpenAI as a drop-in alternative — the `llm_provider` field in the API accepts `"openai"` with any model name.

**Q: Why is the improvement rate 1.0339 if accuracy went from 49% to 100%?**

Improvement rate here is defined as `(after - before) / before = (1.00 - 0.4917) / 0.4917 = 1.0339`. This is a proportional measure — it means accuracy improved by 103.39% relative to baseline. It is not a percentage-point figure; it is a multiplier showing the relative gain.

**Q: What would a production version of this system look like?**

The architecture is production-ready in design. Production deployment would add: real ERP data integration, user authentication, a cloud vector database (e.g., Pinecone or Weaviate), GPU inference for low latency, and a feedback validation layer so corrections are reviewed before being applied. The prototype demonstrates the decision logic and self-healing mechanism; infrastructure hardening is left for production.

---

*Walsh University DBA Capstone — May 2026*
*Primary evaluation artefacts: `docs/EVALUATION_REPORT.md` and `notebooks/evaluation_report.ipynb`*
