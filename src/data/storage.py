"""Utilities for saving and loading processed data files in Parquet or CSV format.

All processed files are stored under PROCESSED_DIR. The format defaults to the
project-level DEFAULT_DATA_FORMAT but can be overridden per call. When a file is
not found in the requested format, load_processed automatically falls back to
whichever supported format exists on disk.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Union
import pandas as pd

from src.config import DEFAULT_DATA_FORMAT, PROCESSED_DIR

SUPPORTED_FORMATS = {"parquet", "csv"}


def normalize_format(file_format: Optional[str] = None) -> str:
    """Normalise a format string to a lowercase extension without a leading dot.

    Args:
        file_format: Format string such as 'parquet', 'csv', or '.csv'.
                     Defaults to DEFAULT_DATA_FORMAT when None.

    Returns:
        A clean lowercase format string, e.g. 'parquet'.

    Raises:
        ValueError: If the format is not in SUPPORTED_FORMATS.
    """
    selected = (file_format or DEFAULT_DATA_FORMAT).lower().strip().lstrip(".")
    if selected not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported data format: {selected}. Use one of: {', '.join(sorted(SUPPORTED_FORMATS))}")
    return selected


def processed_path(name: str, file_format: Optional[str] = None) -> Path:
    """Return the expected file path for a processed dataset.

    Args:
        name: Dataset name or filename stem, e.g. 'scenarios'.
        file_format: Target format; defaults to DEFAULT_DATA_FORMAT.

    Returns:
        Absolute Path to the processed file.
    """
    selected = normalize_format(file_format)
    stem = Path(name).stem
    return PROCESSED_DIR / f"{stem}.{selected}"


def save_processed(df: pd.DataFrame, name: str, file_format: Optional[str] = None) -> Path:
    """Save a DataFrame to the processed data directory in the specified format.

    Args:
        df: DataFrame to persist.
        name: Dataset name used as the filename stem.
        file_format: 'parquet' or 'csv'. Defaults to DEFAULT_DATA_FORMAT.

    Returns:
        The Path where the file was written.

    Raises:
        ValueError: If the resolved file extension is not supported.
    """
    path = processed_path(name, file_format)
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.suffix == ".parquet":
        df.to_parquet(path, index=False)
    elif path.suffix == ".csv":
        df.to_csv(path, index=False)
    else:
        raise ValueError(f"Unsupported output file type: {path.suffix}")

    return path


def load_processed(name: str, file_format: Optional[str] = None) -> pd.DataFrame:
    """Load a processed dataset, falling back to any existing format if the preferred one is missing.

    Args:
        name: Dataset name or filename stem, e.g. 'scenarios'.
        file_format: Preferred format. Falls back automatically when the file does not exist.

    Returns:
        The loaded DataFrame.

    Raises:
        FileNotFoundError: If no file exists for the given name in any supported format.
    """
    path = processed_path(name, file_format)
    if not path.exists():
        fallback = _find_existing_processed_file(name)
        if fallback is None:
            available = ", ".join(list_processed_files()) or "none"
            raise FileNotFoundError(f"Processed file not found: {path}. Available files: {available}")
        path = fallback

    return load_table(path)


def load_table(path: Union[str, Path]) -> pd.DataFrame:
    """Load a Parquet or CSV file from an arbitrary path into a DataFrame.

    Args:
        path: Absolute or relative path to the file.

    Returns:
        The loaded DataFrame.

    Raises:
        ValueError: If the file extension is not .parquet or .csv.
    """
    table_path = Path(path)
    if table_path.suffix == ".parquet":
        return pd.read_parquet(table_path)
    if table_path.suffix == ".csv":
        return pd.read_csv(table_path)
    raise ValueError(f"Unsupported file type: {table_path.suffix}. Use .parquet or .csv.")


def list_processed_files() -> list[str]:
    """Return a sorted list of all processed file names present on disk."""
    files = []
    for file_format in sorted(SUPPORTED_FORMATS):
        files.extend(p.name for p in PROCESSED_DIR.glob(f"*.{file_format}"))
    return sorted(files)


def _find_existing_processed_file(name: str) -> Optional[Path]:
    """Search for an existing processed file for the given name across all supported formats.

    Args:
        name: Dataset name or filename stem.

    Returns:
        The first matching Path found, or None if no file exists.
    """
    stem = Path(name).stem
    for file_format in [DEFAULT_DATA_FORMAT, "parquet", "csv"]:
        candidate = PROCESSED_DIR / f"{stem}.{normalize_format(file_format)}"
        if candidate.exists():
            return candidate
    return None
