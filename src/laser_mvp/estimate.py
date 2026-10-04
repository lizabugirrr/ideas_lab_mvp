"""Оцінка вартості та часу порізки."""

from __future__ import annotations

from dataclasses import dataclass

from .models import Catalog, Order
from .nesting import NestingResult


@dataclass
class Estimate:
    cut_length_m: float
    cut_time_min: float
    material_kg: float
    material_cost: float
    machine_cost: float
    total_cost: float


def estimate_order(order: Order, catalog: Catalog, nesting: NestingResult) -> Estimate:
    mat = catalog.materials[order.material]
    spec = catalog.thickness_spec(order.material, order.thickness_mm)
    assert spec is not None
    pr = catalog.pricing

    cut_len = sum(p.perimeter_mm * p.quantity for p in order.parts)
    pierces = sum(p.pierces * p.quantity for p in order.parts)
    cut_min = cut_len / spec["cut_speed_mm_min"] + pierces * pr["pierce_time_s"] / 60

    # Списуємо повні листи — так чесніше для MVP; облік ділових залишків у roadmap
    volume_m3 = nesting.total_sheet_area * order.thickness_mm / 1e9
    kg = volume_m3 * mat["density_kg_m3"]
    material_cost = kg * mat["price_per_kg"]
    machine_cost = cut_min / 60 * pr["machine_rate_per_hour"]
    return Estimate(
        cut_length_m=cut_len / 1000,
        cut_time_min=cut_min,
        material_kg=kg,
        material_cost=material_cost,
        machine_cost=machine_cost,
        total_cost=material_cost + machine_cost + pr["setup_fee"],
    )
