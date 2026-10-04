"""Повний конвеєр: заявка → валідація → розкрій → кошторис."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .estimate import Estimate, estimate_order
from .models import Catalog, Order
from .nesting import NestingResult, nest_order
from .validation import ValidationResult, validate_order


@dataclass
class ProcessedOrder:
    order: Order
    validation: ValidationResult
    nesting: NestingResult | None = None
    estimate: Estimate | None = None

    @property
    def status(self) -> str:
        if not self.validation.ok:
            return "rejected"
        if self.nesting and self.nesting.unplaced:
            return "needs_review"
        if any(i.level == "warning" for i in self.validation.issues):
            return "needs_review"
        return "accepted"

    def summary(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "order_id": self.order.order_id,
            "status": self.status,
            "issues": [asdict(i) for i in self.validation.issues],
        }
        if self.nesting:
            d["nesting"] = {
                "sheet_size_mm": self.nesting.sheet_size,
                "sheets": len(self.nesting.sheets),
                "utilization": round(self.nesting.utilization, 4),
                "per_sheet_utilization": [round(s.utilization, 4) for s in self.nesting.sheets],
                "unplaced": self.nesting.unplaced,
            }
        if self.estimate:
            d["estimate"] = {k: round(v, 2) for k, v in asdict(self.estimate).items()}
        return d


def process_order(order: Order, catalog: Catalog) -> ProcessedOrder:
    validation = validate_order(order, catalog)
    result = ProcessedOrder(order, validation)
    if not validation.ok:
        return result
    result.nesting = nest_order(order, catalog)
    result.estimate = estimate_order(order, catalog, result.nesting)
    return result
