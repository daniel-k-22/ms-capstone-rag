"""Central configuration for paths, LLM settings, and pricing used across the project."""

from pathlib import Path
import os

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DATA_PATH = PROJECT_ROOT / "Inventory_Dataset.xlsx"
DATA_DIR = PROJECT_ROOT / "data"
PROCESSED_DIR = DATA_DIR / "processed"
RAG_DIR = DATA_DIR / "rag"
CHROMA_PATH = RAG_DIR / "chroma"
CHROMA_COLLECTION_NAME = "supply_chain_scenarios"
DUCKDB_PATH = DATA_DIR / "supply_chain.duckdb"
FEEDBACK_DB_PATH = DATA_DIR / "feedback.sqlite"

DEFAULT_TOP_K = 5
DEFAULT_DATA_FORMAT = "parquet"

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")

DEFAULT_LLM_PROVIDER = os.getenv("LLM_PROVIDER", "none")
DEFAULT_LLM_MODEL = os.getenv("LLM_MODEL", "llama3.1:8b")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

# Approximate public list prices in USD per 1M tokens. Update these before final reporting.
LLM_PRICING = {
    "none": {"input": 0.0, "output": 0.0},
    "ollama": {"input": 0.0, "output": 0.0},
    "openai:gpt-4.1-nano": {"input": 0.10, "output": 0.40},
    "openai:gpt-4.1-mini": {"input": 0.40, "output": 1.60},
}
