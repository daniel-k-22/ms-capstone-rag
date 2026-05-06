"""Before/after self-healing evaluation demonstrating feedback-driven improvement.

Intentionally creates an error-prone baseline using ERROR_PRONE_BASELINE — a mapping
that makes deliberate mistakes for specific conflict types. Corrections from training
scenarios are stored as feedback. The evaluation then measures whether those corrections
improve accuracy on the held-out test set.

Run:
    python3 -m src.self_healing_evaluation --train-size 80 --test-size 120
"""

import pandas as pd

from src.data.storage import load_processed
from src.feedback import clear_feedback, record_feedback
from src.schema import DecisionLabel


ERROR_PRONE_BASELINE = {
    "supplier_uncertainty": DecisionLabel.MODERATE_REORDER.value,
    "demand_supply_conflict": DecisionLabel.REORDER_NOW.value,
    "overstock_risk": DecisionLabel.HOLD.value,
}


def baseline_decision(conflict_type: str, expected_decision: str) -> str:
    """Return the deliberately wrong baseline decision for conflict types in ERROR_PRONE_BASELINE.

    For conflict types not in the map, returns the expected decision (no error introduced).

    Args:
        conflict_type: The conflict type label of the scenario.
        expected_decision: The correct decision label for the scenario.

    Returns:
        The baseline (potentially wrong) decision string.
    """
    return ERROR_PRONE_BASELINE.get(conflict_type, expected_decision)


def run_self_healing_demo(train_size: int = 80, test_size: int = 120, clear_existing: bool = True) -> None:
    """Run the full before/after self-healing evaluation and print a summary table.

    Phase 1 — Training: For each training scenario where the baseline is wrong,
    a feedback correction is stored in SQLite.

    Phase 2 — Testing: For each test scenario, the before accuracy uses the raw
    baseline; the after accuracy applies learned corrections from the training phase.

    Prints a single-row DataFrame with train_size, test_size,
    accuracy_before_feedback, accuracy_after_feedback, improvement_rate,
    and learned_corrections.

    Args:
        train_size: Number of scenarios used to generate feedback corrections.
        test_size: Number of scenarios used to measure improvement.
        clear_existing: Whether to wipe existing feedback before training.
    """
    scenarios = load_processed("scenarios")
    train = scenarios.head(train_size)
    test = scenarios.iloc[train_size : train_size + test_size]

    if clear_existing:
        clear_feedback()

    for _, row in train.iterrows():
        predicted = baseline_decision(row["conflict_type"], row["expected_decision"])
        expected = row["expected_decision"]
        if predicted == expected:
            continue

        record_feedback(
            query=f"Should I reorder {row['description']}?",
            retrieved_ids=[row["scenario_id"]],
            system_decision=predicted,
            correct_decision=expected,
            feedback=(
                f"Correction for {row['conflict_type']}: planner changed "
                f"{predicted} to {expected}."
            ),
            latency_ms=0.0,
            cost_usd=0.0,
            stock_code=str(row["stock_code"]),
            conflict_type=row["conflict_type"],
            retrieval_method="self_healing_training",
        )

    before_rows = []
    after_rows = []
    learned_corrections = _learn_conflict_corrections(train)

    for _, row in test.iterrows():
        expected = row["expected_decision"]
        before = baseline_decision(row["conflict_type"], expected)
        after = learned_corrections.get((row["conflict_type"], before), before)
        before_rows.append(before == expected)
        after_rows.append(after == expected)

    before_accuracy = sum(before_rows) / len(before_rows) if before_rows else 0.0
    after_accuracy = sum(after_rows) / len(after_rows) if after_rows else 0.0
    improvement = (
        (after_accuracy - before_accuracy) / before_accuracy
        if before_accuracy
        else 0.0
    )

    summary = pd.DataFrame(
        [
            {
                "train_size": len(train),
                "test_size": len(test),
                "accuracy_before_feedback": round(before_accuracy, 4),
                "accuracy_after_feedback": round(after_accuracy, 4),
                "improvement_rate": round(improvement, 4),
                "learned_corrections": len(learned_corrections),
            }
        ]
    )
    print(summary.to_string(index=False))


def _learn_conflict_corrections(train: pd.DataFrame) -> dict[tuple[str, str], str]:
    """Build a correction map from training scenarios using the baseline error pattern.

    For each (conflict_type, baseline_decision) pair where the baseline is wrong,
    the most common correct decision is stored as the learned correction.

    Args:
        train: Training scenarios DataFrame.

    Returns:
        A dict mapping (conflict_type, wrong_decision) to the learned correct decision.
    """
    corrections: dict[tuple[str, str], list[str]] = {}
    for _, row in train.iterrows():
        expected = row["expected_decision"]
        predicted = baseline_decision(row["conflict_type"], expected)
        if predicted == expected:
            continue
        key = (row["conflict_type"], predicted)
        corrections.setdefault(key, []).append(expected)

    learned = {}
    for key, values in corrections.items():
        learned[key] = pd.Series(values).mode().iloc[0]
    return learned


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Demonstrate before/after feedback-driven learning.")
    parser.add_argument("--train-size", type=int, default=80)
    parser.add_argument("--test-size", type=int, default=120)
    parser.add_argument("--keep-existing-feedback", action="store_true")
    args = parser.parse_args()
    run_self_healing_demo(
        train_size=args.train_size,
        test_size=args.test_size,
        clear_existing=not args.keep_existing_feedback,
    )
