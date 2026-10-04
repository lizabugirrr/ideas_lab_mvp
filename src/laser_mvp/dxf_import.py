"""Імпорт деталі з DXF (потрібно `pip install .[dxf]`)."""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path

from .models import Part


def part_from_dxf(path: str | Path, quantity: int, part_id: str | None = None) -> Part:
    import ezdxf
    from ezdxf import bbox
    from ezdxf.math import Vec2

    doc = ezdxf.readfile(str(path))
    msp = doc.modelspace()
    extents = bbox.extents(msp)
    if not extents.has_data:
        raise ValueError(f"{path}: креслення порожнє")

    cut_length = 0.0
    open_contours = 0
    for e in msp.query("LINE ARC CIRCLE LWPOLYLINE POLYLINE SPLINE ELLIPSE"):
        kind = e.dxftype()
        if kind == "CIRCLE":
            cut_length += 2 * 3.141592653589793 * e.dxf.radius
            continue
        pts = [Vec2(p) for p in e.flattening(0.05)] if hasattr(e, "flattening") else []
        if kind == "LINE":
            pts = [Vec2(e.dxf.start), Vec2(e.dxf.end)]
        cut_length += sum(a.distance(b) for a, b in pairwise(pts))
        if kind in ("LWPOLYLINE", "POLYLINE") and not e.is_closed and pts and not pts[0].isclose(pts[-1]):
            open_contours += 1

    size = extents.size
    return Part(
        id=part_id or Path(path).stem,
        width_mm=float(size.x),
        height_mm=float(size.y),
        quantity=quantity,
        shape="dxf",
        cut_length_mm=cut_length,
        open_contours=open_contours,
    )
