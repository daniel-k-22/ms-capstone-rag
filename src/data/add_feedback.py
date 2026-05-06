"""CLI script to manually insert a single planner feedback correction into the store.

Use this to add real-world corrections one at a time during a planner review session.
For bulk seeding of test corrections, use src.data.seed_feedback instead.

Run:
    python3 -m src.data.add_feedback \\
        --query "Should I reorder WALL ART BIG LOVE?" \\
        --retrieved-ids SCN-0003 \\
        --system-decision reorder_now \\
        --correct-decision moderate_reorder \\
        --feedback "Supplier delay makes aggressive reordering risky." \\
        --stock-code 23531 \\
        --conflict-type demand_supply_conflict
"""

import argparse

from src.feedback import record_feedback


def main() -> None:
    """Parse CLI arguments and insert one feedback correction into the SQLite store."""
    parser = argparse.ArgumentParser(description="Add one feedback memory manually.")
    parser.add_argument("--query", required=True)
    parser.add_argument("--retrieved-ids", required=True, help="Comma-separated scenario IDs.")
    parser.add_argument("--system-decision", required=True)
    parser.add_argument("--correct-decision", required=True)
    parser.add_argument("--feedback", required=True)
    parser.add_argument("--stock-code", default=None)
    parser.add_argument("--conflict-type", default=None)
    parser.add_argument("--retrieval-method", default="manual")
    args = parser.parse_args()

    record_feedback(
        query=args.query,
        retrieved_ids=[item.strip() for item in args.retrieved_ids.split(",") if item.strip()],
        system_decision=args.system_decision,
        correct_decision=args.correct_decision,
        feedback=args.feedback,
        latency_ms=0.0,
        cost_usd=0.0,
        stock_code=args.stock_code,
        conflict_type=args.conflict_type,
        retrieval_method=args.retrieval_method,
    )
    print("Feedback memory added.")


if __name__ == "__main__":
    main()
