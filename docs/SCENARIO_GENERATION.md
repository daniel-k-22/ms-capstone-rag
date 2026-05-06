# Scenario Generation — How the 400 Scenarios Are Built

## Overview

The 400 synthetic scenarios are the **case library** that powers the RAG system. They are not real transactions — they are carefully constructed examples that pair supply chain signals (demand, inventory, supplier health) with labeled decisions. ChromaDB indexes these scenarios; when a planner asks a question, the system retrieves the most similar ones to support its decision.

This document explains every step of how those scenarios are created.

---

## Source: Real Transaction Data

The scenario generator reads `product_daily.csv`, which is derived from the raw Online Retail dataset (`transactions.csv`). That file contains one row per product per day, capturing:

| Column | Description |
|---|---|
| `StockCode` | Product identifier (SKU) |
| `Description` | Product name |
| `units_sold` | Units sold that day |

From this daily history, the generator computes **average daily demand** per product by grouping on `StockCode` and taking the mean of `units_sold`.

---

## Step 1 — Product Filtering and Ranking

```
products = daily
    .groupby(StockCode)
    .agg(avg_daily_demand = mean(units_sold))
    .filter(avg_daily_demand > 0)       ← removes discontinued / zero-demand products
    .sort_by(avg_daily_demand DESC)
    .take top 1,000
```

Only the **top 1,000 products by average daily demand** are eligible. This keeps the scenario library focused on active, meaningful products — not one-off or dormant SKUs.

---

## Step 2 — Random Sampling of 400 Products

```python
products.sample(n=400, random_state=42)
```

400 products are drawn from the top 1,000 with a fixed seed (`random_state=42`) so results are **reproducible**. Each sampled product becomes one scenario.

---

## Step 3 — Randomising the Supply Chain Signals

For each sampled product, three signals are randomised to simulate the variety of real-world supply chain states:

### Forecast Demand
```python
demand = avg_daily_demand × Uniform(0.5, 2.5)
```
The product's historical average demand is scaled by a random multiplier between **0.5× and 2.5×**. This simulates demand fluctuation — a product might be in a seasonal peak (2.5×) or a slow period (0.5×).

### Inventory Level
```python
inventory = demand × Uniform(0.2, 8.0)
```
Inventory is set as a multiple of the (already randomised) demand. The range **0.2× to 8.0×** captures everything from severe shortage (20% of demand on hand) to severe overstock (800% of demand on hand).

### Supplier Status
```python
supplier = random.choice([NORMAL, DELAYED, UNAVAILABLE, UNKNOWN])
```
Each scenario is assigned one of four supplier states with equal probability:

| Status | Meaning |
|---|---|
| `normal` | Supplier is reliable and available |
| `delayed` | Supplier can fulfil but shipment is delayed |
| `unavailable` | Supplier cannot fulfil at all |
| `unknown` | Supplier status is not confirmed |

### Lead Time
```python
lead_time = randint(1, 21)  # days
```
A random integer from 1 to 21 days simulates short (local) to long (international) supply chains.

---

## Step 4 — Rule-Based Labelling (`label_scenario`)

This is the core logic. Once signals are set, rules are applied **in priority order** to assign:
1. A **conflict type** — what kind of supply chain tension exists
2. A **decision label** — what action the planner should take
3. A **reason string** — a plain-English explanation

### The Rules (in execution order)

```
Rule 1 — Supplier Constraint (HIGHEST PRIORITY)
  IF supplier is UNAVAILABLE or UNKNOWN
  → conflict = "supplier_uncertainty"
  → decision = INVESTIGATE
  → reason = "Supplier constraint makes replenishment risk unclear."

Rule 2 — High Demand + Low Inventory + Delayed Supplier
  IF demand ≥ 30 AND inventory < demand × 1.2 AND supplier = DELAYED
  → conflict = "demand_supply_conflict"
  → decision = MODERATE_REORDER
  → reason = "Demand is high, but supplier delay limits aggressive replenishment."

Rule 3 — High Demand + Low Inventory (normal or N/A supplier)
  IF demand ≥ 30 AND inventory < demand × 1.2
  → conflict = "shortage_risk"
  → decision = REORDER_NOW
  → reason = "Demand is high and inventory is below demand coverage."

Rule 4 — Low Demand + High Inventory
  IF demand ≤ 5 AND inventory > demand × 6
  → conflict = "overstock_risk"
  → decision = REDUCE_INVENTORY
  → reason = "Demand is low while inventory coverage is excessive."

Rule 5 — Mixed Signal (High Demand but Already Stocked)
  IF demand ≥ 30 AND inventory > demand × 6
  → conflict = "mixed_signal"
  → decision = HOLD
  → reason = "Demand is high, but inventory is already sufficient."

Rule 6 — Default (Balanced)
  ELSE
  → conflict = "balanced"
  → decision = HOLD
  → reason = "Demand and inventory are reasonably aligned."
```

### Threshold Summary

| Threshold | Value | Meaning |
|---|---|---|
| `demand_high` | demand ≥ 30 | High demand scenario |
| `demand_low` | demand ≤ 5 | Low demand scenario |
| `inventory_low` | inventory < demand × 1.2 | Stock covers less than 120% of demand |
| `inventory_high` | inventory > demand × 6 | Stock exceeds 6× demand (600% coverage) |

---

## Concrete Worked Examples — All Six Rules

These examples show exactly how the labelling logic assigns a conflict type and decision for a given set of signals. Each uses a real product from the UCI dataset.

---

### Example 1 — `supplier_uncertainty` → `investigate`

```
Product:          WHITE HANGING HEART T-LIGHT HOLDER (SKU: 85123A)
Forecast demand:  42 units
Inventory level:  110 units
Supplier status:  UNAVAILABLE
Lead time:        14 days

Rule check:
  Rule 1 — supplier is UNAVAILABLE  ✓  (fires immediately)

Result:
  conflict_type:       supplier_uncertainty
  expected_decision:   investigate
  expected_reason:     "Supplier constraint makes replenishment risk unclear."
```

**Why:** It does not matter that inventory looks adequate. If the supplier is unavailable, the planner cannot safely replenish. Rule 1 takes highest priority — the system tells the planner to investigate the supplier situation before taking any inventory action.

---

### Example 2 — `demand_supply_conflict` → `moderate_reorder`

```
Product:          CREAM CUPID HEARTS COAT HANGER (SKU: 23166)
Forecast demand:  38 units
Inventory level:  40 units          (< 38 × 1.2 = 45.6  →  inventory_low = True)
Supplier status:  DELAYED
Lead time:        8 days

Rule check:
  Rule 1 — supplier is DELAYED, not UNAVAILABLE/UNKNOWN  ✗
  Rule 2 — demand ≥ 30 ✓  AND  inventory < demand × 1.2 ✓  AND  supplier DELAYED ✓  (fires)

Result:
  conflict_type:       demand_supply_conflict
  expected_decision:   moderate_reorder
  expected_reason:     "Demand is high, but supplier delay limits aggressive replenishment."
```

**Why:** Stock is almost out (40 units against 38 unit demand — only 5% buffer), but the supplier is delayed. Ordering the full replenishment quantity now risks the order arriving late. A moderate reorder limits the risk while keeping some stock moving.

---

### Example 3 — `shortage_risk` → `reorder_now`

```
Product:          JUMBO BAG RED RETROSPOT (SKU: 22086)
Forecast demand:  55 units
Inventory level:  30 units          (< 55 × 1.2 = 66  →  inventory_low = True)
Supplier status:  NORMAL
Lead time:        5 days

Rule check:
  Rule 1 — supplier is NORMAL  ✗
  Rule 2 — supplier is NORMAL, not DELAYED  ✗
  Rule 3 — demand ≥ 30 ✓  AND  inventory < demand × 1.2 ✓  (fires)

Result:
  conflict_type:       shortage_risk
  expected_decision:   reorder_now
  expected_reason:     "Demand is high and inventory is below demand coverage."
```

**Why:** Demand is high, stock is critically low (only 55% of demand on hand), and the supplier is reliable with a short lead time. There is no reason to delay — ordering now is the correct action.

---

### Example 4 — `overstock_risk` → `reduce_inventory`

```
Product:          SET OF 3 CAKE TINS PANTRY DESIGN (SKU: 22698)
Forecast demand:  3 units
Inventory level:  45 units          (> 3 × 6 = 18  →  inventory_high = True)
Supplier status:  NORMAL
Lead time:        7 days

Rule check:
  Rule 1 — supplier is NORMAL  ✗
  Rule 2 — demand is 3, not ≥ 30  ✗
  Rule 3 — demand is 3, not ≥ 30  ✗
  Rule 4 — demand ≤ 5 ✓  AND  inventory > demand × 6 ✓  (fires)

Result:
  conflict_type:       overstock_risk
  expected_decision:   reduce_inventory
  expected_reason:     "Demand is low while inventory coverage is excessive."
```

**Why:** With only 3 units of daily demand and 45 units in stock, the product has 15 days of coverage — far above any reasonable safety threshold. Holding cost is accumulating on a slow-moving product. The correct action is to reduce holdings through promotions, markdowns, or returns.

---

### Example 5 — `mixed_signal` → `hold`

```
Product:          PAPER CHAIN KIT CHRISTMAS DECORATIONS (SKU: 84029G)
Forecast demand:  52 units          (seasonal spike)
Inventory level:  380 units         (> 52 × 6 = 312  →  inventory_high = True)
Supplier status:  NORMAL
Lead time:        3 days

Rule check:
  Rule 1 — supplier is NORMAL  ✗
  Rule 2 — supplier not DELAYED  ✗
  Rule 3 — inventory is NOT low (380 >> 52 × 1.2 = 62.4)  ✗
  Rule 4 — demand is NOT low (52 > 5)  ✗
  Rule 5 — demand ≥ 30 ✓  AND  inventory > demand × 6 ✓  (fires)

Result:
  conflict_type:       mixed_signal
  expected_decision:   hold
  expected_reason:     "Demand is high, but inventory is already sufficient."
```

**Why:** This is a classic mixed signal — demand looks high (perhaps a seasonal spike), but the warehouse already holds 380 units, which is 7× the forecast demand. Reordering would create even more overstock. The system correctly identifies the conflict and recommends holding.

---

### Example 6 — `balanced` → `hold`

```
Product:          ROUND SNACK BOXES SET OF 4 WOODLAND (SKU: 22745)
Forecast demand:  18 units
Inventory level:  55 units          (18 × 1.2 = 21.6 → NOT low;  18 × 6 = 108 → NOT high)
Supplier status:  NORMAL
Lead time:        6 days

Rule check:
  Rule 1 — supplier is NORMAL  ✗
  Rule 2 — demand < 30  ✗
  Rule 3 — demand < 30  ✗
  Rule 4 — demand is NOT ≤ 5  ✗
  Rule 5 — demand < 30  ✗
  Rule 6 — default (all rules failed)  ✓

Result:
  conflict_type:       balanced
  expected_decision:   hold
  expected_reason:     "Demand and inventory are reasonably aligned."
```

**Why:** With 55 units in stock and 18 units of daily demand, coverage is about 3 days — reasonable but not excessive. No conflict is present. The system recommends holding and monitoring.

---

## Step 5 — Building the Scenario Record

Each scenario is stored as a row with these columns:

| Column | Source |
|---|---|
| `scenario_id` | Auto-generated: `SCN-0001`, `SCN-0002`, … |
| `stock_code` | From the sampled product row |
| `description` | From the sampled product row |
| `forecast_demand` | Randomised (Step 3) |
| `inventory_level` | Randomised (Step 3) |
| `supplier_status` | Randomised (Step 3) |
| `lead_time_days` | Randomised (Step 3) |
| `conflict_type` | Assigned by `label_scenario` (Step 4) |
| `expected_decision` | Assigned by `label_scenario` (Step 4) |
| `expected_reason` | Assigned by `label_scenario` (Step 4) |

---

## Why These Design Choices?

### Why use real SKUs but randomised signals?
Using real product codes and descriptions makes ChromaDB text embeddings more meaningful — the system learns to associate product names with decision patterns. Randomising signals (demand, inventory, supplier) ensures the scenario library covers all supply chain states, not just what happened historically.

### Why rules instead of ML labels?
Rule-based labelling creates **ground truth** for evaluation. The rules are interpretable, consistent, and represent established supply chain decision logic. They also let us test whether the LLM path agrees with the rule-based baseline.

### Why random_state=42?
Reproducibility. Every run of `generate_scenarios` produces the same 400 scenarios, so evaluation metrics are comparable across experiments.

### Why 400 scenarios?
400 is large enough to cover all 6 conflict types and 5 decision labels with meaningful frequency, while small enough to keep ChromaDB queries fast. The top-1,000 product filter ensures all 400 represent active, meaningful SKUs.

---

## Decision Label Distribution (approximate)

Based on the rule thresholds and random signal ranges:

| Decision | Conflict Type | Trigger |
|---|---|---|
| `investigate` | supplier_uncertainty | ~50% of cases (UNAVAILABLE + UNKNOWN each = 25%) |
| `hold` | balanced / mixed_signal | Middle-of-the-road signal combinations |
| `reorder_now` | shortage_risk | High demand, low inventory, normal supplier |
| `moderate_reorder` | demand_supply_conflict | High demand, low inventory, delayed supplier |
| `reduce_inventory` | overstock_risk | Low demand, high inventory |

> Note: `investigate` tends to dominate because 50% of supplier statuses are UNAVAILABLE or UNKNOWN, and Rule 1 has highest priority. The EDA notebooks (`eda_scenarios.ipynb`) show the exact class distribution.

---

## Running the Generator

```bash
# Default: 400 scenarios, parquet format
python3 -m src.data.generate_scenarios

# CSV format (required for Python 3.9 / pyarrow issues)
python3 -m src.data.generate_scenarios --format csv

# Custom sample size
python3 -m src.data.generate_scenarios --sample-size 600 --format csv
```

Output is written to `data/processed/scenarios.csv` (or `.parquet`).

**Prerequisite:** `product_daily.csv` must already exist. Run `python3 -m src.data.prepare` first if it does not.

---

## File Reference

| File | Role |
|---|---|
| [src/data/generate_scenarios.py](../src/data/generate_scenarios.py) | Main generator script |
| [src/schema.py](../src/schema.py) | `SupplierStatus` and `DecisionLabel` enums |
| [src/data/storage.py](../src/data/storage.py) | `save_processed` / `load_processed` helpers |
| [data/processed/scenarios.csv](../data/processed/scenarios.csv) | Generated output |
| [notebooks/eda_scenarios.ipynb](../notebooks/eda_scenarios.ipynb) | EDA on the generated scenarios |
