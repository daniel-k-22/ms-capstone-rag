"""CLI script to convert processed data files between Parquet and CSV formats.

Reads existing processed files (auto-detecting the current format) and writes
them out in the requested target format. Defaults to converting all three core
files: transactions, product_daily, and scenarios.

Run:
    python3 -m src.data.convert_format --format csv
    python3 -m src.data.convert_format --format parquet
    python3 -m src.data.convert_format scenarios --format csv
"""

import argparse

from src.data.storage import load_processed, save_processed


def convert_processed_file(name: str, output_format: str) -> None:
    """Load a processed file in its current format and save it in the target format.

    Args:
        name: Dataset name or filename stem, e.g. 'scenarios'.
        output_format: Target format — 'parquet' or 'csv'.
    """
    df = load_processed(name)
    path = save_processed(df, name, output_format)
    print(f"Wrote {len(df):,} rows to {path}")


def main() -> None:
    """Parse arguments and convert the specified (or all default) processed files."""
    parser = argparse.ArgumentParser(description="Convert processed data files to CSV or Parquet.")
    parser.add_argument(
        "files",
        nargs="*",
        default=["transactions", "product_daily", "scenarios"],
        help="Processed file names to convert. Defaults to all core files.",
    )
    parser.add_argument("--format", choices=["parquet", "csv"], required=True)
    args = parser.parse_args()

    for name in args.files:
        convert_processed_file(name, args.format)


if __name__ == "__main__":
    main()
