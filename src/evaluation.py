"""Standard evaluation runner for the decision engine.

Iterates over a sample of scenarios, generates a decision for each, and reports
aggregate metrics: decision accuracy, retrieval hit rate, feedback usage, latency,
and estimated cost.

Path A (true RAG — default): requires --llm-provider to be set. LLM reads retrieved
cases and feedback to generate a decision.

Path B (case-based fallback): runs automatically when no provider is configured, or
when --no-llm is passed to force the fallback path for comparison.

Run:
    # Path B only (case-based fallback, no LLM)
    python3 -m src.evaluation --limit 100 --no-llm

    # Path A (true RAG — LLM reads retrieved cases)
    python3 -m src.evaluation --limit 20 --llm-provider ollama --llm-model llama3.1:8b
"""

from __future__ import annotations

from typing import Optional
import pandas as pd

from src.decision import generate_decision
from src.data.storage import load_processed
from src.schema import DecisionRequest


def main(
    limit: int = 100,
    use_rag: bool = True,
    use_feedback: bool = True,
    use_llm: bool = True,
    llm_provider: Optional[str] = None,
    llm_model: Optional[str] = None,
) -> None:
    """Run the evaluation loop and print aggregate metric statistics.

    For each scenario, a decision query is constructed from the product description
    and stock code. The system decision is compared to the expected label, and
    retrieval, feedback, latency, and cost details are recorded.

    Path A (true RAG) fires when use_llm=True and llm_provider is set.
    Path B (case-based fallback) fires automatically when no provider is configured.

    Args:
        limit: Maximum number of scenarios to evaluate.
        use_rag: Whether to use ChromaDB RAG retrieval.
        use_feedback: Whether to use feedback memory.
        use_llm: Whether to attempt LLM decision (Path A). Defaults True; falls back
            to Path B automatically when no provider is configured.
        llm_provider: LLM provider name — 'ollama' or 'openai'.
        llm_model: LLM model name.
    """
    scenarios = load_processed("scenarios").head(limit)
    rows = []
    for _, scenario in scenarios.iterrows():
        response = generate_decision(
            DecisionRequest(
                query=f"Should I reorder {scenario['description']}?",
                stock_code=scenario["stock_code"],
                use_rag=use_rag,
                use_feedback=use_feedback,
                use_llm=use_llm,
                llm_provider=llm_provider,
                llm_model=llm_model,
            )
        )
        rows.append(
            {
                "scenario_id": scenario["scenario_id"],
                "expected_decision": scenario["expected_decision"],
                "system_decision": response.decision.value,
                "is_correct": scenario["expected_decision"] == response.decision.value,
                "latency_ms": response.latency_ms,
                "cost_usd": response.estimated_cost_usd,
                "explanation_source": response.explanation_source,
                "retrieval_method": response.retrieval_method,
                "retrieval_hit": scenario["scenario_id"] in response.retrieved_ids,
                "feedback_used": response.feedback_used,
            }
        )

    results = pd.DataFrame(rows)
    print(results[["is_correct", "retrieval_hit", "feedback_used", "latency_ms", "cost_usd"]].agg(["mean", "max"]).to_string())


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Evaluate the decision engine.")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--no-rag", action="store_true")
    parser.add_argument("--no-feedback", action="store_true")
    parser.add_argument("--no-llm", action="store_true", help="Force Path B (case-based) by disabling LLM.")
    parser.add_argument("--llm-provider", default=None, help="Enable Path A by specifying 'ollama' or 'openai'.")
    parser.add_argument("--llm-model", default=None)
    args = parser.parse_args()
    main(
        limit=args.limit,
        use_rag=not args.no_rag,
        use_feedback=not args.no_feedback,
        use_llm=not args.no_llm,
        llm_provider=args.llm_provider,
        llm_model=args.llm_model,
    )
