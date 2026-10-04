"""Візуалізація розкрою у SVG — для перевірки оператором."""

from __future__ import annotations

from pathlib import Path

from .nesting import Sheet

_COLORS = ["#4e79a7", "#f28e2b", "#59a14f", "#e15759", "#76b7b2", "#edc948", "#b07aa1"]


def sheet_to_svg(sheet: Sheet, path: str | Path, scale: float = 0.3) -> None:
    ids = sorted({p.part_id for p in sheet.placements})
    color = {pid: _COLORS[i % len(_COLORS)] for i, pid in enumerate(ids)}
    w, h = sheet.width * scale, sheet.height * scale
    out = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" '
            f'viewBox="0 0 {sheet.width} {sheet.height}">'
        ),
        f'<rect width="{sheet.width}" height="{sheet.height}" fill="#ddd" stroke="#333" stroke-width="4"/>',
    ]
    for p in sheet.placements:
        out.append(
            f'<rect x="{p.x}" y="{p.y}" width="{p.w}" height="{p.h}" fill="{color[p.part_id]}" '
            f'stroke="#000" stroke-width="1"><title>{p.part_id}</title></rect>'
        )
    out.append("</svg>")
    Path(path).write_text("\n".join(out), encoding="utf-8")
