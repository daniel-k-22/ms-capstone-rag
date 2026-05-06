# Product Daily Dataset — How It Is Built

## Overview

`product_daily.csv` is the **daily aggregated sales summary per product**. It collapses the raw transaction line items into one row per product per calendar day, showing how many units were sold and how much revenue was generated. This is the direct input to scenario generation and demand forecasting.

- **Rows:** ~277,041
- **Columns:** 5
- **Source:** Derived from `transactions.csv`
- **Output path:** `data/processed/product_daily.csv`

---

## Why This File Exists

The raw `transactions.csv` contains one row per invoice line, meaning the same product can appear hundreds of times in a single day across many different invoices. To understand demand patterns — how much of a product is sold on any given day — we need to aggregate those individual line items.

`product_daily.csv` answers: **"For each product, on each day, how many units were sold and what was the total revenue?"**

This daily view is what makes demand analysis tractable for scenario generation and for the EDA notebooks.

---

## Preparation Steps (what `src/data/prepare.py` does)

### Step 1 — Filter Out Returns

```python
sales = transactions[transactions["Quantity"] > 0]
```

Only rows with **positive Quantity** are kept. This removes:
- Returns and cancellations (negative Quantity)
- Any zero-quantity administrative entries

Returns are a feature of the raw data (customers sending goods back), not forward demand. Keeping them would undercount actual sales.

### Step 2 — Group by Product and Day

```python
daily = sales.groupby(["StockCode", "Description", "InvoiceDay"])
             .agg(
                 units_sold = ("Quantity", "sum"),
                 revenue    = ("Revenue", "sum")
             )
```

For each unique combination of `StockCode + Description + InvoiceDay`, all matching rows are summed:
- `units_sold` = total units sold that day (sum of Quantity across all invoices)
- `revenue` = total revenue that day (sum of Revenue across all invoices)

`Description` is included in the groupby key so it carries through to the output — it is not aggregated, just preserved alongside its `StockCode`.

### Step 3 — Sort

```python
.sort_values(["StockCode", "InvoiceDay"])
```

Rows are sorted by product then date, making time-series analysis straightforward.

---

## Column Reference

| Column | Type | Description |
|---|---|---|
| `StockCode` | string | Product/SKU identifier. Same as in `transactions.csv`. |
| `Description` | string | Product name. Taken from the first matching transaction for that product-day. |
| `InvoiceDay` | date | Calendar date (no time). One row per product per day. |
| `units_sold` | integer | Total units sold across all invoices for this product on this day. |
| `revenue` | float | Total revenue (£) across all invoices for this product on this day. |

---

## Key Characteristics

### No gaps filled
If a product was not sold on a particular day, there is simply no row for that product-day combination. The dataset is **sparse** — most products are not sold every single day. Do not assume a missing row means zero sales.

### Returns excluded
Because `Quantity > 0` is enforced, all return transactions are excluded. `units_sold` and `revenue` represent forward sales only.

### One row per product per day
If product `85123A` was ordered across 15 different invoices on 2010-12-01, those 15 rows in `transactions.csv` collapse into a **single row** in `product_daily.csv` with the total units and revenue summed.

### Multiple descriptions per StockCode
In rare cases, the same `StockCode` appears with slightly different descriptions across transactions (due to data entry inconsistency in the source dataset). The groupby includes `Description`, so these may produce separate rows. The scenario generator handles this by taking the `first` description when grouping by StockCode.

---

## How Average Daily Demand Is Computed (for Scenario Generation)

The scenario generator reads `product_daily.csv` and computes average daily demand per product:

```python
products = product_daily
    .groupby("StockCode")
    .agg(avg_daily_demand = mean(units_sold))
    .filter(avg_daily_demand > 0)
    .sort_by(avg_daily_demand, descending)
    .head(1000)
```

This average is then used as the **demand baseline** for randomising scenario signals. See [SCENARIO_GENERATION.md](SCENARIO_GENERATION.md) for details.

---

## Example Rows

```
StockCode | Description                        | InvoiceDay | units_sold | revenue
----------|------------------------------------|------------|------------|--------
10002     | INFLATABLE POLITICAL GLOBE         | 2010-12-01 | 60         | 51.00
10002     | INFLATABLE POLITICAL GLOBE         | 2010-12-02 | 1          | 0.85
85123A    | WHITE HANGING HEART T-LIGHT HOLDER | 2010-12-01 | 294        | 749.70
```

---

## What This File Is Used For

| Downstream Use | How `product_daily.csv` Is Used |
|---|---|
| Scenario generation | Average daily demand per SKU → baseline for demand randomisation |
| EDA notebook (`eda_product_daily.ipynb`) | Demand distribution, ABC analysis, CV, shortage/overstock risk scores, time-series plots |
| Demand classification | High / Medium / Low / Irregular demand segments |

---

## Relationship to Other Files

```
Inventory_Dataset.xlsx
        ↓  (load_transactions)
transactions.csv       ← one row per invoice line item
        ↓  (build_product_daily: filter Qty > 0, group by SKU + day)
product_daily.csv      ← one row per product per day
        ↓  (generate_scenarios: avg demand per SKU, randomise signals, label)
scenarios.csv          ← 400 labeled supply chain scenarios → ChromaDB
```

---

## Running the Pipeline

```bash
# Generate both transactions.csv and product_daily.csv in one command
python3 -m src.data.prepare --format csv
```

**Prerequisite:** `Inventory_Dataset.xlsx` must be present in the project root.

---

## File Reference

| File | Role |
|---|---|
| [src/data/prepare.py](../src/data/prepare.py) | Preparation script — `build_product_daily()` |
| [src/config.py](../src/config.py) | `PROCESSED_DIR` path |
| [data/processed/product_daily.csv](../data/processed/product_daily.csv) | Output file |
| [data/processed/transactions.csv](../data/processed/transactions.csv) | Input (cleaned transactions) |
| [notebooks/eda_product_daily.ipynb](../notebooks/eda_product_daily.ipynb) | EDA on this file |
| [docs/TRANSACTIONS_DATA.md](TRANSACTIONS_DATA.md) | Documentation for the transactions file |
| [docs/SCENARIO_GENERATION.md](SCENARIO_GENERATION.md) | How product_daily feeds into scenario generation |
