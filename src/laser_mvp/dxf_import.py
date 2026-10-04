"""Імпорт деталі з DXF (потрібно `pip install .[dxf]`)."""

from __future__ import annotations

from pathlib import Path

from .dxf_check import analyze_dxf
from .models import Hole, Part


def part_from_dxf(path: str | Path, quantity: int, part_id: str | None = None) -> Part:
    report = analyze_dxf(path)
    width, height = report.size
    holes = [
        Hole(diameter_mm=min(h.bbox[2] - h.bbox[0], h.bbox[3] - h.bbox[1])) for h in report.holes
    ]
    return Part(
        id=part_id or Path(path).stem,
        width_mm=width,
        height_mm=height,
        quantity=quantity,
        shape="dxf",
        holes=holes,
        cut_length_mm=report.cut_length,
        area_mm2=report.net_area if report.open_contours == 0 else None,
        open_contours=report.open_contours,
        dxf_path=str(path),
        # small_hole перевіряє validate_order з товщиною із заявки
        dxf_issues=[i for i in report.issues if i.code != "small_hole"],
    )
