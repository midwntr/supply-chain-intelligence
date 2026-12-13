from __future__ import annotations

from typing import Sequence

from .metrics import mae, rmse, wape

METHODS = ("seasonal_naive", "moving_average", "simple_exponential_smoothing")


def rolling_predictions(
    series: Sequence[float],
    method: str,
    test_size: int,
    season: int = 7,
    window: int = 7,
    alpha: float = 0.3,
) -> tuple[list[float], list[float]]:
    values = [float(value) for value in series]
    n = len(values)
    if n < 2:
        return [], []
    test_size = max(1, min(test_size, n - 1))
    start = n - test_size
    predictions: list[float] = []

    if method == "simple_exponential_smoothing":
        level = values[0]
        for index in range(1, start):
            level = alpha * values[index] + (1 - alpha) * level
        for index in range(start, n):
            predictions.append(level)
            level = alpha * values[index] + (1 - alpha) * level
    else:
        for index in range(start, n):
            if method == "seasonal_naive":
                predictions.append(values[index - season] if index - season >= 0 else values[index - 1])
            elif method == "moving_average":
                low = max(0, index - window)
                window_values = values[low:index]
                predictions.append(sum(window_values) / len(window_values))
            else:
                raise ValueError(f"unknown method {method!r}")
    return values[start:], predictions


def evaluate_series(
    series: Sequence[float],
    method: str,
    test_size: int,
    season: int = 7,
    window: int = 7,
    alpha: float = 0.3,
) -> dict[str, float]:
    actual, predicted = rolling_predictions(series, method, test_size, season, window, alpha)
    return {
        "mae": round(mae(actual, predicted), 4),
        "wape": round(wape(actual, predicted), 4),
        "rmse": round(rmse(actual, predicted), 4),
        "n": len(actual),
    }


def evaluate_methods(
    series_map: dict[str, Sequence[float]],
    test_size: int,
    season: int = 7,
    window: int = 7,
    alpha: float = 0.3,
    methods: Sequence[str] = METHODS,
) -> dict[str, dict[str, float]]:
    report: dict[str, dict[str, float]] = {}
    for method in methods:
        pooled_actual: list[float] = []
        pooled_predicted: list[float] = []
        for series in series_map.values():
            actual, predicted = rolling_predictions(series, method, test_size, season, window, alpha)
            pooled_actual.extend(actual)
            pooled_predicted.extend(predicted)
        report[method] = {
            "mae": round(mae(pooled_actual, pooled_predicted), 4),
            "wape": round(wape(pooled_actual, pooled_predicted), 4),
            "rmse": round(rmse(pooled_actual, pooled_predicted), 4),
            "n": len(pooled_actual),
        }
    return report


def forecast_future(
    series: Sequence[float],
    method: str,
    horizon: int,
    season: int = 7,
    window: int = 7,
    alpha: float = 0.3,
) -> list[float]:
    values = [float(value) for value in series]
    if not values:
        return [0.0] * horizon
    history = list(values)
    forecasts: list[float] = []
    level = values[0]
    for value in values[1:]:
        level = alpha * value + (1 - alpha) * level
    for step in range(horizon):
        if method == "seasonal_naive":
            prediction = history[len(history) - season] if len(history) >= season else history[-1]
        elif method == "moving_average":
            prediction = sum(history[-window:]) / len(history[-window:])
        elif method == "simple_exponential_smoothing":
            prediction = level
        else:
            raise ValueError(f"unknown method {method!r}")
        forecasts.append(max(0.0, prediction))
        history.append(prediction)
        level = alpha * prediction + (1 - alpha) * level
    return [round(value, 4) for value in forecasts]
