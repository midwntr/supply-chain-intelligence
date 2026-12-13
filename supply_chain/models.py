from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Supplier:
    supplier_id: str
    name: str
    country: str
    lead_time_days: float
    lead_time_std_days: float
    reliability: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Supplier":
        return cls(**data)


@dataclass(frozen=True)
class Warehouse:
    warehouse_id: str
    name: str
    region: str
    capacity: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Warehouse":
        return cls(**data)


@dataclass(frozen=True)
class SKU:
    sku_id: str
    name: str
    category: str
    supplier_id: str
    unit_cost: float
    unit_price: float
    shelf_life_days: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SKU":
        return cls(**data)


@dataclass(frozen=True)
class PurchaseOrder:
    order_id: str
    sku_id: str
    warehouse_id: str
    supplier_id: str
    quantity: int
    order_date: str
    expected_lead_time_days: int
    actual_lead_time_days: int
    received_date: str
    status: str

    @property
    def delay_days(self) -> int:
        return self.actual_lead_time_days - self.expected_lead_time_days

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["delay_days"] = self.delay_days
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PurchaseOrder":
        clean = {key: value for key, value in data.items() if key != "delay_days"}
        return cls(**clean)


@dataclass(frozen=True)
class SalesRecord:
    record_id: int
    date: str
    sku_id: str
    warehouse_id: str
    units_sold: int
    demand: int
    stock_on_hand: int
    lost_units: int
    stockout: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SalesRecord":
        return cls(**data)


@dataclass(frozen=True)
class QualityIssue:
    record_id: int
    code: str
    field: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ETLSummary:
    seen: int = 0
    accepted: int = 0
    rejected_missing: int = 0
    rejected_negative: int = 0
    rejected_invalid: int = 0
    duplicates_skipped: int = 0
    entities_written: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
