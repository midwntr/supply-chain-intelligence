from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from supply_chain import (
    JsonStore,
    demand_stats,
    evaluate_methods,
    generate_raw,
    mae,
    recommend_order,
    reorder_point,
    risk_table,
    rolling_predictions,
    run_etl,
    safety_stock,
    series_map,
    simulate_inventory,
    stockout_probability,
    supplier_comparison,
    wape,
    what_if_assessment,
    write_raw,
)


_TEMP_DIRS: list[tempfile.TemporaryDirectory] = []


def tearDownModule() -> None:
    for tmp in _TEMP_DIRS:
        tmp.cleanup()
    _TEMP_DIRS.clear()


def make_store(seed: int = 7, days: int = 40, skus: int = 4, warehouses: int = 2) -> tuple[JsonStore, Path, dict]:
    tmp = tempfile.TemporaryDirectory()
    _TEMP_DIRS.append(tmp)
    store = JsonStore(tmp.name)
    raw = generate_raw(seed=seed, days=days, n_skus=skus, n_warehouses=warehouses, n_suppliers=3)
    write_raw(store, raw)
    return store, Path(tmp.name), raw


class GenerationTests(unittest.TestCase):
    def test_generation_is_reproducible(self) -> None:
        first = generate_raw(seed=11, days=30, n_skus=3, n_warehouses=2)
        second = generate_raw(seed=11, days=30, n_skus=3, n_warehouses=2)
        self.assertEqual(first, second)

    def test_different_seed_changes_data(self) -> None:
        first = generate_raw(seed=11, days=30, n_skus=3, n_warehouses=2)
        second = generate_raw(seed=12, days=30, n_skus=3, n_warehouses=2)
        self.assertNotEqual(first["sales"], second["sales"])

    def test_generated_data_is_labeled_synthetic(self) -> None:
        raw = generate_raw(seed=1, days=10, n_skus=2, n_warehouses=1)
        self.assertTrue(raw["meta"]["synthetic"])

    def test_injected_quality_issues_present(self) -> None:
        raw = generate_raw(seed=3, days=120, n_skus=6, n_warehouses=3)
        units = [row["units_sold"] for row in raw["sales"]]
        self.assertTrue(any(value is None for value in units))
        self.assertTrue(any(value is not None and value < 0 for value in units))


class ETLTests(unittest.TestCase):
    def test_etl_accepts_valid_and_rejects_invalid(self) -> None:
        store, _, raw = make_store()
        summary = run_etl(store)
        missing = sum(1 for row in raw["sales"] if row["units_sold"] is None)
        negative = sum(1 for row in raw["sales"] if row["units_sold"] is not None and row["units_sold"] < 0)
        self.assertEqual(summary.rejected_missing, missing)
        self.assertEqual(summary.rejected_negative, negative)
        self.assertEqual(summary.accepted, len(raw["sales"]) - missing - negative)
        self.assertEqual(len(store.read("sales")), summary.accepted)

    def test_etl_incremental_is_idempotent(self) -> None:
        store, _, raw = make_store()
        first = run_etl(store)
        second = run_etl(store)
        self.assertEqual(second.accepted, 0)
        self.assertEqual(second.duplicates_skipped, len(raw["sales"]))
        self.assertEqual(len(store.read("sales")), first.accepted)

    def test_etl_rejects_unknown_sku(self) -> None:
        store, _, _ = make_store()
        store.write(
            "raw_sales",
            [
                {
                    "record_id": 1,
                    "date": "2025-01-01",
                    "sku_id": "SKU-9999",
                    "warehouse_id": "WH-EAST",
                    "units_sold": 5,
                }
            ],
        )
        summary = run_etl(store)
        self.assertEqual(summary.rejected_invalid, 1)
        self.assertEqual(summary.accepted, 0)

    def test_full_reload_clears_sales(self) -> None:
        store, _, raw = make_store()
        run_etl(store)
        summary = run_etl(store, incremental=False)
        self.assertEqual(summary.duplicates_skipped, 0)
        self.assertEqual(len(store.read("sales")), summary.accepted)


class MetricTests(unittest.TestCase):
    def test_mae_and_wape(self) -> None:
        self.assertAlmostEqual(mae([1, 2, 3], [1, 2, 5]), 2 / 3)
        self.assertAlmostEqual(wape([1, 2, 3], [1, 2, 5]), 2 / 6)

    def test_wape_zero_denominator(self) -> None:
        self.assertEqual(wape([0, 0], [1, 1]), 0.0)


class ForecastTests(unittest.TestCase):
    def test_seasonal_naive_on_perfect_seasonality(self) -> None:
        series = [10, 20, 30, 40, 50, 60, 70] * 4
        actual, predicted = rolling_predictions(series, "seasonal_naive", test_size=7, season=7)
        self.assertEqual(actual, predicted)

    def test_prediction_length_matches_test_size(self) -> None:
        series = [float(value) for value in range(50)]
        for method in ("seasonal_naive", "moving_average", "simple_exponential_smoothing"):
            actual, predicted = rolling_predictions(series, method, test_size=10)
            self.assertEqual(len(actual), 10)
            self.assertEqual(len(predicted), 10)

    def test_evaluate_methods_reports_all_methods(self) -> None:
        series_map = {"a": [float(value) for value in range(40)]}
        report = evaluate_methods(series_map, test_size=10)
        self.assertEqual(set(report), {"seasonal_naive", "moving_average", "simple_exponential_smoothing"})
        for metrics in report.values():
            self.assertGreaterEqual(metrics["wape"], 0.0)


class InventoryTests(unittest.TestCase):
    def test_safety_stock_and_reorder_point(self) -> None:
        self.assertGreater(safety_stock(10, 2, 7, 1), 0)
        self.assertGreater(reorder_point(10, 2, 7, 1), 10 * 7)

    def test_stockout_probability_decreases_with_stock(self) -> None:
        low = stockout_probability(20, 10, 2, 7, 1)
        high = stockout_probability(200, 10, 2, 7, 1)
        self.assertGreater(low, high)

    def test_recommend_order_triggers_below_reorder_point(self) -> None:
        decision = recommend_order(5, 10, 2, 7, 1)
        self.assertTrue(decision["should_reorder"])
        self.assertGreater(decision["recommended_qty"], 0)
        quiet = recommend_order(10000, 10, 2, 7, 1)
        self.assertFalse(quiet["should_reorder"])
        self.assertEqual(quiet["recommended_qty"], 0)

    def test_simulate_inventory_bounds(self) -> None:
        result = simulate_inventory([5] * 60, 7, 1, 40, 50)
        self.assertGreaterEqual(result["fill_rate"], 0.0)
        self.assertLessEqual(result["fill_rate"], 1.0)
        self.assertLessEqual(result["lost_units"], result["total_demand"])

    def test_simulate_inventory_stockout_when_starved(self) -> None:
        result = simulate_inventory([10] * 30, 7, 1, 1, 1, initial_stock=0)
        self.assertGreater(result["stockout_days"], 0)
        self.assertLess(result["fill_rate"], 1.0)

    def test_what_if_longer_lead_time_raises_reorder_point(self) -> None:
        report = what_if_assessment(10, 2, 7, 1, 50, lead_time_multiplier=2.0, demand_multiplier=1.0)
        self.assertGreater(report["scenario"]["reorder_point"], report["baseline"]["reorder_point"])
        self.assertGreater(report["delta"]["safety_stock"], 0)

    def test_demand_stats(self) -> None:
        mean, std = demand_stats([2, 4, 6])
        self.assertAlmostEqual(mean, 4.0)
        self.assertGreater(std, 0)


class AnalyticsTests(unittest.TestCase):
    def test_risk_table_sorted_and_populated(self) -> None:
        store, _, _ = make_store()
        run_etl(store)
        table = risk_table(store)
        self.assertTrue(table)
        risks = [row["stockout_probability"] for row in table]
        self.assertEqual(risks, sorted(risks, reverse=True))

    def test_supplier_comparison_fields(self) -> None:
        store, _, _ = make_store()
        run_etl(store)
        rows = supplier_comparison(store)
        self.assertTrue(rows)
        for row in rows:
            self.assertGreaterEqual(row["on_time_rate"], 0.0)
            self.assertLessEqual(row["on_time_rate"], 1.0)

    def test_series_map_keys(self) -> None:
        store, _, _ = make_store()
        run_etl(store)
        mapping = series_map(store)
        self.assertTrue(all("|" in key for key in mapping))
        self.assertTrue(all(len(values) > 0 for values in mapping.values()))


if __name__ == "__main__":
    unittest.main()
