from __future__ import annotations

import argparse
import json
from pathlib import Path

from .analytics import (
    evaluate_forecasts,
    quality_summary,
    risk_table,
    series_map,
    supplier_comparison,
)
from .etl import run_etl
from .generate import generate_raw, write_raw
from .inventory import recommend_order, simulate_inventory, what_if_assessment
from .store import JsonStore

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "data"


def _store(args: argparse.Namespace) -> JsonStore:
    return JsonStore(args.data)


def cmd_generate(args: argparse.Namespace) -> int:
    store = _store(args)
    raw = generate_raw(seed=args.seed, days=args.days, n_skus=args.skus, n_warehouses=args.warehouses)
    write_raw(store, raw)
    summary = {
        "seed": args.seed,
        "days": args.days,
        "skus": len(raw["skus"]),
        "warehouses": len(raw["warehouses"]),
        "suppliers": len(raw["suppliers"]),
        "orders": len(raw["orders"]),
        "sales_records": len(raw["sales"]),
        "synthetic": True,
    }
    print(json.dumps(summary, indent=2))
    return 0


def cmd_etl(args: argparse.Namespace) -> int:
    summary = run_etl(_store(args), incremental=not args.full)
    print(json.dumps(summary.to_dict(), indent=2))
    return 0


def cmd_forecast(args: argparse.Namespace) -> int:
    report = evaluate_forecasts(_store(args), test_size=args.test_size)
    print(json.dumps(report, indent=2))
    return 0


def cmd_risk(args: argparse.Namespace) -> int:
    table = risk_table(_store(args))
    print(json.dumps(table[: args.limit], indent=2))
    return 0


def cmd_suppliers(args: argparse.Namespace) -> int:
    print(json.dumps(supplier_comparison(_store(args)), indent=2))
    return 0


def cmd_quality(args: argparse.Namespace) -> int:
    print(json.dumps(quality_summary(_store(args)), indent=2))
    return 0


def cmd_scenario(args: argparse.Namespace) -> int:
    store = _store(args)
    table = risk_table(store)
    if not table:
        print(json.dumps({"error": "no inventory data; run generate and etl first"}))
        return 2
    item = table[0]
    series = series_map(store)[f"{item['sku_id']}|{item['warehouse_id']}"][-90:]
    lead = item["lead_time_days"]
    lead_std = item["demand_std"] or 1.0
    reorder = item["reorder_point"]
    order_qty = max(10, int(round(item["demand_mean"] * 14)))

    assessment = what_if_assessment(
        item["demand_mean"],
        item["demand_std"],
        lead,
        lead_std,
        item["stock_on_hand"],
        lead_time_multiplier=args.lead_time_mult,
        demand_multiplier=args.demand_mult,
    )
    baseline_sim = simulate_inventory(series, lead, 2.0, reorder, order_qty)
    scenario_series = [value * args.demand_mult for value in series]
    scenario_sim = simulate_inventory(
        scenario_series, lead * args.lead_time_mult, 2.0 * args.lead_time_mult, reorder, order_qty
    )
    print(
        json.dumps(
            {
                "item": {"sku_id": item["sku_id"], "warehouse_id": item["warehouse_id"]},
                "assumptions": {
                    "lead_time_multiplier": args.lead_time_mult,
                    "demand_multiplier": args.demand_mult,
                    "synthetic_data": True,
                },
                "decision": assessment,
                "stockout_simulation": {"baseline": baseline_sim, "scenario": scenario_sim},
            },
            indent=2,
        )
    )
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("supply_chain.api:app", host=args.host, port=args.port, reload=False)
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    store = _store(args)
    raw = generate_raw(seed=args.seed, days=args.days)
    write_raw(store, raw)
    first = run_etl(store)
    second = run_etl(store)
    forecasts = evaluate_forecasts(store)
    table = risk_table(store)
    print(
        json.dumps(
            {
                "data": {
                    "synthetic": True,
                    "seed": args.seed,
                    "sales_records": len(raw["sales"]),
                },
                "etl_first_run": first.to_dict(),
                "etl_second_run_duplicates_skipped": second.duplicates_skipped,
                "forecast": forecasts,
                "top_stockout_risk": table[:3],
            },
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Supply-chain intelligence platform")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate")
    generate.add_argument("--seed", type=int, default=42)
    generate.add_argument("--days", type=int, default=365)
    generate.add_argument("--skus", type=int, default=12)
    generate.add_argument("--warehouses", type=int, default=3)
    generate.set_defaults(func=cmd_generate)

    etl = subparsers.add_parser("etl")
    etl.add_argument("--full", action="store_true")
    etl.set_defaults(func=cmd_etl)

    forecast = subparsers.add_parser("forecast")
    forecast.add_argument("--test-size", type=int, default=28)
    forecast.set_defaults(func=cmd_forecast)

    risk = subparsers.add_parser("risk")
    risk.add_argument("--limit", type=int, default=5)
    risk.set_defaults(func=cmd_risk)

    suppliers = subparsers.add_parser("suppliers")
    suppliers.set_defaults(func=cmd_suppliers)

    quality = subparsers.add_parser("quality")
    quality.set_defaults(func=cmd_quality)

    scenario = subparsers.add_parser("scenario")
    scenario.add_argument("--lead-time-mult", type=float, default=1.5)
    scenario.add_argument("--demand-mult", type=float, default=1.2)
    scenario.set_defaults(func=cmd_scenario)

    serve = subparsers.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.set_defaults(func=cmd_serve)

    demo = subparsers.add_parser("demo")
    demo.add_argument("--seed", type=int, default=42)
    demo.add_argument("--days", type=int, default=365)
    demo.set_defaults(func=cmd_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
