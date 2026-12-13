from __future__ import annotations

import math
import random
import statistics
from typing import Sequence


def normal_cdf(value: float) -> float:
    return 0.5 * (1 + math.erf(value / math.sqrt(2)))


def service_z(service_level: float) -> float:
    return statistics.NormalDist().inv_cdf(service_level)


def demand_stats(series: Sequence[float]) -> tuple[float, float]:
    values = [float(value) for value in series]
    if not values:
        return 0.0, 0.0
    return statistics.fmean(values), statistics.pstdev(values) if len(values) > 1 else 0.0


def lead_time_demand_stats(
    demand_mean: float,
    demand_std: float,
    lead_time: float,
    lead_time_std: float,
) -> tuple[float, float]:
    mean = demand_mean * lead_time
    variance = lead_time * demand_std**2 + demand_mean**2 * lead_time_std**2
    return mean, math.sqrt(max(0.0, variance))


def safety_stock(
    demand_mean: float,
    demand_std: float,
    lead_time: float,
    lead_time_std: float,
    service_level: float = 0.95,
) -> float:
    _, sigma = lead_time_demand_stats(demand_mean, demand_std, lead_time, lead_time_std)
    return service_z(service_level) * sigma


def reorder_point(
    demand_mean: float,
    demand_std: float,
    lead_time: float,
    lead_time_std: float,
    service_level: float = 0.95,
) -> float:
    return demand_mean * lead_time + safety_stock(
        demand_mean, demand_std, lead_time, lead_time_std, service_level
    )


def stockout_probability(
    stock_on_hand: float,
    demand_mean: float,
    demand_std: float,
    lead_time: float,
    lead_time_std: float,
) -> float:
    mean, sigma = lead_time_demand_stats(demand_mean, demand_std, lead_time, lead_time_std)
    if sigma <= 0:
        return 1.0 if stock_on_hand < mean else 0.0
    return round(1 - normal_cdf((stock_on_hand - mean) / sigma), 4)


def recommend_order(
    stock_on_hand: float,
    demand_mean: float,
    demand_std: float,
    lead_time: float,
    lead_time_std: float,
    review_period: int = 7,
    service_level: float = 0.95,
) -> dict[str, float | bool]:
    rop = reorder_point(demand_mean, demand_std, lead_time, lead_time_std, service_level)
    target = demand_mean * (lead_time + review_period) + safety_stock(
        demand_mean, demand_std, lead_time, lead_time_std, service_level
    )
    should_reorder = stock_on_hand <= rop
    quantity = max(0, math.ceil(target - stock_on_hand)) if should_reorder else 0
    return {
        "reorder_point": round(rop, 2),
        "safety_stock": round(
            safety_stock(demand_mean, demand_std, lead_time, lead_time_std, service_level), 2
        ),
        "stockout_probability": stockout_probability(
            stock_on_hand, demand_mean, demand_std, lead_time, lead_time_std
        ),
        "should_reorder": should_reorder,
        "recommended_qty": quantity,
    }


def simulate_inventory(
    demand: Sequence[float],
    lead_time_mean: float,
    lead_time_std: float,
    reorder_point: float,
    order_qty: int,
    initial_stock: int | None = None,
    seed: int = 7,
) -> dict[str, float]:
    rng = random.Random(seed)
    if initial_stock is None:
        initial_stock = int(round(reorder_point + order_qty))
    stock = initial_stock
    pipeline = 0
    pending: list[tuple[int, int]] = []
    stockout_days = 0
    lost_units = 0
    total_demand = 0
    served = 0
    on_hand_sum = 0

    for day, raw_demand in enumerate(demand):
        arrivals = [entry for entry in pending if entry[0] <= day]
        for _, quantity in arrivals:
            stock += quantity
            pipeline -= quantity
        pending = [entry for entry in pending if entry[0] > day]

        day_demand = max(0, int(round(raw_demand)))
        total_demand += day_demand
        sold = min(day_demand, stock)
        stock -= sold
        served += sold
        lost_units += day_demand - sold
        if day_demand - sold > 0:
            stockout_days += 1
        on_hand_sum += stock

        if stock + pipeline <= reorder_point:
            lead = max(1, int(round(rng.gauss(lead_time_mean, lead_time_std))))
            pending.append((day + lead, order_qty))
            pipeline += order_qty

    days = max(1, len(demand))
    return {
        "stockout_days": stockout_days,
        "fill_rate": round(served / total_demand, 4) if total_demand else 1.0,
        "lost_units": lost_units,
        "avg_on_hand": round(on_hand_sum / days, 2),
        "total_demand": total_demand,
    }


def what_if_assessment(
    demand_mean: float,
    demand_std: float,
    lead_time: float,
    lead_time_std: float,
    stock_on_hand: float,
    review_period: int = 7,
    service_level: float = 0.95,
    lead_time_multiplier: float = 1.0,
    demand_multiplier: float = 1.0,
) -> dict[str, dict[str, float | bool]]:
    baseline = recommend_order(
        stock_on_hand, demand_mean, demand_std, lead_time, lead_time_std, review_period, service_level
    )
    scenario = recommend_order(
        stock_on_hand,
        demand_mean * demand_multiplier,
        demand_std * demand_multiplier,
        lead_time * lead_time_multiplier,
        lead_time_std * lead_time_multiplier,
        review_period,
        service_level,
    )
    delta = {
        key: round(float(scenario[key]) - float(baseline[key]), 4)
        for key in ("reorder_point", "safety_stock", "stockout_probability", "recommended_qty")
    }
    return {"baseline": baseline, "scenario": scenario, "delta": delta}
