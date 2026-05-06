"""CLI script to seed simulated planner feedback corrections for testing and evaluation.

Iterates over a subset of scenarios and inserts a pre-defined correction for three
conflict types where the system commonly makes mistakes: supplier_uncertainty,
demand_supply_conflict, and overstock_risk. Scenarios with other conflict types
are skipped.

Use --clear to wipe existing feedback before seeding. This is recommended before
running self_healing_evaluation to ensure a clean baseline.

Run:
    python3 -m src.data.seed_feedback --limit 80 --clear
"""

import argparse

from src.data.storage import load_processed
from src.feedback import clear_feedback, record_feedback


def main() -> None:
    """Seed feedback corrections for a subset of scenarios and report the count written."""
    parser = argparse.ArgumentParser(description="Seed sample feedback memories for self-healing evaluation.")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--clear", action="store_true")
    args = parser.parse_args()

    if args.clear:
        clear_feedback()

    scenarios = load_processed("scenarios").head(args.limit)
    count = 0
    for _, row in scenarios.iterrows():
        conflict_type = row["conflict_type"]
        expected = row["expected_decision"]

        if conflict_type == "supplier_uncertainty":
            simulated_system_decision = "moderate_reorder"
            feedback = "Supplier is unavailable or unknown, so planner correction is to investigate before ordering."
        elif conflict_type == "demand_supply_conflict":
            simulated_system_decision = "reorder_now"
            feedback = "Supplier delay makes aggressive reordering risky; use moderate reorder instead."
        elif conflict_type == "overstock_risk":
            simulated_system_decision = "hold"
            feedback = "Low demand and high inventory require inventory reduction, not holding."
        else:
            continue

        record_feedback(
            query=f"Should I reorder {row['description']}?",
            retrieved_ids=[row["scenario_id"]],
            system_decision=simulated_system_decision,
            correct_decision=expected,
            feedback=feedback,
            latency_ms=0.0,
            cost_usd=0.0,
            stock_code=str(row["stock_code"]),
            conflict_type=conflict_type,
            retrieval_method="seeded_feedback",
        )
        count += 1

    print(f"Seeded {count} feedback memories.")


if __name__ == "__main__":
    main()
