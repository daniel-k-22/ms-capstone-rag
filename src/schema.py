"""Pydantic models and enumerations shared across the decision pipeline."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class SupplierStatus(str, Enum):
    """Possible supplier availability states for a supply chain scenario."""

    NORMAL = "normal"
    DELAYED = "delayed"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"


class DecisionLabel(str, Enum):
    """Inventory decision actions the system can recommend."""

    REORDER_NOW = "reorder_now"
    MODERATE_REORDER = "moderate_reorder"
    HOLD = "hold"
    REDUCE_INVENTORY = "reduce_inventory"
    INVESTIGATE = "investigate"


class Scenario(BaseModel):
    """A single synthetic supply chain decision scenario used for RAG indexing and evaluation."""

    scenario_id: str
    stock_code: str
    description: str
    forecast_demand: float
    inventory_level: float
    supplier_status: SupplierStatus
    lead_time_days: int
    conflict_type: str
    expected_decision: DecisionLabel
    expected_reason: str


class DecisionRequest(BaseModel):
    """Input payload for a decision query submitted via the API or decision engine."""

    query: str
    stock_code: Optional[str] = None
    top_k: int = Field(default=5, ge=1, le=10)
    use_rag: bool = True
    use_feedback: bool = True
    use_llm: bool = True
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None


class DecisionResponse(BaseModel):
    """Structured output returned by the decision engine for a single query."""

    decision: DecisionLabel
    confidence: float
    conflict_type: str
    explanation: str
    explanation_source: str = "rag"
    retrieved_ids: list[str]
    retrieval_method: str = "keyword"
    retrieved_context: list[str] = []
    feedback_used: bool = False
    feedback_context: list[str] = []
    self_healing_action: str = "none"
    latency_ms: float
    estimated_cost_usd: float = 0.0
    llm_provider: str = "none"
    llm_model: str = "none"
