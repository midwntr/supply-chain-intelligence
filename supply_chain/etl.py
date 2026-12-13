from __future__ import annotations

from datetime import date
from typing import Any

from .models import ETLSummary, PurchaseOrder, QualityIssue, SalesRecord, SKU, Supplier, Warehouse
from .store import JsonStore


def _upsert(store: JsonStore, name: str, records: list[dict[str, Any]], key: str) -> int:
    existing = store.read(name, default=[])
    index = {row[key]: position for position, row in enumerate(existing)}
    for record in records:
        if record[key] in index:
            existing[index[record[key]]] = record
        else:
            index[record[key]] = len(existing)
            existing.append(record)
    store.write(name, existing)
    return len(records)


def _validate_sale(
    record: dict[str, Any],
    sku_ids: set[str],
    warehouse_ids: set[str],
) -> tuple[dict[str, Any] | None, QualityIssue | None]:
    record_id = record.get("record_id")
    if not isinstance(record_id, int):
        return None, QualityIssue(-1, "invalid_record", "record_id", "record_id must be an integer")

    raw_date = record.get("date")
    try:
        parsed_date = date.fromisoformat(str(raw_date))
    except (TypeError, ValueError):
        return None, QualityIssue(record_id, "invalid_date", "date", f"unparseable date {raw_date!r}")

    sku_id = record.get("sku_id")
    if sku_id not in sku_ids:
        return None, QualityIssue(record_id, "unknown_sku", "sku_id", f"unknown sku {sku_id!r}")

    warehouse_id = record.get("warehouse_id")
    if warehouse_id not in warehouse_ids:
        return None, QualityIssue(
            record_id, "unknown_warehouse", "warehouse_id", f"unknown warehouse {warehouse_id!r}"
        )

    units = record.get("units_sold")
    if units is None:
        return None, QualityIssue(record_id, "missing_value", "units_sold", "units_sold is null")
    if not isinstance(units, (int, float)):
        return None, QualityIssue(
            record_id, "invalid_type", "units_sold", f"units_sold is {type(units).__name__}"
        )
    if units < 0:
        return None, QualityIssue(
            record_id, "negative_sales", "units_sold", f"units_sold is negative ({units})"
        )

    normalized = SalesRecord(
        record_id=record_id,
        date=parsed_date.isoformat(),
        sku_id=sku_id,
        warehouse_id=warehouse_id,
        units_sold=int(units),
        demand=int(record.get("demand", units)),
        stock_on_hand=int(record.get("stock_on_hand", 0)),
        lost_units=int(record.get("lost_units", 0)),
        stockout=bool(record.get("stockout", False)),
    ).to_dict()
    return normalized, None


def run_etl(store: JsonStore, incremental: bool = True) -> ETLSummary:
    summary = ETLSummary()

    suppliers = store.read("raw_suppliers", default=[])
    warehouses = store.read("raw_warehouses", default=[])
    skus = store.read("raw_skus", default=[])
    orders = store.read("raw_orders", default=[])
    raw_sales = store.read("raw_sales", default=[])

    summary.entities_written["suppliers"] = _upsert(
        store, "suppliers", [Supplier.from_dict(row).to_dict() for row in suppliers], "supplier_id"
    )
    summary.entities_written["warehouses"] = _upsert(
        store, "warehouses", [Warehouse.from_dict(row).to_dict() for row in warehouses], "warehouse_id"
    )
    summary.entities_written["skus"] = _upsert(
        store, "skus", [SKU.from_dict(row).to_dict() for row in skus], "sku_id"
    )
    normalized_orders = []
    for row in orders:
        order = PurchaseOrder.from_dict(row)
        normalized_orders.append(order.to_dict())
    summary.entities_written["orders"] = _upsert(store, "orders", normalized_orders, "order_id")

    sku_ids = {row["sku_id"] for row in skus}
    warehouse_ids = {row["warehouse_id"] for row in warehouses}

    checkpoint = store.read("checkpoint", default={"processed_ids": []})
    processed = set(checkpoint.get("processed_ids", [])) if incremental else set()
    if not incremental:
        store.write("sales", [])
        store.write("quality_issues", [])

    accepted: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    new_ids: list[int] = []

    for record in raw_sales:
        summary.seen += 1
        record_id = record.get("record_id")
        if incremental and record_id in processed:
            summary.duplicates_skipped += 1
            continue
        normalized, issue = _validate_sale(record, sku_ids, warehouse_ids)
        if issue is not None:
            issues.append(issue.to_dict())
            if issue.code == "missing_value":
                summary.rejected_missing += 1
            elif issue.code == "negative_sales":
                summary.rejected_negative += 1
            else:
                summary.rejected_invalid += 1
        else:
            accepted.append(normalized)  # type: ignore[arg-type]
            summary.accepted += 1
        if isinstance(record_id, int):
            new_ids.append(record_id)

    if accepted:
        store.append_many("sales", accepted)
    if issues:
        store.append_many("quality_issues", issues)

    merged_ids = sorted(processed.union(new_ids))
    store.write(
        "checkpoint",
        {
            "processed_ids": merged_ids,
            "last_record_id": merged_ids[-1] if merged_ids else None,
        },
    )

    all_issues = store.read("quality_issues", default=[])
    by_code = {"missing_value": 0, "negative_sales": 0, "other_invalid": 0}
    for issue in all_issues:
        code = issue.get("code", "other_invalid")
        key = code if code in by_code else "other_invalid"
        by_code[key] += 1
    quality_report = {
        "total_raw_records": len(raw_sales),
        "accepted": len(store.read("sales", default=[])),
        "rejected": len(all_issues),
        "by_code": by_code,
        "duplicates_skipped": summary.duplicates_skipped,
        "issues": all_issues,
    }
    store.write("quality_report", quality_report)
    store.write("etl_summary", summary.to_dict())
    return summary
