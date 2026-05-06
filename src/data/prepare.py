"""Data preparation pipeline for the UCI Online Retail dataset.

Reads Inventory_Dataset.xlsx, cleans and type-converts the raw transaction records,
and produces two processed files:
  - transactions.parquet  — one row per invoice line item
  - product_daily.parquet — daily aggregated sales per product

Run:
    python3 -m src.data.prepare --format parquet
"""

import pandas as pd

from src.config import PROCESSED_DIR, RAW_DATA_PATH
from src.data.storage import save_processed


def load_transactions() -> pd.DataFrame:
    """Read and clean the raw Excel transaction file.

    Drops rows with missing product descriptions, converts ID columns to strings,
    computes a Revenue column, and parses InvoiceDate to datetime.

    Returns:
        A cleaned DataFrame of individual transaction line items.
    """
    df = pd.read_excel(RAW_DATA_PATH)
    df = df.dropna(subset=["Description"])
    df["InvoiceNo"] = df["InvoiceNo"].astype(str)
    df["StockCode"] = df["StockCode"].astype(str)
    df["Description"] = df["Description"].astype(str).str.strip()
    df["Revenue"] = df["Quantity"] * df["UnitPrice"]
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    df["InvoiceDay"] = df["InvoiceDate"].dt.date
    return df


def build_product_daily(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate positive-quantity transactions into daily product sales summaries.

    Returns totals per StockCode per InvoiceDay, dropping returns (Quantity <= 0).

    Args:
        df: Cleaned transactions DataFrame from load_transactions.

    Returns:
        A DataFrame with columns StockCode, Description, InvoiceDay,
        units_sold, and revenue.
    """
    sales = df[df["Quantity"] > 0].copy()
    daily = (
        sales.groupby(["StockCode", "Description", "InvoiceDay"], as_index=False)
        .agg(units_sold=("Quantity", "sum"), revenue=("Revenue", "sum"))
        .sort_values(["StockCode", "InvoiceDay"])
    )
    return daily


def main(file_format: str = "parquet") -> None:
    """Run the full data preparation pipeline and save the output files.

    Args:
        file_format: Output format — 'parquet' (default) or 'csv'.
    """
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    transactions = load_transactions()
    daily = build_product_daily(transactions)

    transactions_path = save_processed(transactions, "transactions", file_format)
    daily_path = save_processed(daily, "product_daily", file_format)

    print(f"Wrote {len(transactions):,} transactions and {len(daily):,} daily product rows.")
    print(f"Transactions: {transactions_path}")
    print(f"Product daily: {daily_path}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Prepare Online Retail data.")
    parser.add_argument("--format", choices=["parquet", "csv"], default="parquet")
    args = parser.parse_args()
    main(file_format=args.format)
