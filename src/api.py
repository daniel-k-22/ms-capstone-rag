"""FastAPI application exposing the supply chain decision engine as an HTTP endpoint."""

from fastapi import FastAPI

from src.decision import generate_decision
from src.schema import DecisionRequest, DecisionResponse

app = FastAPI(title="Self-Healing Supply Chain RAG")


@app.post("/decision", response_model=DecisionResponse)
def decision(request: DecisionRequest) -> DecisionResponse:
    """Accept a decision query and return a structured inventory recommendation.

    The response includes the decision label, confidence, explanation, retrieved
    scenario IDs, feedback usage details, and cost/latency metrics.
    """
    return generate_decision(request)
