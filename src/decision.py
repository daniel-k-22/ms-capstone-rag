"""Live decision engine implementing the two-path RAG decision pipeline.

Path A — true RAG (DEFAULT): ChromaDB retrieves the top-k most similar scenario
cases and any relevant feedback corrections, which are passed as context to an LLM.
The LLM reasons across the retrieved evidence and generates a structured decision
(label, conflict type, confidence, reason). Fires when use_llm=True and an LLM
provider is configured. explanation_source is set to 'llm_decision'.

Path B — case-based fallback (AUTOMATIC): When no LLM provider is configured or
the LLM call/parse fails, the engine falls back to weighted voting over the retrieved
case labels. Feedback memory can override the voted decision. explanation_source is
set to 'rag' or 'rag_feedback'. Path B is a fallback, not the intended default.
"""

from __future__ import annotations

import time
from typing import Optional
import pandas as pd

from src.data.storage import load_processed
from src.feedback import recommend_decision_from_feedback, retrieve_feedback_memories
from src.llm import (
    VALID_CONFLICT_TYPES,
    build_decision_reasoning_prompt,
    generate_llm_explanation,
    parse_llm_decision,
)
from src.rag import retrieve_with_rag
from src.schema import DecisionLabel, DecisionRequest, DecisionResponse


def load_scenarios() -> pd.DataFrame:
    """Load the processed scenarios file, raising a clear error if it is missing."""
    try:
        return load_processed("scenarios")
    except FileNotFoundError as exc:
        raise FileNotFoundError("Run python -m src.data.generate_scenarios first.") from exc


def retrieve(request: DecisionRequest, scenarios: pd.DataFrame) -> pd.DataFrame:
    """Retrieve the top-k scenarios using keyword matching when RAG is disabled.

    Matches query terms against product descriptions and sorts by match count
    and forecast demand. Falls back to stock code lookup when provided.

    Args:
        request: The incoming decision request.
        scenarios: Full scenarios DataFrame.

    Returns:
        A DataFrame slice containing the top-k matched scenarios.
    """
    if request.stock_code:
        matched = scenarios[scenarios["stock_code"] == request.stock_code]
        if not matched.empty:
            return matched.head(request.top_k)

    query_terms = set(request.query.lower().split())
    scored = scenarios.copy()
    scored["score"] = scored["description"].str.lower().apply(
        lambda text: len(query_terms.intersection(text.split()))
    )
    return scored.sort_values(["score", "forecast_demand"], ascending=False).head(request.top_k)


def retrieve_context(
    request: DecisionRequest, scenarios: pd.DataFrame
) -> tuple[pd.DataFrame, list[str], str]:
    """Route retrieval to ChromaDB RAG or keyword fallback based on request settings.

    Args:
        request: The incoming decision request.
        scenarios: Full scenarios DataFrame.

    Returns:
        A tuple of (retrieved_df, context_strings, retrieval_method_name).
    """
    if request.use_rag:
        retrieved, contexts, scores = retrieve_with_rag(
            query=request.query,
            scenarios=scenarios,
            stock_code=request.stock_code,
            top_k=request.top_k,
            use_feedback=request.use_feedback,
        )
        scored_contexts = [f"{context} Retrieval score: {score}." for context, score in zip(contexts, scores)]
        scored_contexts.extend(contexts[len(scores):])
        return retrieved, scored_contexts, "rag_chromadb"

    retrieved = retrieve(request, scenarios)
    contexts = [
        (
            f"Scenario {row['scenario_id']}. SKU {row['stock_code']}. Product {row['description']}. "
            f"Forecast demand {row['forecast_demand']}. Inventory {row['inventory_level']}. "
            f"Supplier {row['supplier_status']}. Decision {row['expected_decision']}."
        )
        for _, row in retrieved.iterrows()
    ]
    return retrieved, contexts, "keyword"


def decide_from_retrieved_cases(
    retrieved: pd.DataFrame,
) -> tuple[DecisionLabel, str, str, float]:
    """Select a decision by weighted voting over the retrieved scenario case labels.

    Each case is weighted by its retrieval score plus a rank-based weight (1/rank).
    The decision label and conflict type with the highest total weight are selected.
    Confidence is the winning label's weight share, clamped to [0.55, 0.94].

    Args:
        retrieved: DataFrame of retrieved scenarios with rag_score or score column.

    Returns:
        A tuple of (DecisionLabel, conflict_type, reason_string, confidence).
    """
    decision_scores: dict[str, float] = {}
    conflict_scores: dict[str, float] = {}

    for rank, (_, row) in enumerate(retrieved.iterrows(), start=1):
        retrieval_score = float(row.get("rag_score", row.get("score", 0.0)) or 0.0)
        rank_weight = 1.0 / rank
        weight = retrieval_score + rank_weight

        decision_label = str(row["expected_decision"])
        conflict_type = str(row["conflict_type"])
        decision_scores[decision_label] = decision_scores.get(decision_label, 0.0) + weight
        conflict_scores[conflict_type] = conflict_scores.get(conflict_type, 0.0) + weight

    selected_decision = max(decision_scores, key=decision_scores.get)
    selected_conflict = max(conflict_scores, key=conflict_scores.get)
    total_weight = sum(decision_scores.values()) or 1.0
    confidence = min(0.94, max(0.55, decision_scores[selected_decision] / total_weight))

    primary = retrieved.iloc[0]
    reason = (
        "RAG case-based decision selected from retrieved scenario evidence. "
        f"The strongest retrieved case was {primary['scenario_id']} for SKU {primary['stock_code']} "
        f"with expected decision {primary['expected_decision']} and conflict type {primary['conflict_type']}. "
        f"Weighted retrieved decisions: {decision_scores}."
    )
    return DecisionLabel(selected_decision), selected_conflict, reason, confidence


def generate_decision(request: DecisionRequest) -> DecisionResponse:
    """Run the full decision pipeline and return a structured recommendation.

    Attempts Path A (LLM decision) when use_llm=True and a provider is configured.
    Falls back to Path B (case-based weighted voting + feedback override) if the LLM
    is not configured, the call fails, or the output cannot be parsed.

    Args:
        request: The incoming decision request including query, flags, and LLM settings.

    Returns:
        A DecisionResponse with the decision label, confidence, explanation, retrieved
        scenario IDs, feedback details, latency, and cost.
    """
    started = time.perf_counter()
    scenarios = load_scenarios()
    retrieved, retrieved_context, retrieval_method = retrieve_context(request, scenarios)
    primary = retrieved.iloc[0]

    decision: Optional[DecisionLabel] = None
    conflict: Optional[str] = None
    reason: Optional[str] = None
    confidence: Optional[float] = None
    feedback_used = False
    feedback_contexts: list[str] = []
    self_healing_action = "none"
    explanation_source = "rag"
    estimated_cost_usd = 0.0
    llm_provider = request.llm_provider or "none"
    llm_model = request.llm_model or "none"

    # Retrieve feedback memories to give the LLM correction context
    if request.use_feedback:
        _, feedback_contexts, _ = retrieve_feedback_memories(
            query=request.query,
            stock_code=str(primary["stock_code"]),
            top_k=3,
        )

    # --- Path A: LLM-based decision (true RAG — retrieval + generation) ---
    # The LLM reads the retrieved cases and feedback, then reasons to a decision.
    if request.use_llm and (request.llm_provider or "none").lower() != "none":
        valid_labels = [label.value for label in DecisionLabel]
        prompt = build_decision_reasoning_prompt(
            query=request.query,
            retrieved_cases=retrieved.to_dict("records"),
            feedback_contexts=feedback_contexts,
            valid_labels=valid_labels,
        )
        try:
            llm_result = generate_llm_explanation(
                prompt,
                provider=request.llm_provider,
                model=request.llm_model,
            )
            parsed = parse_llm_decision(llm_result.text, valid_labels, VALID_CONFLICT_TYPES)
            if parsed:
                decision = DecisionLabel(parsed["decision"])
                conflict = parsed["conflict_type"]
                confidence = parsed["confidence"]
                reason = parsed["reason"]
                estimated_cost_usd = llm_result.estimated_cost_usd
                llm_provider = llm_result.provider
                llm_model = llm_result.model
                explanation_source = "llm_decision"
                feedback_used = bool(feedback_contexts)
                if feedback_used:
                    self_healing_action = "feedback_informed_llm_decision"
        except Exception as exc:
            reason = f"LLM decision failed ({exc}), falling back to case-based."

    # --- Path B: case-based fallback — weighted voting over retrieved case labels ---
    # Runs automatically when no provider is configured or LLM call/parse failed.
    if decision is None:
        decision, conflict, reason, confidence = decide_from_retrieved_cases(retrieved)
        explanation_source = "rag"

        if request.use_feedback:
            recommended, feedback_reason, feedback_contexts = recommend_decision_from_feedback(
                query=request.query,
                stock_code=str(primary["stock_code"]),
                conflict_type=conflict,
                current_decision=decision.value,
            )
            if recommended and recommended != decision.value:
                decision = DecisionLabel(recommended)
                reason = f"{reason} Self-healing feedback adjustment applied: {feedback_reason}"
                feedback_used = True
                self_healing_action = feedback_reason
                explanation_source = "rag_feedback"

        if feedback_used:
            confidence = min(0.93, confidence + 0.05)

    explanation = (
        f"For SKU {primary['stock_code']} ({primary['description']}), forecast demand is "
        f"{primary['forecast_demand']} units and inventory is {primary['inventory_level']} units. "
        f"Supplier status is {primary['supplier_status']} with {primary['lead_time_days']} days lead time. "
        f"Recommendation: {decision.value}. {reason}"
    )

    latency_ms = (time.perf_counter() - started) * 1000
    return DecisionResponse(
        decision=DecisionLabel(decision),
        confidence=round(confidence, 2),
        conflict_type=conflict,
        explanation=explanation,
        explanation_source=explanation_source,
        retrieved_ids=retrieved["scenario_id"].astype(str).tolist(),
        retrieval_method=retrieval_method,
        retrieved_context=retrieved_context,
        feedback_used=feedback_used,
        feedback_context=feedback_contexts,
        self_healing_action=self_healing_action,
        latency_ms=round(latency_ms, 2),
        estimated_cost_usd=estimated_cost_usd,
        llm_provider=llm_provider,
        llm_model=llm_model,
    )
