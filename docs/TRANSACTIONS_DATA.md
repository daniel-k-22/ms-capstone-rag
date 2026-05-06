# Transactions Dataset — How It Is Built

## Overview

`transactions.csv` is the **cleaned, line-item-level sales record** for the entire Online Retail dataset. It contains one row per product per invoice — meaning if a single invoice ordered 10 different products, that produces 10 rows. This file is the foundation from which everything else in the pipeline is derived.

- **Rows:** ~540,455
- **Columns:** 10
- **Source:** `Inventory_Dataset.xlsx` (UCI Online Retail dataset)
- **Output path:** `data/processed/transactions.csv`

---

## Source Dataset

The raw source is the **UCI Online Retail dataset** — a real transactional dataset from a UK-based gift and homeware retailer. It covers transactions between **December 2010 and December 2011** and contains all invoice lines for both domestic (UK) and international customers.

The raw Excel file (`Inventory_Dataset.xlsx`) is loaded directly without any pre-processing.

---

## Preparation Steps (what `src/data/prepare.py` does)

### Step 1 — Load Raw Excel

```python
df = pd.read_excel("Inventory_Dataset.xlsx")
```

The raw file is read in full — all rows, all columns.

### Step 2 — Drop Rows with Missing Description

```python
df = df.dropna(subset=["Description"])
```

Any row without a product description is removed. These are typically administrative or system entries, not real products.

### Step 3 — Type Conversion

```python
df["InvoiceNo"] = df["InvoiceNo"].astype(str)
df["StockCode"] = df["StockCode"].astype(str)
df["Description"] = df["Description"].astype(str).str.strip()
```

- `InvoiceNo` and `StockCode` are cast to strings to prevent numeric parsing issues (some codes contain letters)
- `Description` is stripped of leading/trailing whitespace

### Step 4 — Add Revenue Column

```python
df["Revenue"] = df["Quantity"] * df["UnitPrice"]
```

Revenue is computed per line item. Note that **returns have negative Quantity**, so their Revenue is also negative.

### Step 5 — Parse and Split Invoice Date

```python
df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
df["InvoiceDay"] = df["InvoiceDate"].dt.date
```

`InvoiceDate` (originally a string) is parsed to a proper datetime. `InvoiceDay` extracts just the date portion (no time), which is used for daily aggregation in `product_daily`.

---

## Column Reference

| Column | Type | Description |
|---|---|---|
| `InvoiceNo` | string | Unique invoice identifier. Invoices prefixed with `C` are cancellations (returns). |
| `StockCode` | string | Product/SKU identifier. Alphanumeric. |
| `Description` | string | Product name, stripped of whitespace. |
| `Quantity` | integer | Units in the line item. **Negative = return/cancellation.** |
| `InvoiceDate` | datetime | Exact timestamp of the transaction. |
| `UnitPrice` | float | Price per unit in GBP (£). |
| `CustomerID` | float | Unique customer identifier. May be NaN for unregistered customers. |
| `Country` | string | Country of the customer. |
| `Revenue` | float | `Quantity × UnitPrice`. Negative for returns. |
| `InvoiceDay` | date | Calendar date extracted from `InvoiceDate` (no time). Used for daily aggregation. |

---

## Key Characteristics

### Returns are kept
Rows with negative `Quantity` (returns/cancellations) are **not removed** from `transactions.csv`. They are present with negative Revenue values. The downstream `product_daily` aggregation filters them out by keeping only `Quantity > 0`.

### No deduplication
Each row represents one distinct invoice line. If the same product appears in two different invoices, it produces two separate rows — this is intentional.

### International transactions included
The dataset covers customers from 38 countries. The `Country` column can be used to filter to UK-only or analyse geographic spread.

### CustomerID can be missing
Not all transactions have a CustomerID. Customers who did not register or were not recorded appear as `NaN`. These rows are kept in `transactions.csv` and are useful for revenue and product analysis even without customer-level linkage.

---

## What This File Is Used For

| Downstream Use | How `transactions.csv` Is Used |
|---|---|
| `product_daily.csv` | Built by filtering and aggregating `transactions.csv` |
| EDA notebook (`eda_transactions.ipynb`) | Full exploratory analysis — RFM, ABC/Pareto, geographic analysis, revenue trends |
| Scenario generation | Indirectly — scenarios are built from `product_daily`, which comes from this file |

---

## Running the Pipeline

```bash
# Generate both transactions.csv and product_daily.csv
python3 -m src.data.prepare --format csv
```

**Prerequisite:** `Inventory_Dataset.xlsx` must be present in the project root.

---

## File Reference

| File | Role |
|---|---|
| [src/data/prepare.py](../src/data/prepare.py) | Preparation script — `load_transactions()` |
| [src/config.py](../src/config.py) | `RAW_DATA_PATH` and `PROCESSED_DIR` paths |
| [data/processed/transactions.csv](../data/processed/transactions.csv) | Output file |
| [notebooks/eda_transactions.ipynb](../notebooks/eda_transactions.ipynb) | EDA on this file |
