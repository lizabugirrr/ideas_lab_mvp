from pathlib import Path

import pytest

from laser_mvp.models import Catalog, Order, Part
from laser_mvp.nesting import nest_order
from laser_mvp.pipeline import process_order
from laser_mvp.validation import validate_order

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def catalog() -> Catalog:
    return Catalog.load(ROOT / "data/materials.json")


def _order(parts, material="steel_s235", thickness=3):
    return Order("T", "test", material, thickness, parts)


def test_valid_example_is_accepted(catalog):
    res = process_order(Order.load(ROOT / "data/examples/order_ok.json"), catalog)
    assert res.status == "accepted"
    assert res.nesting.utilization > 0.3
    assert res.estimate.total_cost > 0


def test_bad_example_is_rejected(catalog):
    res = process_order(Order.load(ROOT / "data/examples/order_bad.json"), catalog)
    codes = {i.code for i in res.validation.issues}
    assert res.status == "rejected"
    assert {"unsupported_thickness", "too_large", "bad_dimensions", "small_hole"} <= codes


def test_unknown_material(catalog):
    res = validate_order(_order([Part("a", 10, 10, 1)], material="gold"), catalog)
    assert not res.ok


def test_no_overlaps_and_within_margins(catalog):
    order = _order([Part("a", 400, 250, 30), Part("b", 130, 90, 80), Part("c", 900, 40, 12)])
    res = nest_order(order, catalog)
    margin = catalog.machine["sheet_margin_mm"]
    gap = catalog.machine["part_gap_mm"]
    placed = sum(len(s.placements) for s in res.sheets)
    assert placed == 122 and not res.unplaced
    for s in res.sheets:
        for p in s.placements:
            assert p.x >= margin - 1e-6 and p.y >= margin - 1e-6
            assert p.x + p.w <= s.width - margin + 1e-6
            assert p.y + p.h <= s.height - margin + 1e-6
        ps = s.placements
        for i in range(len(ps)):
            for j in range(i + 1, len(ps)):
                a, b = ps[i], ps[j]
                sep = (
                    a.x + a.w + gap <= b.x + 1e-6 or b.x + b.w + gap <= a.x + 1e-6
                    or a.y + a.h + gap <= b.y + 1e-6 or b.y + b.h + gap <= a.y + 1e-6
                )
                assert sep, f"{a} overlaps {b}"


def test_rotation_used_for_long_parts(catalog):
    # 1400 мм по висоті не влазить у 1480 мм без повороту на лист 2000x1000
    res = nest_order(_order([Part("long", 100, 1400, 3)]), catalog)
    assert not res.unplaced
    assert any(p.rotated for s in res.sheets for p in s.placements)


def test_picks_smaller_sheet_when_enough(catalog):
    res = nest_order(_order([Part("small", 100, 100, 4)]), catalog)
    assert res.sheet_size == (2000.0, 1000.0)
    assert len(res.sheets) == 1
