# Conflict-Aware Self-Healing RAG — Business Documentation

**Project:** Conflict-Aware Self-Healing RAG for Supply Chain Decision Support
**Programme:** Doctor of Business Administration — Walsh University
**Student:** Daniel Raj
**Date:** May 2026

---

## What This System Does

This system helps inventory planners make better reorder decisions when supply chain signals are conflicting or unclear.

A planner enters a question such as:

> "Should I reorder LOVE HOT WATER BOTTLE? Demand is high but the supplier is delayed."

The system retrieves similar historical cases, reasons across the demand, inventory, and supplier signals, and returns a structured recommendation:

```
Decision:    moderate_reorder
Confidence:  0.83
Conflict:    demand_supply_conflict
Explanation: Demand is high at 51 units but inventory at 77 units provides short-term
             cover. Supplier is currently delayed — aggressive reordering increases
             financial exposure. Recommend a moderate reorder and monitor supplier status.
```

The planner can accept the recommendation, override it, or flag it for review. When a planner overrides a decision, the correction is stored and used to improve future recommendations automatically — without any technical intervention.

---

## The Business Problem

Supply chain planners regularly face situations where the signals they rely on point in different directions:

| Signal | Says |
|---|---|
| Demand is high | Reorder now |
| Supplier is delayed | Do not commit aggressively |
| Inventory is adequate | Hold for now |

A simple rule-based system would pick one signal and ignore the others. An experienced planner knows to weigh all three together.

This system is designed to reason across conflicting signals the way a skilled planner would — by learning from past decisions and corrections, and applying that experience to new situations.

---

## Key Business Capabilities

### 1. Context-Aware Recommendations

Every recommendation is grounded in similar historical cases retrieved from a case library of 400 labelled supply chain scenarios. The system does not guess — it looks up what happened in similar situations and reasons from that evidence.

### 2. Conflict Classification

The system automatically identifies the type of conflict present in each situation:

| Conflict Type | Meaning |
|---|---|
| Shortage risk | High demand, low stock, reliable supplier — urgent action needed |
| Demand-supply conflict | High demand but supplier is delayed — caution advised |
| Overstock risk | Low demand, excess inventory — consider reducing stock |
| Supplier uncertainty | Supplier status unknown — too risky to commit |
| Mixed signal | Multiple conflicting signals — nuanced judgment required |
| Balanced | Signals are consistent — routine action |

### 3. Self-Healing from Planner Corrections

When a planner corrects a recommendation, the correction is stored in the system's memory. The next time a similar situation arises, the system applies that learning automatically.

**Demonstrated result:** Starting from 49.2% accuracy, two planner corrections brought the system to 100% accuracy on similar future cases — with no software updates or model retraining.

### 4. Explainable Decisions

Every recommendation includes:
- The decision label
- The confidence level
- The conflict type identified
- A plain-English explanation referencing the signals and the historical cases used
- The source of the decision (LLM reasoning or case-based voting)

Planners can see exactly why the system made its recommendation.

### 5. Zero Cost in Standard Mode

The system runs entirely on local infrastructure using open-source software. There are no per-query API fees. The optional LLM layer runs locally via Ollama — also free.

---

## Decision Labels Explained

| Label | What it means for the planner |
|---|---|
| `reorder_now` | Place a replenishment order immediately — demand is high and stock is low |
| `moderate_reorder` | Place a cautious order — demand is high but a constraint (supplier delay, uncertainty) limits aggressive replenishment |
| `hold` | No action needed — inventory is sufficient or demand is not urgent |
| `reduce_inventory` | Reduce stock or avoid ordering — demand is low and inventory is excessive |
| `investigate` | Do not act without further information — supplier status is too uncertain to safely commit |

---

## How Planners Use the System

### Via the Web Interface (Streamlit)

1. Open `http://localhost:8501` in a browser
2. Type a decision question in plain English
3. Optionally enter the SKU (stock code) for a specific product
4. Click **Generate recommendation**
5. Review the decision, confidence, explanation, and the historical cases the system retrieved
6. Accept the recommendation or override it

### Via the API (for integration)

The system exposes a REST API at `http://localhost:8000/docs`. Any existing planning tool or ERP system can send a query and receive a structured JSON recommendation.

**Example API request:**

```json
{
  "query": "Should I reorder LOVE HOT WATER BOTTLE?",
  "stock_code": "23356",
  "use_rag": true,
  "use_feedback": true,
  "use_llm": true,
  "llm_provider": "ollama",
  "llm_model": "llama3.1:8b"
}
```

---

## What the System Is Not

This system is a **decision-support tool**, not an automated decision-maker. It:

- Does **not** connect to a live ERP or warehouse management system
- Does **not** place orders automatically
- Does **not** replace the planner's judgment
- Does **not** have access to real-time supplier data

It is a research prototype demonstrating that RAG, semantic retrieval, and feedback-driven self-healing can meaningfully improve the quality and consistency of supply chain decisions.

---

## Performance Summary (May 2026)

| Measure | Result |
|---|---|
| Decision accuracy (with LLM) | 83% |
| Retrieval hit rate | 99% |
| Self-healing improvement | 49.2% → 100% after 2 corrections |
| API cost per query | $0.00 (Ollama, local) |
| Average response time | 4.5 seconds (LLM mode) |

---

## Scope and Limitations

| Item | Current State |
|---|---|
| Dataset | Single UK retailer (UCI Online Retail, 2010–2011) |
| Inventory data | Synthetically generated — not from a real warehouse |
| Supplier data | Synthetically generated — not from a real supplier system |
| Decision labels | Rule-derived — not validated by human planners |
| Deployment | Local prototype — not production-ready |
| Users | No authentication or role-based access |

These limitations are appropriate for a Masters-level research prototype. A production deployment would require real data integration, user management, and cloud infrastructure.

---

## Summary

This system demonstrates that a supply chain decision-support tool built on Retrieval-Augmented Generation can:

1. Correctly classify conflicting supply chain signals
2. Retrieve relevant historical cases and reason across them
3. Improve automatically from planner corrections without retraining
4. Operate at zero API cost using local open-source infrastructure
5. Provide explainable, traceable recommendations a planner can audit and override

The prototype achieves 83% decision accuracy with a 99% retrieval hit rate, and demonstrates self-healing improvement from 49% to 100% accuracy after two planner corrections.
