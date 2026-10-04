import itertools

import pytest
from shapely.geometry import Point, box

from laser_mvp.smart_nest import NestItem, StockSheet, cut_parts, nest

GAP, MARGIN = 5.0, 10.0


def _check_layout(result):
    for usage in result.sheets:
        inner = usage.geometry.buffer(-MARGIN + 0.2)
        for p in usage.placements:
            assert inner.contains(p.geometry), f"{p.key} виходить за межі листа"
        for a, b in itertools.combinations(usage.placements, 2):
            assert a.geometry.distance(b.geometry) >= GAP - 0.25, f"{a.key} і {b.key} надто близько"


def _l_shape():
    return box(0, 0, 300, 300).difference(box(100, 100, 300, 300))


def test_mixed_items_share_one_sheet_without_overlaps():
    items = [
        NestItem("bracket", box(0, 0, 200, 120).difference(Point(30, 30).buffer(5)), 12),
        NestItem("washer", Point(0, 0).buffer(30).difference(Point(0, 0).buffer(10)), 30),
        NestItem("L", _l_shape(), 6),
    ]
    r = nest(items, [StockSheet(1, box(0, 0, 2000, 1000))], gap=GAP, margin=MARGIN,
             time_budget_s=1.0)
    assert r.complete and len(r.sheets) == 1
    assert {p.key for p in r.sheets[0].placements} == {"bracket", "washer", "L"}
    assert len(r.placements) == 48
    _check_layout(r)
    assert 0.5 < r.utilization <= 1.0


def test_l_shapes_interlock_better_than_bounding_boxes():
    stock = [StockSheet(1, box(0, 0, 3000, 1500))]
    r = nest([NestItem("L", _l_shape(), 8)], stock, gap=GAP, margin=MARGIN, time_budget_s=0.5)
    _check_layout(r)
    by_bbox = nest([NestItem("L", box(0, 0, 300, 300), 8)], stock, gap=GAP, margin=MARGIN,
                   time_budget_s=0.5)
    # контурний розкрій щільніший за габаритний
    assert r.consumed_area < 0.9 * by_bbox.consumed_area


def test_remnants_are_used_before_full_sheets():
    remnant = box(0, 0, 1500, 1500).difference(box(0, 0, 1000, 1000))  # Г-подібний залишок
    stock = [StockSheet("full", box(0, 0, 3000, 1500)), StockSheet("rem", remnant)]
    stock.sort(key=lambda s: s.geometry.area)
    r = nest([NestItem("p", box(0, 0, 150, 150), 6)], stock, gap=GAP, margin=MARGIN,
             time_budget_s=0.3)
    assert [s.sheet_id for s in r.sheets] == ["rem"]
    _check_layout(r)


def test_insufficient_stock_and_new_sheets():
    items = [NestItem("big", box(0, 0, 900, 900), 3)]
    stock = [StockSheet(1, box(0, 0, 1000, 1000))]
    r = nest(items, stock, gap=GAP, margin=MARGIN, time_budget_s=0.2)
    assert r.unplaced == {"big": 2}

    r = nest(items, stock, new_sheet_size=(2000, 1000), gap=GAP, margin=MARGIN, time_budget_s=0.2)
    assert r.complete
    assert [s.is_new for s in r.sheets] == [False, True]
    _check_layout(r)


def test_rotation_lets_long_part_fit():
    r = nest([NestItem("bar", box(0, 0, 50, 1400), 2)], [StockSheet(1, box(0, 0, 2000, 1000))],
             gap=GAP, margin=MARGIN, time_budget_s=0.2)
    assert r.complete
    assert all(p.rotation in (90, 270) for p in r.placements)
    _check_layout(r)


def test_cut_parts_leaves_real_remnant_geometry():
    sheet = box(0, 0, 1000, 500)
    part = box(10, 10, 410, 490).difference(Point(200, 250).buffer(50))
    rest = cut_parts(sheet, [part])
    # Вміст отвору — відхід, а не залишок
    assert rest.area == pytest.approx(1000 * 500 - 400 * 480, rel=0.01)
    assert not rest.contains(Point(200, 250))


def test_deterministic_for_same_seed():
    items = [NestItem("a", box(0, 0, 120, 80), 10), NestItem("b", box(0, 0, 60, 200), 7)]
    stock = [StockSheet(1, box(0, 0, 1000, 1000))]
    r1 = nest(items, stock, time_budget_s=10, seed=3)
    r2 = nest(items, stock, time_budget_s=10, seed=3)
    assert [p.geometry.wkt for p in r1.placements] == [p.geometry.wkt for p in r2.placements]


def test_empty_stock_returns_everything_unplaced():
    r = nest([NestItem("a", box(0, 0, 10, 10), 3)], [])
    assert r.unplaced == {"a": 3} and not r.sheets
