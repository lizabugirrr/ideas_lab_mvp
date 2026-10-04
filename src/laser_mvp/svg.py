"""Візуалізація розкрою у SVG — для перевірки оператором."""

from __future__ import annotations

from pathlib import Path

from .dxf_check import DxfReport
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


def dxf_report_to_svg(report: DxfReport, path: str | Path, px: float = 800) -> None:
    """Креслення з підсвіткою: закриті контури — сині, розімкнені — червоні, подвійні лінії —
    фіолетові, вільні кінці — червоні кола, запропоновані з'єднання — помаранчевий пунктир."""
    x0, y0, x1, y1 = report.bbox
    w, h = max(x1 - x0, 1.0), max(y1 - y0, 1.0)
    pad = max(w, h) * 0.05
    sw = max(w, h) / 400
    vb = f"{x0 - pad} {-(y1 + pad)} {w + 2 * pad} {h + 2 * pad}"
    height_px = px * (h + 2 * pad) / (w + 2 * pad)
    out = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{px:.0f}" '
            f'height="{height_px:.0f}" viewBox="{vb}">'
        ),
        (
            f'<rect x="{x0 - pad}" y="{-(y1 + pad)}" width="{w + 2 * pad}" '
            f'height="{h + 2 * pad}" fill="#fff"/>'
        ),
        '<g transform="scale(1,-1)" fill="none" stroke-linecap="round" stroke-linejoin="round">',
    ]
    for s in report.strokes:
        closed = s.contour >= 0 and report.contours[s.contour].closed
        color = "#8250df" if s.duplicate else "#1f6feb" if closed else "#d1242f"
        pts = " ".join(f"{x:.3f},{y:.3f}" for x, y in s.points)
        tag = "polygon" if s.closed else "polyline"
        out.append(
            f'<{tag} points="{pts}" stroke="{color}" stroke-width="{sw:.3f}">'
            f"<title>{s.entity}</title></{tag}>"
        )
    for f in report.gap_fixes:
        out.append(
            f'<line x1="{f.a[0]}" y1="{f.a[1]}" x2="{f.b[0]}" y2="{f.b[1]}" stroke="#e3a008" '
            f'stroke-width="{sw:.3f}" stroke-dasharray="{sw * 3:.3f}">'
            f"<title>Розрив {f.distance:.2f} мм</title></line>"
        )
    for x, y in report.dangling:
        out.append(
            f'<circle cx="{x}" cy="{y}" r="{sw * 5:.3f}" stroke="#d1242f" '
            f'stroke-width="{sw:.3f}"/>'
        )
    out += ["</g>", "</svg>"]
    Path(path).write_text("\n".join(out), encoding="utf-8")
