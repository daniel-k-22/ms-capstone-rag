"""Synthetic supply chain scenario generator.

Samples products from the daily demand summary, assigns random inventory levels,
supplier statuses, and lead times, then labels each scenario with a conflict type
and decision label using rule-based logic.

These scenarios form the case library that ChromaDB indexes. The labelling logic
here is used only to create training and evaluation examples — it is not the live
decision engine.

Run:
    python3 -m src.data.generate_scenarios --format parquet --sample-size 400
"""

import random

import pandas as pd

from src.data.storage import load_processed, save_processed
from src.schema import DecisionLabel, SupplierStatus


def label_scenario(
    demand: float,
    inventory: float,
    supplier: SupplierStatus,
) -> tuple[str, DecisionLabel, str]:
    """Assign a conflict type, decision label, and reason to a scenario based on its signals.

    Rules are applied in priority order. Supplier constraint is checked first because
    unavailable or unknown suppliers override demand-inventory logic.

    Args:
        demand: Forecast demand in units.
        inventory: Simulated inventory level in units.
        supplier: Supplier availability status.

    Returns:
        A tuple of (conflict_type, DecisionLabel, reason_string).
    """
    demand_high = demand >= 30
    demand_low = demand <= 5
    inventory_low = inventory < demand * 1.2
    inventory_high = inventory > demand * 6

    if supplier in {SupplierStatus.UNAVAILABLE, SupplierStatus.UNKNOWN}:
        return "supplier_uncertainty", DecisionLabel.INVESTIGATE, "Supplier constraint makes replenishment risk unclear."
    if demand_high and inventory_low and supplier == SupplierStatus.DELAYED:
        return "demand_supply_conflict", DecisionLabel.MODERATE_REORDER, "Demand is high, but supplier delay limits aggressive replenishment."
    if demand_high and inventory_low:
        return "shortage_risk", DecisionLabel.REORDER_NOW, "Demand is high and inventory is below demand coverage."
    if demand_low and inventory_high:
        return "overstock_risk", DecisionLabel.REDUCE_INVENTORY, "Demand is low while inventory coverage is excessive."
    if demand_high and inventory_high:
        return "mixed_signal", DecisionLabel.HOLD, "Demand is high, but inventory is already sufficient."
    return "balanced", DecisionLabel.HOLD, "Demand and inventory are reasonably aligned."


def main(sample_size: int = 400, file_format: str = "parquet") -> None:
    """Generate synthetic scenarios from the product daily summary and save to disk.

    Selects the top 1000 products by average daily demand, then samples up to
    sample_size products. For each product, demand, inventory, supplier status,
    and lead time are randomised before applying label_scenario.

    Args:
        sample_size: Number of scenarios to generate.
        file_format: Output format — 'parquet' (default) or 'csv'.
    """
    try:
        daily = load_processed("product_daily", file_format)
    except FileNotFoundError as exc:
        raise SystemExit("Run python -m src.data.prepare first.") from exc
    products = (
        daily.groupby("StockCode", as_index=False)
        .agg(Description=("Description", "first"), avg_daily_demand=("units_sold", "mean"))
        .query("avg_daily_demand > 0")
        .sort_values("avg_daily_demand", ascending=False)
        .head(1000)
    )

    statuses = list(SupplierStatus)
    scenarios = []
    for i, row in products.sample(n=min(sample_size, len(products)), random_state=42).iterrows():
        demand = max(1.0, float(row["avg_daily_demand"]) * random.uniform(0.5, 2.5))
        inventory = max(0.0, demand * random.uniform(0.2, 8.0))
        supplier = random.choice(statuses)
        lead_time = random.randint(1, 21)
        conflict, decision, reason = label_scenario(demand, inventory, supplier)
        scenario_id = f"SCN-{len(scenarios) + 1:04d}"
        scenarios.append(
            {
                "scenario_id": scenario_id,
                "stock_code": str(row["StockCode"]),
                "description": row["Description"],
                "forecast_demand": round(demand, 2),
                "inventory_level": round(inventory, 2),
                "supplier_status": supplier.value,
                "lead_time_days": lead_time,
                "conflict_type": conflict,
                "expected_decision": decision.value,
                "expected_reason": reason,
            }
        )

    df = pd.DataFrame(scenarios)
    out_path = save_processed(df, "scenarios", file_format)
    print(f"Wrote {len(df):,} scenarios to {out_path}.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate synthetic supply chain scenarios.")
    parser.add_argument("--sample-size", type=int, default=400)
    parser.add_argument("--format", choices=["parquet", "csv"], default="parquet")
    args = parser.parse_args()
    main(sample_size=args.sample_size, file_format=args.format)
