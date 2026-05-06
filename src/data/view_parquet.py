"""CLI script to preview a processed Parquet or CSV file in the terminal.

Prints the file path, shape, column names with dtypes, and the first N rows.
Accepts either a bare filename (resolved relative to data/processed/) or an
absolute path.

Run:
    python3 -m src.data.view_parquet scenarios.parquet --rows 10
    python3 -m src.data.view_parquet scenarios.csv --rows 5
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Union
import pandas as pd

from src.config import PROCESSED_DIR
from src.data.storage import list_processed_files, load_table


def view_data_file(path: Union[str, Path], rows: int = 10) -> pd.DataFrame:
    """Load and print a summary of a processed data file.

    Resolves relative paths against PROCESSED_DIR. Raises FileNotFoundError
    with a list of available files if the path does not exist.

    Args:
        path: Filename (relative to data/processed/) or absolute path.
        rows: Number of preview rows to print.

    Returns:
        The fully loaded DataFrame.
    """
    data_path = Path(path)
    if not data_path.is_absolute():
        data_path = PROCESSED_DIR / data_path

    if not data_path.exists():
        available = list_processed_files()
        raise FileNotFoundError(
            f"Data file not found: {data_path}\n"
            f"Available files: {', '.join(available) if available else 'none'}"
        )

    df = load_table(data_path)
    print(f"\nFile: {data_path}")
    print(f"Shape: {df.shape[0]:,} rows x {df.shape[1]:,} columns")
    print("\nColumns:")
    for column, dtype in df.dtypes.items():
        print(f"  {column}: {dtype}")

    print(f"\nPreview ({rows} rows):")
    print(df.head(rows).to_string(index=False))
    return df


def view_parquet(path: Union[str, Path], rows: int = 10) -> pd.DataFrame:
    """Alias for view_data_file retained for backwards compatibility."""
    return view_data_file(path, rows=rows)


def main() -> None:
    """Parse arguments and display the requested file preview."""
    parser = argparse.ArgumentParser(description="Preview a processed CSV or Parquet file.")
    parser.add_argument(
        "file",
        help="CSV/Parquet filename in data/processed, or an absolute path.",
    )
    parser.add_argument("--rows", type=int, default=10, help="Number of rows to preview.")
    args = parser.parse_args()
    view_data_file(args.file, rows=args.rows)


if __name__ == "__main__":
    main()
