"""LLM prompt building, structured output parsing, and provider call logic.

Supports two providers: Ollama (local, free) and OpenAI-compatible APIs (paid).
The module exposes two distinct prompt builders:
  - build_decision_reasoning_prompt: used by the LLM decision path (Path A) to produce
    a structured DECISION / CONFLICT_TYPE / CONFIDENCE / REASON response.
  - build_decision_prompt: legacy prompt used for plain-text explanation generation.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re

import requests

from typing import Optional, List
from src.config import (
    DEFAULT_LLM_MODEL,
    DEFAULT_LLM_PROVIDER,
    LLM_PRICING,
    OLLAMA_BASE_URL,
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
)


@dataclass
class LLMResult:
    """Raw result returned by an LLM provider call."""

    text: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float


def build_decision_prompt(
    query: str,
    scenario: dict,
    decision: str,
    confidence: float,
    conflict_type: str,
    decision_reason: str,
    retrieved_ids: list[str],
    retrieved_context: Optional[List[str]] = None,
) -> str:
    """Build a plain-text explanation prompt from an already-determined decision.

    Used to generate a business-friendly narrative after the decision label has been
    chosen by another mechanism. The LLM is instructed not to change the decision label.

    Args:
        query: The original user question.
        scenario: Primary retrieved scenario as a dict.
        decision: The decision label already selected.
        confidence: Confidence score for the decision.
        conflict_type: Conflict type identified for the query.
        decision_reason: Technical reason string from the decision engine.
        retrieved_ids: Scenario IDs that were retrieved.
        retrieved_context: Optional list of RAG context strings.

    Returns:
        A formatted prompt string ready to send to an LLM.
    """
    context_block = "\n".join(f"- {item}" for item in (retrieved_context or []))
    return f"""
You are a supply chain decision-support assistant.

Use only the facts provided below. Do not change the final decision label.

User question:
{query}

Retrieved scenario IDs:
{", ".join(retrieved_ids)}

Retrieved RAG context:
{context_block}

Primary scenario facts:
- SKU: {scenario["stock_code"]}
- Product: {scenario["description"]}
- Forecast demand: {scenario["forecast_demand"]} units
- Inventory level: {scenario["inventory_level"]} units
- Supplier status: {scenario["supplier_status"]}
- Lead time: {scenario["lead_time_days"]} days
- Conflict type: {conflict_type}
- Final decision label: {decision}
- Confidence: {confidence}
- Decision reason: {decision_reason}

Write a concise business explanation for an inventory planner.
Include:
1. the recommended action,
2. the demand/inventory/supplier trade-off,
3. one practical next step.

Keep the explanation under 130 words.
""".strip()


def generate_llm_explanation(
    prompt: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> LLMResult:
    """Send a prompt to the configured LLM provider and return the raw result.

    Args:
        prompt: The full prompt string to send.
        provider: LLM provider name — 'ollama' or 'openai'. Falls back to DEFAULT_LLM_PROVIDER.
        model: Model name to use. Falls back to DEFAULT_LLM_MODEL.

    Returns:
        An LLMResult containing the generated text and token usage.

    Raises:
        RuntimeError: If provider is 'none'.
        ValueError: If the provider name is not recognised.
    """
    selected_provider = (provider or DEFAULT_LLM_PROVIDER or "none").lower()
    selected_model = model or DEFAULT_LLM_MODEL

    if selected_provider == "none":
        raise RuntimeError("No LLM provider selected.")
    if selected_provider == "ollama":
        return _call_ollama(prompt, selected_model)
    if selected_provider == "openai":
        return _call_openai_compatible(prompt, selected_model)

    raise ValueError(f"Unsupported LLM provider: {selected_provider}")


def estimate_cost(provider: str, model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Calculate the estimated USD cost for a provider/model token usage pair.

    Args:
        provider: Provider name, e.g. 'openai'.
        model: Model name, e.g. 'gpt-4.1-nano'.
        prompt_tokens: Number of input tokens consumed.
        completion_tokens: Number of output tokens generated.

    Returns:
        Estimated cost in USD rounded to 8 decimal places.
    """
    key = provider if provider in {"none", "ollama"} else f"{provider}:{model}"
    pricing = LLM_PRICING.get(key, {"input": 0.0, "output": 0.0})
    input_cost = prompt_tokens * pricing["input"] / 1_000_000
    output_cost = completion_tokens * pricing["output"] / 1_000_000
    return round(input_cost + output_cost, 8)


def estimate_tokens(text: str) -> int:
    """Approximate token count for providers that do not return usage metadata."""
    return max(1, len(re.findall(r"\S+", text)))


VALID_CONFLICT_TYPES = [
    "shortage_risk",
    "demand_supply_conflict",
    "overstock_risk",
    "supplier_uncertainty",
    "mixed_signal",
    "balanced",
]


def build_decision_reasoning_prompt(
    query: str,
    retrieved_cases: list[dict],
    feedback_contexts: list[str],
    valid_labels: list[str],
) -> str:
    """Build the structured reasoning prompt used by the LLM decision path (Path A).

    The prompt contains the user query, all retrieved scenario cases with their signals
    and decision labels, relevant past feedback corrections, and the list of valid labels.
    The LLM is instructed to output a structured DECISION / CONFLICT_TYPE / CONFIDENCE /
    REASON response that can be parsed by parse_llm_decision.

    Args:
        query: The user's natural-language decision question.
        retrieved_cases: List of scenario row dicts from the retrieved DataFrame.
        feedback_contexts: List of feedback memory document strings.
        valid_labels: List of valid DecisionLabel string values.

    Returns:
        A formatted prompt string ready to send to an LLM.
    """
    cases_block = ""
    for i, case in enumerate(retrieved_cases, 1):
        score = case.get("rag_score") or case.get("score") or "N/A"
        cases_block += (
            f"\nCase {i}: {case.get('scenario_id')} | SKU {case.get('stock_code')} | {case.get('description')}\n"
            f"  Forecast demand: {case.get('forecast_demand')} units | Inventory: {case.get('inventory_level')} units\n"
            f"  Supplier status: {case.get('supplier_status')} | Lead time: {case.get('lead_time_days')} days\n"
            f"  Conflict type: {case.get('conflict_type')} | Decision label: {case.get('expected_decision')}\n"
            f"  Retrieval score: {score}\n"
        )

    feedback_block = (
        "\n".join(f"- {ctx}" for ctx in feedback_contexts)
        if feedback_contexts
        else "No past corrections available."
    )

    labels_str = ", ".join(valid_labels)
    conflicts_str = ", ".join(VALID_CONFLICT_TYPES)

    return f"""You are a supply chain decision-support system.

Analyze the user query and the retrieved similar supply chain cases below, then make a reasoned inventory decision.

User query:
{query}

Retrieved similar supply chain cases:
{cases_block}

Past planner feedback corrections (what planners fixed in similar situations):
{feedback_block}

Your task:
- Read each retrieved case and its decision label carefully.
- Consider demand, inventory, supplier status, lead time, and conflict type signals.
- Use past feedback corrections to avoid repeating known mistakes.
- Choose the decision label that best fits this specific situation.

Valid decision labels: {labels_str}
Valid conflict types: {conflicts_str}

Respond in EXACTLY this format with no other text:

DECISION: <label>
CONFLICT_TYPE: <conflict>
CONFIDENCE: <number between 0.55 and 0.95>
REASON: <2-3 sentences referencing the retrieved cases and any feedback corrections>""".strip()


def parse_llm_decision(
    text: str,
    valid_labels: list[str],
    valid_conflicts: list[str],
) -> Optional[dict]:
    """Parse the structured LLM output from build_decision_reasoning_prompt.

    Extracts DECISION, CONFLICT_TYPE, CONFIDENCE, and REASON fields using regex.
    Returns None if any required field is missing or the decision label is invalid,
    which triggers an automatic fallback to the case-based decision path.

    Args:
        text: Raw LLM response text.
        valid_labels: Accepted decision label strings.
        valid_conflicts: Accepted conflict type strings.

    Returns:
        A dict with keys 'decision', 'conflict_type', 'confidence', 'reason',
        or None if parsing fails.
    """
    decision_match = re.search(r"DECISION:\s*([a-z_]+)", text)
    conflict_match = re.search(r"CONFLICT_TYPE:\s*([a-z_]+)", text)
    confidence_match = re.search(r"CONFIDENCE:\s*([0-9.]+)", text)
    reason_match = re.search(r"REASON:\s*(.+)", text, re.DOTALL)

    if not (decision_match and conflict_match and confidence_match and reason_match):
        return None

    decision = decision_match.group(1).strip()
    conflict = conflict_match.group(1).strip()

    if decision not in valid_labels:
        return None

    try:
        confidence = float(confidence_match.group(1))
        confidence = min(0.95, max(0.55, confidence))
    except ValueError:
        return None

    reason = reason_match.group(1).strip()

    return {
        "decision": decision,
        "conflict_type": conflict if conflict in valid_conflicts else "mixed_signal",
        "confidence": confidence,
        "reason": reason,
    }


def _call_ollama(prompt: str, model: str) -> LLMResult:
    """Send a prompt to a locally running Ollama instance and return the result.

    Args:
        prompt: Full prompt string.
        model: Ollama model name, e.g. 'llama3.1:8b'.

    Returns:
        LLMResult with text, token counts, and zero cost.
    """
    response = requests.post(
        f"{OLLAMA_BASE_URL}/api/generate",
        json={
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2},
        },
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    text = payload.get("response", "").strip()
    prompt_tokens = int(payload.get("prompt_eval_count") or estimate_tokens(prompt))
    completion_tokens = int(payload.get("eval_count") or estimate_tokens(text))
    return LLMResult(
        text=text,
        provider="ollama",
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        estimated_cost_usd=0.0,
    )


def _call_openai_compatible(prompt: str, model: str) -> LLMResult:
    """Send a prompt to an OpenAI-compatible chat completions endpoint and return the result.

    Args:
        prompt: Full prompt string, sent as the user message.
        model: Model name, e.g. 'gpt-4.1-nano'.

    Returns:
        LLMResult with text, token counts, and estimated cost in USD.

    Raises:
        RuntimeError: If OPENAI_API_KEY is not set.
    """
    if not OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is required for provider='openai'.")

    response = requests.post(
        f"{OPENAI_BASE_URL}/chat/completions",
        headers={
            "Authorization": f"Bearer {OPENAI_API_KEY}",
            "Content-Type": "application/json",
        },
        data=json.dumps(
            {
                "model": model,
                "messages": [
                    {
                        "role": "system",
                        "content": "You write concise, factual supply chain decision explanations.",
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2,
            }
        ),
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    text = payload["choices"][0]["message"]["content"].strip()
    usage = payload.get("usage", {})
    prompt_tokens = int(usage.get("prompt_tokens") or estimate_tokens(prompt))
    completion_tokens = int(usage.get("completion_tokens") or estimate_tokens(text))
    return LLMResult(
        text=text,
        provider="openai",
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        estimated_cost_usd=estimate_cost("openai", model, prompt_tokens, completion_tokens),
    )
