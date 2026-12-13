from __future__ import annotations

from typing import Sequence


def mae(actual: Sequence[float], predicted: Sequence[float]) -> float:
    if not actual:
        return 0.0
    return sum(abs(a - p) for a, p in zip(actual, predicted)) / len(actual)


def wape(actual: Sequence[float], predicted: Sequence[float]) -> float:
    denominator = sum(abs(a) for a in actual)
    if denominator == 0:
        return 0.0
    return sum(abs(a - p) for a, p in zip(actual, predicted)) / denominator


def rmse(actual: Sequence[float], predicted: Sequence[float]) -> float:
    if not actual:
        return 0.0
    return (sum((a - p) ** 2 for a, p in zip(actual, predicted)) / len(actual)) ** 0.5


def chronological_split(series: Sequence[float], test_size: int) -> tuple[list[float], list[float]]:
    test_size = max(1, min(test_size, len(series) - 1))
    cut = len(series) - test_size
    return list(series[:cut]), list(series[cut:])
