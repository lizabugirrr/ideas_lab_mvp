"""CLI:
    laser-mvp process <order.json> [--catalog data/materials.json] [--svg out/]
    laser-mvp check-dxf <part.dxf> [--thickness 3] [--svg report.svg] [--fix fixed.dxf]
    laser-mvp serve [--host 127.0.0.1] [--port 8000]
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .models import Catalog, Order
from .pipeline import process_order
from .svg import dxf_report_to_svg, sheet_to_svg


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="laser-mvp")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("process", help="Валідувати заявку, розкроїти та порахувати вартість")
    p.add_argument("order", type=Path)
    p.add_argument("--catalog", type=Path, default=Path("data/materials.json"))
    p.add_argument("--svg", type=Path, help="Тека для SVG-схем розкрою")
    d = sub.add_parser("check-dxf", help="Перевірити креслення DXF перед замовленням")
    d.add_argument("dxf", type=Path)
    d.add_argument("--thickness", type=float, help="Товщина металу, мм (для перевірки отворів)")
    d.add_argument("--max-gap", type=float, default=15.0, help="Макс. розрив для автоз'єднання, мм")
    d.add_argument("--svg", type=Path, help="Зберегти креслення з підсвіткою проблем")
    d.add_argument("--fix", type=Path, help="Зберегти DXF з автоматично з'єднаними розривами")
    w = sub.add_parser("serve", help="Запустити API вебзастосунку")
    w.add_argument("--host", default="127.0.0.1")
    w.add_argument("--port", type=int, default=8000)
    w.add_argument("--reload", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "serve":
        import uvicorn

        uvicorn.run("laser_mvp.web.app:create_app", factory=True, host=args.host,
                    port=args.port, reload=args.reload)
        return 0
    if args.cmd == "check-dxf":
        return _check_dxf(args)

    catalog = Catalog.load(args.catalog)
    result = process_order(Order.load(args.order), catalog)
    print(json.dumps(result.summary(), ensure_ascii=False, indent=2))

    if args.svg and result.nesting:
        args.svg.mkdir(parents=True, exist_ok=True)
        for i, sheet in enumerate(result.nesting.sheets, 1):
            sheet_to_svg(sheet, args.svg / f"{result.order.order_id}_sheet{i}.svg")

    return 0 if result.status != "rejected" else 2


def _check_dxf(args: argparse.Namespace) -> int:
    from .dxf_check import analyze_dxf, apply_gap_fixes

    report = analyze_dxf(args.dxf, args.thickness, args.max_gap)
    w, h = report.size
    print(json.dumps({
        "file": str(args.dxf),
        "ok": report.ok,
        "size_mm": [round(w, 2), round(h, 2)],
        "cut_length_mm": round(report.cut_length, 1),
        "contours": len(report.contours),
        "open_contours": report.open_contours,
        "net_area_mm2": round(report.net_area, 1),
        "autofixable_gaps": [round(f.distance, 3) for f in report.gap_fixes],
        "issues": [asdict(i) for i in report.issues],
    }, ensure_ascii=False, indent=2))
    if args.svg:
        dxf_report_to_svg(report, args.svg)
    if args.fix:
        if report.gap_fixes:
            n = apply_gap_fixes(args.dxf, args.fix, report)
            print(f"З'єднано розривів: {n} → {args.fix}", file=sys.stderr)
        else:
            print("Розривів для автоз'єднання немає, файл не створено", file=sys.stderr)
    return 0 if report.ok else 2


if __name__ == "__main__":
    sys.exit(main())
