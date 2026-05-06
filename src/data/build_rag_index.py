"""CLI script to build the ChromaDB RAG retrieval index from the scenarios file.

Loads the processed scenarios dataset and calls build_rag_index to convert each
scenario into a text document, embed it with HashEmbeddingFunction, and persist
the collection to disk at data/rag/chroma/.

Run:
    python3 -m src.data.build_rag_index
"""

import argparse

from src.data.storage import load_processed
from src.config import CHROMA_PATH
from src.rag import build_rag_index


def main() -> None:
    """Parse arguments, load scenarios, build the ChromaDB index, and report results."""
    parser = argparse.ArgumentParser(description="Build the local RAG retrieval index from scenarios.")
    parser.add_argument("--format", choices=["parquet", "csv"], default=None)
    args = parser.parse_args()

    scenarios = load_processed("scenarios", args.format)
    count = build_rag_index(scenarios)
    print(f"Built ChromaDB RAG index with {count:,} scenario documents.")
    print(f"ChromaDB path: {CHROMA_PATH}")


if __name__ == "__main__":
    main()
