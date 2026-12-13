from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from supply_chain import (
    JsonStore,
    evaluate_forecasts,
    generate_raw,
    quality_summary,
    risk_table,
    run_etl,
    series_map,
    simulate_inventory,
    supplier_comparison,
    write_raw,
)


def run(seed: int, days: int, test_size: int) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        store = JsonStore(tmp)
        raw = generate_raw(seed=seed, days=days)
        write_raw(store, raw)
        first = run_etl(store)
        second = run_etl(store)

        forecasts = evaluate_forecasts(store, test_size=test_size)
        quality = quality_summary(store)
        risks = risk_table(store)
        suppliers = supplier_comparison(store)
        mapping = series_map(store)

        top = risks[0]
        series = mapping[f"{top['sku_id']}|{top['warehouse_id']}"][-90:]
        order_qty = max(10, int(round(top["demand_mean"] * 14)))
        simulation = {
            "baseline": simulate_inventory(
                series, top["lead_time_days"], 2.0, top["reorder_point"], order_qty
            ),
            "stressed_lead_time": simulate_inventory(
                series, top["lead_time_days"] * 1.5, 3.0, top["reorder_point"], order_qty
            ),
        }

    baseline = forecasts["seasonal_naive"]["wape"]
    best_hedge = min(
        forecasts["moving_average"]["wape"],
        forecasts["simple_exponential_smoothing"]["wape"],
    )
    metrics_finite = all(
        math.isfinite(value)
        for metrics in forecasts.values()
        for key, value in metrics.items()
        if key != "n"
    )

    checks = {
        "forecast_metrics_finite": metrics_finite,
        "baseline_is_forecastable": baseline < 0.9,
        "no_severe_regression_vs_baseline": best_hedge <= baseline * 1.10,
        "missing_values_detected": quality["by_code"].get("missing_value", 0) > 0,
        "negative_sales_detected": quality["by_code"].get("negative_sales", 0) > 0,
        "incremental_etl_idempotent": second.accepted == 0
        and second.duplicates_skipped == len(raw["sales"]),
        "stockout_simulation_valid": 0.0 <= simulation["baseline"]["fill_rate"] <= 1.0
        and 0.0 <= simulation["stressed_lead_time"]["fill_rate"] <= 1.0,
        "supplier_comparison_populated": len(suppliers) > 0,
    }

    return {
        "synthetic_data": True,
        "seed": seed,
        "days": days,
        "test_size": test_size,
        "records": {
            "raw_sales": len(raw["sales"]),
            "accepted": first.accepted,
            "skus": len(raw["skus"]),
            "warehouses": len(raw["warehouses"]),
            "suppliers": len(raw["suppliers"]),
        },
        "etl": {
            "first_run": first.to_dict(),
            "second_run_duplicates_skipped": second.duplicates_skipped,
            "second_run_accepted": second.accepted,
        },
        "quality": quality,
        "forecast": forecasts,
        "forecast_vs_baseline": {
            "baseline_wape": baseline,
            "best_hedge_wape": best_hedge,
            "relative_delta": round((best_hedge - baseline) / baseline, 4) if baseline else 0.0,
        },
        "stockout_simulation": simulation,
        "top_risk_items": risks[:3],
        "checks": checks,
        "passed": all(checks.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the supply-chain regression suite")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--test-size", type=int, default=28)
    args = parser.parse_args()

    report = run(args.seed, args.days, args.test_size)
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        failed = [name for name, ok in report["checks"].items() if not ok]
        print(f"eval gate failed: {failed}", file=sys.stderr)
        return 1
    print("eval gate passed", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
