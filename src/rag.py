"""ChromaDB-backed RAG retrieval for supply chain scenarios and feedback memories.

Scenarios are converted to plain-text documents, embedded with a sentence-transformer
model (all-MiniLM-L6-v2 by default), and stored in a persistent ChromaDB collection.
At query time, the top-k most similar scenario documents are retrieved and optionally
boosted by relevant feedback corrections.

The sentence-transformer model is downloaded once on first use and cached locally
by the sentence-transformers library. No API key or internet connection is required
after the initial download.
"""

from __future__ import annotations

import chromadb
import pandas as pd
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings
from sentence_transformers import SentenceTransformer

from typing import Optional, Union
from src.config import CHROMA_COLLECTION_NAME, CHROMA_PATH, EMBEDDING_MODEL
from src.feedback import retrieve_feedback_memories


class SentenceTransformerEmbeddingFunction(EmbeddingFunction[Documents]):
    """ChromaDB-compatible embedding function backed by a sentence-transformers model.

    Produces semantically meaningful dense vector representations of text. Unlike
    hash-based embeddings, sentence-transformers capture word meaning and context,
    significantly improving retrieval precision for supply chain scenario matching.

    The model is loaded once per process and reused across all calls.
    Default model: all-MiniLM-L6-v2 (384 dimensions, fast, runs on CPU).
    """

    def __init__(self, model_name: str = EMBEDDING_MODEL):
        """Load the sentence-transformer model.

        Args:
            model_name: HuggingFace model identifier. Downloaded once, then cached locally.
        """
        self._model = SentenceTransformer(model_name)

    def __call__(self, input: Documents) -> Embeddings:
        """Embed a batch of documents and return their normalised vectors.

        Args:
            input: List of text strings to embed.

        Returns:
            List of normalised embedding vectors, one per input document.
        """
        embeddings = self._model.encode(
            list(input),
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return embeddings.tolist()


def get_chroma_client() -> chromadb.PersistentClient:
    """Return a persistent ChromaDB client pointed at the configured CHROMA_PATH."""
    CHROMA_PATH.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(CHROMA_PATH))


def get_embedding_function() -> SentenceTransformerEmbeddingFunction:
    """Return the project embedding function instance."""
    return SentenceTransformerEmbeddingFunction(EMBEDDING_MODEL)


def get_scenario_collection():
    """Return (or create) the ChromaDB collection used to store scenario documents."""
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=CHROMA_COLLECTION_NAME,
        embedding_function=get_embedding_function(),
        metadata={"description": "Supply chain scenario documents for RAG retrieval."},
    )


def scenario_to_document(row: Union[pd.Series, dict]) -> str:
    """Convert a scenario row into a plain-text document suitable for ChromaDB indexing."""
    data = dict(row)
    return (
        f"Scenario {data['scenario_id']}. "
        f"SKU {data['stock_code']}. Product {data['description']}. "
        f"Forecast demand is {data['forecast_demand']} units. "
        f"Inventory level is {data['inventory_level']} units. "
        f"Supplier status is {data['supplier_status']}. "
        f"Lead time is {data['lead_time_days']} days. "
        f"Conflict type is {data['conflict_type']}. "
        f"Expected decision is {data['expected_decision']}. "
        f"Reason: {data['expected_reason']}"
    )


def build_query_text(query: str, stock_code: Optional[str] = None) -> str:
    """Augment a user query with the stock code to improve retrieval specificity."""
    if stock_code:
        return f"{query} SKU {stock_code} stock code {stock_code}"
    return query


def build_rag_index(scenarios: pd.DataFrame) -> int:
    """Index all scenario documents into ChromaDB using sentence-transformer embeddings.

    The existing collection is deleted and recreated on every call to ensure the
    embedding function and stored vectors are always in sync. This is required when
    switching between embedding models — reusing an old collection with a new embedding
    function causes silent retrieval failures due to incompatible vector spaces.

    Args:
        scenarios: DataFrame of synthetic supply chain scenarios.

    Returns:
        The number of scenario documents added to the collection.
    """
    client = get_chroma_client()

    # Delete and recreate so the embedding function is cleanly applied
    try:
        client.delete_collection(CHROMA_COLLECTION_NAME)
    except Exception:
        pass

    collection = client.create_collection(
        name=CHROMA_COLLECTION_NAME,
        embedding_function=get_embedding_function(),
        metadata={"description": "Supply chain scenario documents for RAG retrieval."},
    )

    clean = scenarios.reset_index(drop=True).copy()
    ids = clean["scenario_id"].astype(str).tolist()
    documents = [scenario_to_document(row) for _, row in clean.iterrows()]
    metadatas = [
        {
            "scenario_id": str(row["scenario_id"]),
            "stock_code": str(row["stock_code"]),
            "description": str(row["description"]),
            "conflict_type": str(row["conflict_type"]),
            "expected_decision": str(row["expected_decision"]),
            "row_index": int(index),
        }
        for index, row in clean.iterrows()
    ]

    collection.add(ids=ids, documents=documents, metadatas=metadatas)
    return len(ids)


def retrieve_with_rag(
    query: str,
    scenarios: pd.DataFrame,
    stock_code: Optional[str] = None,
    top_k: int = 5,
    use_feedback: bool = True,
) -> tuple[pd.DataFrame, list[str], list[float]]:
    """Retrieve the top-k most relevant scenarios for a query using ChromaDB similarity search.

    Retrieval scores are boosted for scenarios that share a stock code with the query
    and for scenarios referenced in relevant past feedback corrections.

    Args:
        query: The user's natural-language decision question.
        scenarios: The full scenario DataFrame used to resolve retrieved IDs back to rows.
        stock_code: Optional product identifier to improve precision.
        top_k: Number of scenario cases to return.
        use_feedback: Whether to apply feedback-based score boosting.

    Returns:
        A tuple of (retrieved_scenarios_df, context_documents, retrieval_scores).
    """
    collection = get_scenario_collection()
    if collection.count() == 0:
        build_rag_index(scenarios)

    query_text = build_query_text(query, stock_code)
    query_results = collection.query(
        query_texts=[query_text],
        n_results=max(top_k * 3, top_k),
        include=["documents", "metadatas", "distances"],
    )

    ids = query_results["ids"][0]
    documents = query_results["documents"][0]
    metadatas = query_results["metadatas"][0]
    distances = query_results["distances"][0]

    score_by_id: dict[str, float] = {}
    document_by_id: dict[str, str] = {}
    for scenario_id, document, metadata, distance in zip(ids, documents, metadatas, distances):
        score = 1.0 / (1.0 + float(distance))
        if stock_code and str(metadata.get("stock_code")) == str(stock_code):
            score += 0.25
        score_by_id[str(scenario_id)] = score
        document_by_id[str(scenario_id)] = document

    feedback_contexts: list[str] = []
    if use_feedback:
        feedback_rows, feedback_contexts, feedback_scores = retrieve_feedback_memories(
            query=query,
            stock_code=stock_code,
            top_k=5,
        )
        filtered_feedback = [
            (row, context, score)
            for (_, row), context, score in zip(
                feedback_rows.iterrows(), feedback_contexts, feedback_scores
            )
            if score >= 0.12
        ] if not feedback_rows.empty else []
        feedback_contexts = [context for _, context, _ in filtered_feedback]
        for feedback, _, feedback_score in filtered_feedback:
            for scenario_id in str(feedback.get("retrieved_ids") or "").split(","):
                scenario_id = scenario_id.strip()
                if scenario_id:
                    score_by_id[scenario_id] = score_by_id.get(scenario_id, 0.0) + min(
                        0.30, feedback_score * 0.20 + 0.05
                    )

    ranked_ids = sorted(score_by_id, key=score_by_id.get, reverse=True)[:top_k]
    retrieved = scenarios[scenarios["scenario_id"].astype(str).isin(ranked_ids)].copy()
    order = {scenario_id: index for index, scenario_id in enumerate(ranked_ids)}
    retrieved["rank_order"] = retrieved["scenario_id"].astype(str).map(order)
    retrieved["rag_score"] = retrieved["scenario_id"].astype(str).map(score_by_id)
    retrieved = retrieved.sort_values("rank_order").drop(columns=["rank_order"])

    contexts = [
        document_by_id.get(
            scenario_id,
            scenario_to_document(retrieved[retrieved["scenario_id"].astype(str) == scenario_id].iloc[0]),
        )
        for scenario_id in ranked_ids
    ]
    contexts.extend(feedback_contexts)
    scores = [round(float(score_by_id[scenario_id]), 4) for scenario_id in ranked_ids]
    return retrieved, contexts, scores
