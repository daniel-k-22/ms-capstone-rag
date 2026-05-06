# DBA Capstone — Progress Report
**Student:** Daniel Raj | **Programme:** DBA — Walsh University | **Date:** May 2026

---

## Project Title
**Conflict-Aware Self-Healing RAG for Supply Chain Decision Support**

### Problem
Supply chain planners face conflicting signals — high demand but delayed supplier, excess stock but uncertain demand — and existing rule-based systems produce opaque, non-improving decisions.

### Solution
A RAG-based system that retrieves similar historical cases, classifies the conflict type, recommends a decision with reasoning, and **self-heals** by learning from planner corrections over time — without retraining.

---

## Research Questions and Hypotheses

### RQ1 — RAG Integration for Context-Aware Decisions
*How effectively can a RAG system integrate supply chain data to generate context-aware decisions?*

**Metric:** Decision accuracy — proportion of scenarios where the system decision matches the rule-derived ground truth label, measured across all 400 scenarios.

| | |
|---|---|
| **H0** | RAG-based semantic retrieval produces decision accuracy no higher than keyword-based baseline retrieval (indexing supply chain scenario data in ChromaDB yields no measurable accuracy gain). |
| **H1** | RAG-based semantic retrieval produces decision accuracy that is measurably higher than keyword-based baseline retrieval, demonstrating that semantic indexing of supply chain scenario data improves decision quality. |
| **Approach** | Three-condition evaluation: Condition 1 (keyword-only) establishes the baseline; Condition 2 (ChromaDB RAG, Path B) measures the retrieval uplift; decision accuracy compared between conditions across all 400 scenarios. |

---

### RQ2 — Conflicting Signal Classification and Resolution
*How can conflicting signals (demand, inventory, supplier) be identified and resolved?*

**Metric:** Conflict classification accuracy — proportion of scenarios where the system-assigned conflict type matches the rule-derived ground truth, reported overall and per conflict category across all six types.

| | |
|---|---|
| **H0** | The system does not produce conflict classification accuracy higher than a random classifier would achieve across the six defined conflict categories. |
| **H1** | The system produces conflict classification accuracy measurably higher than a random classifier across all six conflict categories, demonstrating that supply chain signals are correctly identified and resolved. |
| **Approach** | System conflict type output compared against the `conflict_type` ground truth column for all 400 scenarios; per-class accuracy reported alongside overall accuracy to confirm coverage across all six categories. |

---

### RQ3 — Feedback-Driven Self-Healing
*How can feedback-driven learning enable self-healing behaviour?*

**Metric:** Self-healing rate — decision accuracy on previously incorrect cases measured before and after planner feedback is stored, on a held-out test set.

| | |
|---|---|
| **H0** | Decision accuracy on previously incorrect scenarios is not measurably higher after planner feedback corrections are stored than before (feedback provides no self-healing effect). |
| **H1** | Decision accuracy on previously incorrect scenarios is measurably higher after planner feedback corrections are stored, demonstrating a self-healing effect without model retraining. |
| **Approach** | Planner corrections seeded into SQLite; accuracy measured before and after on a held-out test set; improvement = accuracy_after − accuracy_before on the incorrectly-decided subset; self-healing confirmed when the post-feedback accuracy is higher. |

---

### RQ4 — Cost and Latency Optimisation
*How can cost and latency be optimised for practical deployment?*

**Metrics:** (1) Decision accuracy delta between Path A (LLM) and Path B (case-based); (2) median response latency per query; (3) API cost per query in USD.

| | |
|---|---|
| **H0** | Path A (LLM-based RAG) does not produce higher decision accuracy than Path B (case-based fallback) while maintaining a response latency and API cost acceptable for practical deployment. |
| **H1** | Path A produces higher decision accuracy than Path B at the same or lower API cost per query, with a response latency acceptable for interactive supply chain planning, demonstrating a viable accuracy-cost trade-off. |
| **Approach** | All 400 scenarios evaluated under Condition 2 (Path B) and Condition 3 (Path A, Ollama); decision accuracy, median latency, and per-query cost recorded for each condition; delta in accuracy and cost reported across the two paths. |

---

## Progress Status

| Stage | Status |
|---|---|
| Dataset obtained and understood | ✅ Complete |
| Data cleaning pipeline | ✅ Complete |
| Daily demand aggregation | ✅ Complete |
| Synthetic scenario generation | ✅ Complete |
| Exploratory Data Analysis (3 notebooks) | ✅ Complete |
| Data documentation | ✅ Complete |
| Architecture design & code | 🔄 Designed — pending full execution |
| RAG index build (ChromaDB) | ⏳ Next step |
| Feedback seeding & self-healing evaluation | ⏳ Upcoming |
| LLM path evaluation | ⏳ Upcoming |
| Final report write-up | ⏳ Upcoming |

---

## Data Pipeline — What Has Been Built

The pipeline has **three stages**, each building on the previous.

```
 Inventory_Dataset.xlsx          Stage 1 — Raw Transactions
   (real UCI retail data)
          │
          ▼  clean + compute Revenue
 transactions.csv                Stage 2a — Cleaned Line Items
          │
          ▼  filter returns, group by product + day
 product_daily.csv               Stage 2b — Daily Demand per SKU
          │
          ▼  sample products, randomise supply signals, label with rules
 scenarios.csv                   Stage 3 — 400 Labelled Decision Cases
          │
          ▼  (next step)
 ChromaDB vector index           Stage 4 — RAG Knowledge Base
```

---

### Stage 1 — Raw Transaction Data
**Source:** UCI Online Retail Dataset (`Inventory_Dataset.xlsx`)
- Real purchase records from a UK retailer, Dec 2010 – Dec 2011
- ~541,909 rows across 38 countries

**Cleaning applied:**
- Remove rows with missing product description
- Cast product codes to strings (some contain letters)
- Compute `Revenue = Quantity × UnitPrice`
- Parse invoice dates; extract `InvoiceDay` for daily aggregation

**Output:** `transactions.csv` — ~540,455 rows × 10 columns

---

### Stage 2 — Daily Demand Aggregation
**Why:** The same product appears across many invoices in a day. This step collapses them into one daily total per product.

**Steps:**
- Filter: keep only `Quantity > 0` (removes all returns/cancellations)
- Group: by `StockCode + InvoiceDay`
- Sum: `units_sold` and `revenue` per group

**Output:** `product_daily.csv` — ~277,041 rows × 5 columns

| Column | Description |
|---|---|
| `StockCode` | Product/SKU identifier |
| `Description` | Product name |
| `InvoiceDay` | Calendar date |
| `units_sold` | Total units sold that day |
| `revenue` | Total revenue (£) that day |

---

### Stage 3 — Synthetic Supply Chain Scenarios
**Why needed:** The retail dataset has no supplier status, inventory levels, or labelled decisions. Scenarios are generated by combining real product identities with randomised supply chain signals.

**How 400 scenarios are built:**

| Step | What Happens |
|---|---|
| **1. Select products** | Top 1,000 products by average daily demand from `product_daily.csv` |
| **2. Sample** | Randomly draw 400 products (fixed seed = 42 for reproducibility) |
| **3. Randomise signals** | Forecast demand (0.5×–2.5× avg), Inventory (0.2×–8.0× demand), Supplier status (normal/delayed/unavailable/unknown), Lead time (1–21 days) |
| **4. Label with rules** | Apply priority rules to assign conflict type + decision label |

**Labelling rules (in priority order):**

| Priority | Condition | Decision | Conflict Type |
|---|---|---|---|
| 1 | Supplier unavailable or unknown | `investigate` | `supplier_uncertainty` |
| 2 | High demand + low stock + delayed supplier | `moderate_reorder` | `demand_supply_conflict` |
| 3 | High demand + low stock | `reorder_now` | `shortage_risk` |
| 4 | Low demand + excess stock | `reduce_inventory` | `overstock_risk` |
| 5 | High demand + already well-stocked | `hold` | `mixed_signal` |
| 6 | All other cases | `hold` | `balanced` |

**Output:** `scenarios.csv` — 400 rows, covering all 5 decision labels and all 6 conflict types

---

### How a Scenario Becomes a Decision — Worked Example

To illustrate the full pipeline, here is a concrete trace of a single scenario going through the system.

**The scenario (from `scenarios.csv`):**

| Field | Value |
|---|---|
| Scenario ID | SCN-0042 |
| Product | CREAM CUPID HEARTS COAT HANGER |
| SKU | 23166 |
| Forecast demand | 38 units |
| Inventory level | 40 units |
| Supplier status | delayed |
| Lead time | 8 days |
| Conflict type | demand_supply_conflict |
| Expected decision | moderate_reorder |

**Step 1 — Planner submits a query:**
> *"Should I reorder CREAM CUPID HEARTS COAT HANGER?"*

**Step 2 — ChromaDB retrieves the 3 most similar historical scenarios** (by sentence-transformer cosine similarity):

| Rank | Scenario | Key Signals | Decision Label | Score |
|---|---|---|---|---|
| 1 | SCN-0042 | demand=35, inventory=38, supplier=delayed | moderate_reorder | 0.74 |
| 2 | SCN-0118 | demand=50, inventory=45, supplier=delayed | moderate_reorder | 0.63 |
| 3 | SCN-0207 | demand=42, inventory=35, supplier=normal | reorder_now | 0.55 |

**Step 3 — Path A: LLM Decision (true RAG — default):**
- LLM reads all 3 retrieved cases + any feedback corrections as context
- LLM reasons: *"Two of three retrieved cases with delayed suppliers recommend moderate_reorder. Aggressive reordering is risky when lead time is 8 days and supplier is already delayed."*
- LLM output: `DECISION: moderate_reorder | CONFIDENCE: 0.81`

**Step 3b — Path B: Case-Based Voting (automatic fallback — no LLM configured):**

```
Weights:
  SCN-0042 (rank 1):  0.74 + 1.00 = 1.74  →  moderate_reorder
  SCN-0118 (rank 2):  0.63 + 0.50 = 1.13  →  moderate_reorder
  SCN-0207 (rank 3):  0.55 + 0.33 = 0.88  →  reorder_now

Totals:
  moderate_reorder: 2.87  ← winner
  reorder_now:      0.88

Decision: moderate_reorder | Confidence: 0.77 | Source: rag
```

**Step 5 — Self-Healing (if a relevant correction exists):**
- If a past correction exists mapping `reorder_now → moderate_reorder` for `demand_supply_conflict`, the feedback mechanism overrides any incorrect vote automatically.

**Final output to the planner:**
```
Decision:    moderate_reorder
Confidence:  0.81
Conflict:    demand_supply_conflict
Explanation: For SKU 23166, forecast demand is 38 units and inventory is 40 units.
             Supplier status is delayed with 8 days lead time. A moderate reorder
             is recommended — demand is high but supplier delay limits aggressive
             replenishment. Practical next step: place a conservative order and
             monitor the supplier for status updates.
```

---

### Exploratory Data Analysis
Three EDA notebooks completed — one per dataset:

| Notebook | Key Analyses Done |
|---|---|
| `eda_transactions.ipynb` | ABC/Pareto ranking, RFM customer segmentation, return rate analysis, revenue trends, geographic breakdown |
| `eda_product_daily.ipynb` | Demand distribution, coefficient of variation (stability), shortage/overstock risk scoring, top-product time series |
| `eda_scenarios.ipynb` | Class balance, conflict-decision cross-analysis heatmaps, signal profiles by conflict type, supplier impact |

---

## Next Steps

| Step | Action | Addresses |
|---|---|---|
| **5** | Build ChromaDB RAG index from 400 scenarios | RQ1 |
| **6** | Seed planner feedback corrections into SQLite | RQ3 |
| **7** | Run 3-condition evaluation (Baseline vs RAG vs RAG + Feedback) | RQ1, RQ2, RQ4 |
| **8** | Run self-healing evaluation — measure accuracy before vs after corrections | RQ3 |
| **9** | Run full RAG evaluation with LLM provider (Path A) — compare accuracy vs Path B baseline | RQ4 |
| **10** | Re-run evaluation with sentence-transformer embeddings and compare retrieval scores | RQ1, RQ4 |
| **11** | Write final report — methodology, results, RQ responses, limitations | All |

---

## Limitations

| Limitation | Impact |
|---|---|
| Scenario labels are rule-generated, not from real planners | Ground truth reflects rule logic, not human expert judgment |
| ChromaDB on a single machine | Scales well for prototyping; a production system with millions of SKUs would need a distributed vector store (e.g. FAISS, Pinecone) |
| Single-retailer dataset | Generalisability to other industries needs further validation |
| Supplier status is simulated | Production system would require live ERP/API integration |

---
*DBA Capstone Progress Review — Walsh University, May 2026*
