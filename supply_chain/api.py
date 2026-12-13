from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from .analytics import (
    evaluate_forecasts,
    quality_summary,
    risk_table,
    series_map,
    supplier_comparison,
)
from .inventory import simulate_inventory, what_if_assessment
from .store import JsonStore

STATIC_DIR = Path(__file__).resolve().parent / "static"
DATA_DIR = Path(os.environ.get("SUPPLY_CHAIN_DATA", Path(__file__).resolve().parent.parent / "data"))

app = FastAPI(title="Supply Chain Intelligence", version="0.1.0")


def _store() -> JsonStore:
    return JsonStore(DATA_DIR)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/inventory")
def inventory(
    sku: str | None = None,
    warehouse: str | None = None,
    category: str | None = None,
    min_risk: float = Query(0.0, ge=0.0, le=1.0),
) -> list[dict]:
    rows = risk_table(_store())
    if sku:
        needle = sku.lower()
        rows = [row for row in rows if needle in row["sku_id"].lower() or needle in row["sku_name"].lower()]
    if warehouse:
        needle = warehouse.lower()
        rows = [
            row
            for row in rows
            if needle in row["warehouse_id"].lower() or needle in row["warehouse_name"].lower()
        ]
    if category:
        needle = category.lower()
        rows = [row for row in rows if needle in row["category"].lower()]
    rows = [row for row in rows if row["stockout_probability"] >= min_risk]
    return rows


@app.get("/suppliers")
def suppliers() -> list[dict]:
    return supplier_comparison(_store())


@app.get("/forecast")
def forecast(test_size: int = Query(28, ge=7, le=120)) -> dict:
    return evaluate_forecasts(_store(), test_size=test_size)


@app.get("/quality")
def quality() -> dict:
    return quality_summary(_store())


@app.get("/scenario")
def scenario(
    sku: str,
    warehouse: str,
    lead_time_mult: float = Query(1.5, gt=0),
    demand_mult: float = Query(1.2, gt=0),
) -> dict:
    store = _store()
    table = risk_table(store)
    item = next(
        (row for row in table if row["sku_id"] == sku and row["warehouse_id"] == warehouse), None
    )
    if item is None:
        raise HTTPException(status_code=404, detail="inventory item not found")
    series = series_map(store)[f"{sku}|{warehouse}"][-90:]
    reorder = item["reorder_point"]
    order_qty = max(10, int(round(item["demand_mean"] * 14)))
    assessment = what_if_assessment(
        item["demand_mean"],
        item["demand_std"],
        item["lead_time_days"],
        2.0,
        item["stock_on_hand"],
        lead_time_multiplier=lead_time_mult,
        demand_multiplier=demand_mult,
    )
    baseline_sim = simulate_inventory(series, item["lead_time_days"], 2.0, reorder, order_qty)
    scenario_sim = simulate_inventory(
        [value * demand_mult for value in series],
        item["lead_time_days"] * lead_time_mult,
        2.0 * lead_time_mult,
        reorder,
        order_qty,
    )
    return {
        "item": {"sku_id": sku, "warehouse_id": warehouse},
        "decision": assessment,
        "stockout_simulation": {"baseline": baseline_sim, "scenario": scenario_sim},
    }
