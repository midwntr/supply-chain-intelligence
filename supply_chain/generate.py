from __future__ import annotations

import math
import random
from datetime import date, timedelta
from typing import Any

from .store import JsonStore

SUPPLIER_NAMES = [
    "Northwind Components",
    "Helios Manufacturing",
    "Riverbend Goods",
    "Summit Parts Co.",
    "Blue Harbor Supply",
    "Cedar Lane Works",
]
COUNTRIES = ["US", "DE", "MX", "VN", "IN", "PL"]
CATEGORIES = ["Electronics", "Apparel", "Home", "Grocery"]
WAREHOUSE_DEFS = [
    ("WH-EAST", "East Coast DC", "Northeast", 140000),
    ("WH-WEST", "West Coast DC", "West", 110000),
    ("WH-CENTRAL", "Central Hub", "Midwest", 90000),
    ("WH-SOUTH", "Southern Cross-dock", "South", 75000),
]
WEEKDAY_FACTORS = [1.05, 0.92, 0.90, 0.95, 1.08, 1.22, 1.12]
MISSING_RATE = 0.03
NEGATIVE_RATE = 0.006


def _simulate_series(
    rng: random.Random,
    days: int,
    base: float,
    warehouse_factor: float,
    weekly_amp: float,
    annual_amp: float,
    annual_phase: float,
    trend_slope: float,
    lead_time: float,
    lead_time_std: float,
    start: date,
) -> list[dict[str, Any]]:
    avg_mu = base * warehouse_factor
    sigma_d = max(0.5, avg_mu * 0.18)
    reorder_point = avg_mu * lead_time + 1.65 * math.sqrt(
        lead_time * sigma_d**2 + avg_mu**2 * lead_time_std**2
    )
    order_qty = max(10, int(round(avg_mu * 14)))
    stock = int(round(reorder_point + order_qty * 0.5))
    pipeline = 0
    pending: list[tuple[int, int]] = []
    last_order_day = -999
    rows: list[dict[str, Any]] = []

    for day in range(days):
        current = start + timedelta(days=day)
        arriving = [entry for entry in pending if entry[0] <= day]
        for _, quantity in arriving:
            stock += quantity
            pipeline -= quantity
        pending = [entry for entry in pending if entry[0] > day]

        weekday = WEEKDAY_FACTORS[current.weekday()]
        weekly = 1 + weekly_amp * (weekday - 1)
        annual = 1 + annual_amp * math.sin(2 * math.pi * day / 365 + annual_phase)
        trend = 1 + trend_slope * (day / days)
        promo = 1.25 if day % 45 == 0 else 1.0
        mu = max(0.5, avg_mu * weekly * annual * trend * promo)
        demand = max(0, int(round(rng.gauss(mu, max(0.5, mu * 0.18)))))

        sold = min(demand, stock)
        lost = demand - sold
        stock -= sold
        stockout = lost > 0

        if stock + pipeline <= reorder_point and day - last_order_day >= 3:
            lead = max(1, int(round(rng.gauss(lead_time, lead_time_std))))
            pending.append((day + lead, order_qty))
            pipeline += order_qty
            last_order_day = day

        rows.append(
            {
                "date": current.isoformat(),
                "units_sold": sold,
                "demand": demand,
                "stock_on_hand": stock,
                "lost_units": lost,
                "stockout": stockout,
            }
        )
    return rows


def generate_raw(
    seed: int = 42,
    days: int = 365,
    n_skus: int = 12,
    n_warehouses: int = 3,
    n_suppliers: int = 5,
    start: date = date(2025, 1, 1),
) -> dict[str, Any]:
    rng = random.Random(seed)

    suppliers: list[dict[str, Any]] = []
    for index in range(n_suppliers):
        lead = rng.choice([7, 10, 14, 18, 21]) + rng.randint(0, 3)
        suppliers.append(
            {
                "supplier_id": f"SUP-{index + 1:03d}",
                "name": SUPPLIER_NAMES[index % len(SUPPLIER_NAMES)],
                "country": rng.choice(COUNTRIES),
                "lead_time_days": float(lead),
                "lead_time_std_days": round(rng.uniform(1.0, 3.5), 2),
                "reliability": round(rng.uniform(0.82, 0.98), 3),
            }
        )

    warehouses = [
        {"warehouse_id": wid, "name": name, "region": region, "capacity": capacity}
        for wid, name, region, capacity in WAREHOUSE_DEFS[:n_warehouses]
    ]

    skus: list[dict[str, Any]] = []
    for index in range(n_skus):
        cost = round(rng.uniform(4, 120), 2)
        skus.append(
            {
                "sku_id": f"SKU-{index + 1:04d}",
                "name": f"{CATEGORIES[index % len(CATEGORIES)]} Item {index + 1}",
                "category": CATEGORIES[index % len(CATEGORIES)],
                "supplier_id": suppliers[index % len(suppliers)]["supplier_id"],
                "unit_cost": cost,
                "unit_price": round(cost * rng.uniform(1.3, 2.2), 2),
                "shelf_life_days": rng.choice([30, 90, 180, 365, 730]),
            }
        )

    supplier_by_id = {supplier["supplier_id"]: supplier for supplier in suppliers}
    sales: list[dict[str, Any]] = []
    record_id = 0
    for sku in skus:
        supplier = supplier_by_id[sku["supplier_id"]]
        base = rng.uniform(6, 34)
        weekly_amp = rng.uniform(0.12, 0.32)
        annual_amp = rng.uniform(0.10, 0.30)
        annual_phase = rng.uniform(0, 2 * math.pi)
        trend_slope = rng.uniform(-0.05, 0.15)
        for warehouse in warehouses:
            warehouse_factor = rng.uniform(0.55, 1.5)
            rows = _simulate_series(
                rng=rng,
                days=days,
                base=base,
                warehouse_factor=warehouse_factor,
                weekly_amp=weekly_amp,
                annual_amp=annual_amp,
                annual_phase=annual_phase,
                trend_slope=trend_slope,
                lead_time=supplier["lead_time_days"],
                lead_time_std=supplier["lead_time_std_days"],
                start=start,
            )
            for row in rows:
                record_id += 1
                roll = rng.random()
                units: int | None = row["units_sold"]
                if roll < MISSING_RATE:
                    units = None
                elif roll < MISSING_RATE + NEGATIVE_RATE:
                    units = -max(1, int(round(rng.uniform(1, 5))))
                sales.append(
                    {
                        "record_id": record_id,
                        "date": row["date"],
                        "sku_id": sku["sku_id"],
                        "warehouse_id": warehouse["warehouse_id"],
                        "units_sold": units,
                        "demand": row["demand"],
                        "stock_on_hand": row["stock_on_hand"],
                        "lost_units": row["lost_units"],
                        "stockout": row["stockout"],
                    }
                )

    orders: list[dict[str, Any]] = []
    order_seq = 0
    for sku in skus:
        supplier = supplier_by_id[sku["supplier_id"]]
        for warehouse in warehouses:
            for _ in range(rng.randint(2, 4)):
                order_seq += 1
                order_day = rng.randint(0, max(0, days - 40))
                expected = int(round(supplier["lead_time_days"]))
                actual = max(
                    1, int(round(rng.gauss(supplier["lead_time_days"], supplier["lead_time_std_days"])))
                )
                order_date = start + timedelta(days=order_day)
                received = order_date + timedelta(days=actual)
                orders.append(
                    {
                        "order_id": f"PO-{order_seq:05d}",
                        "sku_id": sku["sku_id"],
                        "warehouse_id": warehouse["warehouse_id"],
                        "supplier_id": supplier["supplier_id"],
                        "quantity": int(max(10, round(rng.uniform(40, 400)))),
                        "order_date": order_date.isoformat(),
                        "expected_lead_time_days": expected,
                        "actual_lead_time_days": actual,
                        "received_date": received.isoformat(),
                        "status": "received" if rng.random() > 0.15 else "in_transit",
                    }
                )

    return {
        "suppliers": suppliers,
        "warehouses": warehouses,
        "skus": skus,
        "orders": orders,
        "sales": sales,
        "meta": {
            "seed": seed,
            "days": days,
            "start_date": start.isoformat(),
            "synthetic": True,
            "note": "Synthetic retail data generated deterministically. Not real business data.",
        },
    }


def write_raw(store: JsonStore, raw: dict[str, Any]) -> None:
    for name in ("suppliers", "warehouses", "skus", "orders", "sales"):
        store.write(f"raw_{name}", raw[name])
    store.write("dataset_meta", raw["meta"])
