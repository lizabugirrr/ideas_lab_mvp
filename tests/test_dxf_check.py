import math
from pathlib import Path

import pytest

ezdxf = pytest.importorskip("ezdxf")

from laser_mvp.dxf_check import analyze_dxf, apply_fixes, apply_gap_fixes
from laser_mvp.models import Catalog, Order
from laser_mvp.pipeline import process_order
from laser_mvp.svg import dxf_report_to_svg

ROOT = Path(__file__).resolve().parents[1]


def _doc(units=4):
    doc = ezdxf.new()
    doc.header["$INSUNITS"] = units
    return doc, doc.modelspace()


def _rect_lines(msp, w, h, gap_corner=0.0):
    msp.add_line((0, 0), (w, 0))
    msp.add_line((w, 0), (w, h))
    msp.add_line((w, h), (0, h))
    msp.add_line((0, h), (0, gap_corner))  # gap_corner > 0 — кут не зійшовся


def _save(doc, tmp_path, name="part.dxf"):
    p = tmp_path / name
    doc.saveas(p)
    return p


def test_clean_part(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 200, 100)
    msp.add_circle((50, 50), 5)
    msp.add_lwpolyline([(120, 30), (160, 30), (160, 70), (120, 70)], close=True)
    r = analyze_dxf(_save(doc, tmp_path))
    assert r.ok and not r.issues
    assert r.size == pytest.approx((200, 100))
    assert r.open_contours == 0 and len(r.holes) == 2
    assert r.net_area == pytest.approx(200 * 100 - math.pi * 25 - 40 * 40, rel=1e-3)
    assert r.cut_length == pytest.approx(600 + 10 * math.pi + 160, rel=1e-3)


def test_gap_is_found_and_fixed(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 200, 100, gap_corner=9.8)
    src = _save(doc, tmp_path)
    r = analyze_dxf(src)
    assert not r.ok
    assert [i.code for i in r.issues] == ["open_contour"]
    assert r.gap_fixes[0].distance == pytest.approx(9.8)

    fixed = tmp_path / "fixed.dxf"
    assert apply_gap_fixes(src, fixed, r) == 1
    r2 = analyze_dxf(fixed)
    assert r2.ok and r2.open_contours == 0


def test_gap_too_big_needs_manual_fix(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 200, 100, gap_corner=60)
    r = analyze_dxf(_save(doc, tmp_path))
    assert {i.code for i in r.issues} == {"dangling_end"}
    assert not r.gap_fixes


def test_duplicates_and_text(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 100, 100)
    msp.add_line((0, 0), (100, 0))  # подвійна лінія
    msp.add_text("Деталь 1", dxfattribs={"insert": (10, 10)})
    codes = {i.code for i in analyze_dxf(_save(doc, tmp_path)).issues}
    assert codes == {"duplicate_geometry", "non_cut_entity"}


def test_branching(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 100, 100)
    msp.add_line((0, 0), (-20, -20))  # «хвіст» з кута
    codes = {i.code for i in analyze_dxf(_save(doc, tmp_path)).issues}
    assert {"branching", "dangling_end"} <= codes


def test_line_over_polyline_edge_is_duplicate_not_dangling(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 200, 100)
    msp.add_lwpolyline([(90, 50), (150, 50), (150, 90), (90, 90)], close=True)
    msp.add_line((90, 50), (150, 50))
    r = analyze_dxf(_save(doc, tmp_path))
    assert [i.code for i in r.issues] == ["duplicate_geometry"]
    assert len(r.holes) == 1


def test_hole_inside_open_outer_is_not_extra_part(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 200, 100, gap_corner=5)
    msp.add_circle((50, 50), 5)
    msp.add_circle((150, 50), 5)
    codes = {i.code for i in analyze_dxf(_save(doc, tmp_path)).issues}
    assert codes == {"open_contour"}


def test_arcs_and_blocks_form_closed_contour(tmp_path):
    doc, msp = _doc()
    blk = doc.blocks.new("SLOT")
    blk.add_line((0, 0), (50, 0))
    blk.add_arc((50, 10), 10, 270, 90)
    blk.add_line((50, 20), (0, 20))
    blk.add_arc((0, 10), 10, 90, 270)
    msp.add_blockref("SLOT", (100, 100))
    r = analyze_dxf(_save(doc, tmp_path))
    assert r.ok and r.open_contours == 0
    assert r.size == pytest.approx((70, 20), abs=0.01)


def test_inch_units_converted(tmp_path):
    doc, msp = _doc(units=1)
    msp.add_lwpolyline([(0, 0), (2, 0), (2, 1), (0, 1)], close=True)
    r = analyze_dxf(_save(doc, tmp_path))
    assert r.size == pytest.approx((50.8, 25.4))
    assert "units_converted" in {i.code for i in r.issues}


def test_small_hole_vs_thickness(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 100, 100)
    msp.add_circle((50, 50), 1.5)
    codes = {i.code for i in analyze_dxf(_save(doc, tmp_path), thickness_mm=5).issues}
    assert codes == {"small_hole"}


def test_multiple_parts_warning(tmp_path):
    doc, msp = _doc()
    msp.add_lwpolyline([(0, 0), (10, 0), (10, 10), (0, 10)], close=True)
    msp.add_lwpolyline([(50, 0), (60, 0), (60, 10), (50, 10)], close=True)
    assert "multiple_parts" in {i.code for i in analyze_dxf(_save(doc, tmp_path)).issues}


def test_svg_report(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 200, 100, gap_corner=5)
    r = analyze_dxf(_save(doc, tmp_path))
    out = tmp_path / "r.svg"
    dxf_report_to_svg(r, out)
    svg = out.read_text()
    assert "#d1242f" in svg and "#e3a008" in svg


def test_order_with_dxf_parts(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 200, 100)
    msp.add_circle((50, 50), 1)  # Ø2 < 3 мм
    _save(doc, tmp_path, "good.dxf")
    doc, msp = _doc()
    _rect_lines(msp, 200, 100, gap_corner=3)
    _save(doc, tmp_path, "broken.dxf")

    catalog = Catalog.load(ROOT / "data/materials.json")
    base = {"order_id": "D1", "material": "steel_s235", "thickness_mm": 3}
    ok = Order.from_dict({**base, "parts": [{"dxf": "good.dxf", "quantity": 5}]}, tmp_path)
    res = process_order(ok, catalog)
    assert res.status == "needs_review"  # лише попередження про малий отвір
    assert [i.code for i in res.validation.issues] == ["small_hole"]
    assert res.nesting and not res.nesting.unplaced

    bad = Order.from_dict({**base, "parts": [{"dxf": "broken.dxf", "quantity": 5}]}, tmp_path)
    res = process_order(bad, catalog)
    assert res.status == "rejected"
    assert {i.code for i in res.validation.issues} == {"open_contour"}


def test_tiny_gap_0_1mm_is_detected_and_fixed_from_bytes(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 200, 100, gap_corner=0.1)
    data = _save(doc, tmp_path).read_bytes()
    r = analyze_dxf(data)
    (issue,) = r.issues
    assert issue.code == "open_contour" and issue.fix["action"] == "join"
    assert issue.at == pytest.approx((0, 0.05))
    fixed = analyze_dxf(apply_fixes(data, [issue.fix], r.unit_scale))
    assert fixed.ok and fixed.outline_exact


def test_circle_overlapping_edge_is_intersection_with_delete_fix(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 200, 100)
    msp.add_circle((200, 50), 10)  # коло налазить на правий край
    data = _save(doc, tmp_path).read_bytes()
    r = analyze_dxf(data)
    (issue,) = [i for i in r.issues if i.code == "intersection"]
    assert issue.level == "error" and issue.fix["action"] == "delete"
    fixed = analyze_dxf(apply_fixes(data, [issue.fix], r.unit_scale))
    assert fixed.ok and not fixed.issues


def test_duplicate_circle_delete_fix(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 200, 100)
    msp.add_circle((50, 50), 10)
    msp.add_circle((50, 50), 10)
    data = _save(doc, tmp_path).read_bytes()
    r = analyze_dxf(data)
    (issue,) = r.issues
    assert issue.code == "duplicate_geometry" and issue.fix["action"] == "delete"
    assert not analyze_dxf(apply_fixes(data, [issue.fix], r.unit_scale)).issues


def test_partial_overlap_reported_once(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 200, 100)
    msp.add_line((50, 0), (250, 0))  # частково лежить на нижньому ребрі
    codes = [i.code for i in analyze_dxf(_save(doc, tmp_path)).issues]
    assert codes.count("overlap") == 1


def test_outline_and_json(tmp_path):
    doc, msp = _doc()
    _rect_lines(msp, 200, 100)
    msp.add_circle((50, 50), 10)
    r = analyze_dxf(_save(doc, tmp_path))
    outline = r.outline()
    assert outline.area == pytest.approx(200 * 100 - math.pi * 100, rel=1e-3)
    j = r.to_json()
    assert j["pierces"] == 2 and j["outline_exact"]
    assert {s["status"] for s in j["strokes"]} == {"ok"}
