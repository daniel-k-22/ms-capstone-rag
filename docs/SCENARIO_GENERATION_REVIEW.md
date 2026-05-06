# Scenario Generation — Reviewer Summary
**Walsh DBA Capstone | Daniel Raj | May 2026**

---

## The Problem This Solves

The raw UCI retail dataset contains real purchase transactions — products, quantities, dates, prices. It does **not** contain supply chain signals or labelled decisions. There is no inventory level, no supplier status, no "should I reorder?" answer.

Scenarios bridge that gap. Each scenario pairs a **real product identity** (name, SKU) with **synthetic supply chain signals** (demand, inventory, supplier health) and a **rule-derived decision label**. The 400 scenarios become the case library that ChromaDB indexes for RAG retrieval.

---

## Pipeline at a Glance

```
product_daily.csv (277,041 rows of real daily demand)
        │
        ▼  Step 1 — Filter to top 1,000 active products
        │
        ▼  Step 2 — Randomly sample 400 (seed=42, reproducible)
        │
        ▼  Step 3 — Randomise supply chain signals per product
        │           (demand, inventory, supplier status, lead time)
        │
        ▼  Step 4 — Apply priority labelling rules
        │           → conflict type + decision label + reason
        │
        ▼
scenarios.csv (400 labelled decision cases)
        │
        ▼
ChromaDB vector index (RAG knowledge base)
```

---

## Step 1 — Product Filtering

From `product_daily.csv`, average daily demand is computed per product. Only the **top 1,000 products by average daily demand** qualify — this removes discontinued, dormant, and one-off SKUs from the case library.

---

## Step 2 — Sampling 400 Products

400 products are drawn randomly from the top 1,000 using a **fixed seed (42)** so every run produces identical scenarios. This is essential for reproducible evaluation metrics.

---

## Step 3 — Randomising Supply Chain Signals

Four signals are independently randomised for each sampled product:

| Signal | Range | What It Simulates |
|---|---|---|
| **Forecast demand** | 0.5× – 2.5× historical average | Seasonal peaks and slow periods |
| **Inventory level** | 0.2× – 8.0× forecast demand | Severe shortage (20%) to severe overstock (800%) |
| **Supplier status** | normal / delayed / unavailable / unknown (equal probability) | Full range of supplier health states |
| **Lead time** | 1 – 21 days (uniform) | Local to international supply chains |

Using real product identities with randomised signals means ChromaDB embeddings carry meaningful product semantics, while the signal space covers all supply chain conditions — not just what historically occurred.

---

## Step 4 — Rule-Based Labelling

Six priority rules are applied in order. The **first rule that fires** determines the conflict type and decision label. Rules are applied top-to-bottom with no overlap.

| Priority | Condition | Conflict Type | Decision |
|---|---|---|---|
| **1 (highest)** | Supplier is `unavailable` or `unknown` | `supplier_uncertainty` | `investigate` |
| **2** | Demand ≥ 30 AND inventory < demand × 1.2 AND supplier = `delayed` | `demand_supply_conflict` | `moderate_reorder` |
| **3** | Demand ≥ 30 AND inventory < demand × 1.2 | `shortage_risk` | `reorder_now` |
| **4** | Demand ≤ 5 AND inventory > demand × 6 | `overstock_risk` | `reduce_inventory` |
| **5** | Demand ≥ 30 AND inventory > demand × 6 | `mixed_signal` | `hold` |
| **6 (default)** | All other cases | `balanced` | `hold` |

**Thresholds used:**

| Term | Definition |
|---|---|
| inventory_low | inventory < demand × 1.2 (stock covers less than 120% of demand) |
| inventory_high | inventory > demand × 6 (stock exceeds 600% of demand) |
| demand_high | demand ≥ 30 units |
| demand_low | demand ≤ 5 units |

---

## Worked Examples — Two Rules

### Rule 2: `demand_supply_conflict` → `moderate_reorder`

> Product: CREAM CUPID HEARTS COAT HANGER (SKU 23166)
> Demand = 38 units | Inventory = 40 units | Supplier = DELAYED | Lead time = 8 days

- Rule 1: supplier is DELAYED (not unavailable/unknown) — **skip**
- Rule 2: demand ≥ 30 ✓ | inventory (40) < demand × 1.2 (45.6) ✓ | supplier delayed ✓ — **fires**

**Decision: `moderate_reorder`**
Stock is nearly depleted (only 5% buffer), but the supplier is delayed. Aggressive reordering risks the order arriving late. A moderate order limits risk while maintaining some supply.

---

### Rule 3: `shortage_risk` → `reorder_now`

> Product: JUMBO BAG RED RETROSPOT (SKU 22086)
> Demand = 55 units | Inventory = 30 units | Supplier = NORMAL | Lead time = 5 days

- Rule 1: supplier is NORMAL — **skip**
- Rule 2: supplier is NORMAL (not delayed) — **skip**
- Rule 3: demand ≥ 30 ✓ | inventory (30) < demand × 1.2 (66) ✓ — **fires**

**Decision: `reorder_now`**
Demand is high, stock covers only 55% of demand, and the supplier is reliable with a short lead time. No reason to delay.

---

## Output — What Each Scenario Contains

| Column | Source |
|---|---|
| `scenario_id` | Auto-generated (SCN-0001 … SCN-0400) |
| `stock_code` | Real product SKU from UCI dataset |
| `description` | Real product name from UCI dataset |
| `forecast_demand` | Randomised (Step 3) |
| `inventory_level` | Randomised (Step 3) |
| `supplier_status` | Randomised (Step 3) |
| `lead_time_days` | Randomised (Step 3) |
| `conflict_type` | Assigned by labelling rules (Step 4) |
| `expected_decision` | Assigned by labelling rules (Step 4) |
| `expected_reason` | Plain-English explanation (Step 4) |

---

## Approximate Label Distribution

| Decision | Conflict Type | Approximate frequency |
|---|---|---|
| `investigate` | supplier_uncertainty | ~50% — supplier is unavailable or unknown in half of all cases (Rule 1 has highest priority) |
| `hold` | balanced / mixed_signal | Remaining middle-of-the-range cases |
| `reorder_now` | shortage_risk | High demand + low inventory + normal supplier |
| `moderate_reorder` | demand_supply_conflict | High demand + low inventory + delayed supplier |
| `reduce_inventory` | overstock_risk | Low demand + very high inventory |

The dominance of `investigate` is a direct consequence of Rule 1's priority and equal-probability supplier sampling (25% unavailable + 25% unknown = 50%). The EDA notebook (`eda_scenarios.ipynb`) shows the exact counts.

---

## Design Justifications

| Choice | Reason |
|---|---|
| Real SKUs, synthetic signals | Real product names improve ChromaDB embedding quality; synthetic signals ensure all conflict types are covered |
| Rule-based labels (not ML) | Creates interpretable, consistent ground truth; allows evaluation of whether the LLM agrees with established supply chain logic |
| Fixed seed (42) | Ensures every experiment uses identical scenarios — makes accuracy comparisons valid |
| 400 scenarios | Large enough to cover all 6 conflict types with meaningful frequency; small enough for fast ChromaDB queries |
| Top-1,000 product filter | Keeps the case library focused on active, commercially relevant SKUs |

---

## Role in Hypothesis Testing

The 400 labelled scenarios are what make hypothesis testing possible. Each scenario carries a rule-derived `expected_decision` and `conflict_type` — these are the **ground truth labels** against which all system outputs are measured.

| RQ | Measurable claim | Ground truth column used | How the result is read |
|---|---|---|---|
| **RQ1** | RAG decision accuracy vs. keyword baseline | `expected_decision` — scored across all 400 scenarios under both conditions | H1 supported if RAG accuracy is measurably higher than keyword accuracy |
| **RQ2** | Conflict classification accuracy across 6 types | `conflict_type` — compared against system output per scenario | H1 supported if system accuracy is measurably higher than random-classifier accuracy across all six categories |
| **RQ3** | Decision accuracy before vs. after feedback on incorrect cases | `expected_decision` — scored on a held-out test split before and after seeding corrections | H1 supported if post-feedback accuracy on previously wrong cases is measurably higher than pre-feedback accuracy |
| **RQ4** | Path A vs. Path B accuracy, latency, and cost | `expected_decision` — scored under Condition 2 (Path B) and Condition 3 (Path A, Ollama) | H1 supported if Path A accuracy is higher than Path B at equal or lower cost per query |

Without the fixed seed (42), each experiment run would generate different scenarios and ground truth labels, making comparisons between conditions invalid. Reproducibility is a research requirement, not just a convenience.

---

## Limitation

Scenario labels are derived from rule logic, not from real planner decisions. Ground truth reflects the rules, not human expert judgment. This is a prototyping trade-off — the focus of the research is the RAG and self-healing architecture, not the labelling mechanism.

---

*For full technical detail: [SCENARIO_GENERATION.md](SCENARIO_GENERATION.md)*
*For EDA on the generated scenarios: `notebooks/eda_scenarios.ipynb`*
