"""Feedback storage, retrieval, and self-healing decision adjustment.

Planner corrections are persisted in a local SQLite database. Each correction is
converted to a plain-text document and searched via TF-IDF cosine similarity when
a new query arrives. Corrections can be passed as context to the LLM (Path A) or
used to override the case-based decision (Path B).
"""

from __future__ import annotations

from datetime import datetime, timezone
import sqlite3
from typing import Optional, Union

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.config import FEEDBACK_DB_PATH
from src.schema import DecisionLabel


def init_feedback_store() -> None:
    """Create the feedback SQLite table and add any missing optional columns.

    Safe to call multiple times — uses CREATE TABLE IF NOT EXISTS and ALTER TABLE
    only when a column does not already exist.
    """
    FEEDBACK_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(FEEDBACK_DB_PATH)) as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS feedback (
                feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT,
                query TEXT,
                retrieved_ids TEXT,
                system_decision TEXT,
                correct_decision TEXT,
                feedback TEXT,
                latency_ms DOUBLE,
                cost_usd DOUBLE
            )
            """
        )
        existing_columns = {
            row[1] for row in con.execute("PRAGMA table_info(feedback)").fetchall()
        }
        optional_columns = {
            "stock_code": "TEXT",
            "conflict_type": "TEXT",
            "retrieval_method": "TEXT",
        }
        for column, column_type in optional_columns.items():
            if column not in existing_columns:
                con.execute(f"ALTER TABLE feedback ADD COLUMN {column} {column_type}")


def record_feedback(
    query: str,
    retrieved_ids: list[str],
    system_decision: str,
    correct_decision: str,
    feedback: str,
    latency_ms: float,
    cost_usd: float,
    stock_code: Optional[str] = None,
    conflict_type: Optional[str] = None,
    retrieval_method: Optional[str] = None,
) -> None:
    """Insert one planner correction record into the feedback store.

    Args:
        query: The original user question.
        retrieved_ids: Scenario IDs that were retrieved for this query.
        system_decision: The decision label the system produced.
        correct_decision: The label the planner says is correct.
        feedback: Plain-English explanation of the correction.
        latency_ms: Response time for the original decision in milliseconds.
        cost_usd: Estimated LLM cost for the original decision.
        stock_code: Product identifier, if known.
        conflict_type: Conflict type label for this query, if known.
        retrieval_method: Retrieval method used, e.g. 'rag_chromadb'.
    """
    init_feedback_store()
    with sqlite3.connect(str(FEEDBACK_DB_PATH)) as con:
        con.execute(
            """
            INSERT INTO feedback (
                created_at, query, retrieved_ids, system_decision, correct_decision,
                feedback, latency_ms, cost_usd, stock_code, conflict_type, retrieval_method
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(),
                query,
                ",".join(retrieved_ids),
                system_decision,
                correct_decision,
                feedback,
                latency_ms,
                cost_usd,
                stock_code,
                conflict_type,
                retrieval_method,
            ),
        )


def load_feedback() -> pd.DataFrame:
    """Load all feedback records from SQLite, ordered by feedback_id."""
    init_feedback_store()
    with sqlite3.connect(str(FEEDBACK_DB_PATH)) as con:
        return pd.read_sql_query("SELECT * FROM feedback ORDER BY feedback_id", con)


def clear_feedback() -> None:
    """Delete all rows from the feedback table without dropping the table."""
    init_feedback_store()
    with sqlite3.connect(str(FEEDBACK_DB_PATH)) as con:
        con.execute("DELETE FROM feedback")


def feedback_to_document(row: Union[pd.Series, dict]) -> str:
    """Convert a feedback record into a plain-text document for TF-IDF indexing."""
    data = dict(row)
    return (
        f"Feedback memory {data.get('feedback_id')}. "
        f"Query: {data.get('query')}. "
        f"Stock code: {data.get('stock_code')}. "
        f"Conflict type: {data.get('conflict_type')}. "
        f"Retrieved scenarios: {data.get('retrieved_ids')}. "
        f"System decision was {data.get('system_decision')}. "
        f"Correct decision is {data.get('correct_decision')}. "
        f"Planner feedback: {data.get('feedback')}."
    )


def retrieve_feedback_memories(
    query: str,
    stock_code: Optional[str] = None,
    top_k: int = 3,
) -> tuple[pd.DataFrame, list[str], list[float]]:
    """Retrieve the most relevant feedback corrections for a query using TF-IDF similarity.

    Scores for records matching the provided stock code receive a +0.35 boost.
    Used by Path A to build LLM context and by RAG retrieval for score boosting.

    Args:
        query: The user's natural-language decision question.
        stock_code: Optional product identifier for boosting exact matches.
        top_k: Maximum number of feedback records to return.

    Returns:
        A tuple of (feedback_df, document_strings, similarity_scores).
        Returns empty structures if no feedback records exist.
    """
    feedback = load_feedback()
    if feedback.empty:
        return feedback, [], []

    documents = [feedback_to_document(row) for _, row in feedback.iterrows()]
    vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
    matrix = vectorizer.fit_transform(documents)
    query_text = f"{query} SKU {stock_code or ''}".strip()
    query_vector = vectorizer.transform([query_text])
    scores = cosine_similarity(query_vector, matrix).flatten()

    if stock_code and "stock_code" in feedback.columns:
        stock_matches = feedback["stock_code"].fillna("").astype(str) == str(stock_code)
        scores = scores.copy()
        scores[stock_matches.to_numpy()] += 0.35

    top_indices = scores.argsort()[::-1][:top_k]
    retrieved = feedback.iloc[top_indices].copy()
    retrieved["feedback_score"] = scores[top_indices]
    contexts = [documents[i] for i in top_indices]
    return retrieved, contexts, [round(float(scores[i]), 4) for i in top_indices]


def recommend_decision_from_feedback(
    query: str,
    stock_code: Optional[str],
    conflict_type: str,
    current_decision: str,
    min_score: float = 0.12,
) -> tuple:
    """Check whether a stored correction should override the current case-based decision.

    Retrieves similar feedback memories, filters to those above the similarity threshold,
    narrows to the same conflict type if possible, and returns the most common correction
    for the current decision label.

    Args:
        query: The user's natural-language decision question.
        stock_code: Optional product identifier.
        conflict_type: The conflict type identified by the case-based path.
        current_decision: The decision label selected by weighted voting.
        min_score: Minimum TF-IDF similarity score to consider a correction relevant.

    Returns:
        A tuple of (recommended_label_or_None, action_reason_string, context_documents).
    """
    memories, contexts, scores = retrieve_feedback_memories(query, stock_code=stock_code, top_k=5)
    if memories.empty:
        return None, "no_feedback", []

    candidates = memories.copy()
    candidates["score"] = scores
    candidates = candidates[candidates["score"] >= min_score]
    candidate_contexts = [
        context for context, score in zip(contexts, scores) if score >= min_score
    ]
    if "conflict_type" in candidates.columns:
        same_conflict = candidates["conflict_type"].fillna("") == conflict_type
        if same_conflict.any():
            candidates = candidates[same_conflict]

    corrections = candidates[
        (candidates["system_decision"] == current_decision)
        & (candidates["correct_decision"].notna())
        & (candidates["correct_decision"] != "")
    ]
    if corrections.empty:
        return None, "no_matching_correction", candidate_contexts

    recommended = corrections["correct_decision"].mode().iloc[0]
    valid_labels = {label.value for label in DecisionLabel}
    if recommended not in valid_labels:
        return None, "invalid_feedback_label", candidate_contexts

    reason = (
        f"feedback_override: {len(corrections)} similar correction(s) changed "
        f"{current_decision} to {recommended}."
    )
    return recommended, reason, candidate_contexts
