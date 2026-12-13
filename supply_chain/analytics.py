from __future__ import annotations

from typing import Any

from .forecast import evaluate_methods
from .inventory import demand_stats, recommend_order
from .store import JsonStore


def _grouped_sales(store: JsonStore) -> dict[tuple[str, str], list[dict[str, Any]]]:
    sales = store.read("sales", default=[])
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in sales:
        grouped.setdefault((row["sku_id"], row["warehouse_id"]), []).append(row)
    for rows in grouped.values():
        rows.sort(key=lambda row: row["date"])
    return grouped


def series_map(store: JsonStore) -> dict[str, list[float]]:
    return {
        f"{sku_id}|{warehouse_id}": [float(row["units_sold"]) for row in rows]
        for (sku_id, warehouse_id), rows in _grouped_sales(store).items()
    }


def evaluate_forecasts(store: JsonStore, test_size: int = 28) -> dict[str, dict[str, float]]:
    return evaluate_methods(series_map(store), test_size=test_size)


def risk_table(store: JsonStore, recent_window: int = 30) -> list[dict[str, Any]]:
    skus = {row["sku_id"]: row for row in store.read("skus", default=[])}
    warehouses = {row["warehouse_id"]: row for row in store.read("warehouses", default=[])}
    suppliers = {row["supplier_id"]: row for row in store.read("suppliers", default=[])}
    table: list[dict[str, Any]] = []

    for (sku_id, warehouse_id), rows in _grouped_sales(store).items():
        sku = skus.get(sku_id)
        warehouse = warehouses.get(warehouse_id)
        if sku is None or warehouse is None:
            continue
        supplier = suppliers.get(sku["supplier_id"])
        lead_time = supplier["lead_time_days"] if supplier else 14.0
        lead_time_std = supplier["lead_time_std_days"] if supplier else 2.0
        recent = [row["units_sold"] for row in rows[-recent_window:]]
        demand_mean, demand_std = demand_stats(recent)
        stock_on_hand = rows[-1]["stock_on_hand"]
        decision = recommend_order(
            stock_on_hand, demand_mean, demand_std, lead_time, lead_time_std
        )
        table.append(
            {
                "sku_id": sku_id,
                "sku_name": sku["name"],
                "category": sku["category"],
                "warehouse_id": warehouse_id,
                "warehouse_name": warehouse["name"],
                "supplier_id": sku["supplier_id"],
                "supplier_name": supplier["name"] if supplier else "unknown",
                "demand_mean": round(demand_mean, 3),
                "demand_std": round(demand_std, 3),
                "stock_on_hand": stock_on_hand,
                "lead_time_days": lead_time,
                "reorder_point": decision["reorder_point"],
                "stockout_probability": decision["stockout_probability"],
                "should_reorder": decision["should_reorder"],
                "recommended_qty": decision["recommended_qty"],
            }
        )
    table.sort(key=lambda row: row["stockout_probability"], reverse=True)
    return table


def supplier_comparison(store: JsonStore) -> list[dict[str, Any]]:
    suppliers = {row["supplier_id"]: row for row in store.read("suppliers", default=[])}
    orders = store.read("orders", default=[])
    skus = store.read("skus", default=[])

    aggregates: dict[str, dict[str, Any]] = {
        supplier_id: {
            "supplier_id": supplier_id,
            "supplier_name": supplier["name"],
            "country": supplier["country"],
            "reliability": supplier["reliability"],
            "expected_lead_time_days": supplier["lead_time_days"],
            "lead_time_std_days": supplier["lead_time_std_days"],
            "orders": 0,
            "avg_actual_lead_time_days": 0.0,
            "avg_delay_days": 0.0,
            "on_time_rate": 0.0,
            "sku_count": 0,
        }
        for supplier_id, supplier in suppliers.items()
    }

    delays: dict[str, list[int]] = {supplier_id: [] for supplier_id in suppliers}
    actuals: dict[str, list[int]] = {supplier_id: [] for supplier_id in suppliers}
    for order in orders:
        supplier_id = order["supplier_id"]
        if supplier_id not in aggregates:
            continue
        aggregates[supplier_id]["orders"] += 1
        delays[supplier_id].append(order["delay_days"])
        actuals[supplier_id].append(order["actual_lead_time_days"])

    for sku in skus:
        supplier_id = sku["supplier_id"]
        if supplier_id in aggregates:
            aggregates[supplier_id]["sku_count"] += 1

    for supplier_id, record in aggregates.items():
        supplier_delays = delays[supplier_id]
        supplier_actuals = actuals[supplier_id]
        if supplier_delays:
            record["avg_delay_days"] = round(sum(supplier_delays) / len(supplier_delays), 2)
            record["on_time_rate"] = round(
                sum(1 for delay in supplier_delays if delay <= 0) / len(supplier_delays), 3
            )
        if supplier_actuals:
            record["avg_actual_lead_time_days"] = round(
                sum(supplier_actuals) / len(supplier_actuals), 2
            )
    return sorted(aggregates.values(), key=lambda row: row["on_time_rate"], reverse=True)


def quality_summary(store: JsonStore) -> dict[str, Any]:
    report = store.read("quality_report", default={})
    return {
        "total_raw_records": report.get("total_raw_records", 0),
        "accepted": report.get("accepted", 0),
        "rejected": report.get("rejected", 0),
        "by_code": report.get("by_code", {}),
        "duplicates_skipped": report.get("duplicates_skipped", 0),
    }
