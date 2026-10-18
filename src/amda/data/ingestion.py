"""Dataset Ingestion and Cryptographic Hashing."""

from __future__ import annotations
import hashlib
from pathlib import Path
from typing import Tuple, Union, Optional
import pandas as pd


def compute_content_hash(file_path: Union[str, Path], chunk_size: int = 65536) -> str:
    """Computes a SHA-256 checksum of a dataset file for immutable version tracking."""
    p = Path(file_path)
    if not p.exists():
        raise FileNotFoundError(f"Dataset file not found at {p}")

    hasher = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def load_dataset(
    file_path: Union[str, Path],
    nrows: Optional[int] = None,
) -> Tuple[pd.DataFrame, str]:
    """Loads a dataset from CSV or Parquet and returns the DataFrame with its SHA-256 hash."""
    p = Path(file_path)
    if not p.exists():
        raise FileNotFoundError(f"Dataset file not found: {p}")

    content_hash = compute_content_hash(p)

    if p.suffix.lower() == ".csv":
        df = pd.read_csv(p, nrows=nrows)
    elif p.suffix.lower() in (".parquet", ".pq"):
        df = pd.read_parquet(p)
        if nrows is not None:
            df = df.iloc[:nrows]
    else:
        # Default try read_csv
        df = pd.read_csv(p, nrows=nrows)

    return df, content_hash
