"""CLI: laser-mvp process <order.json> [--catalog data/materials.json] [--svg out/]"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .models import Catalog, Order
from .pipeline import process_order
from .svg import sheet_to_svg


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="laser-mvp")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("process", help="Валідувати заявку, розкроїти та порахувати вартість")
    p.add_argument("order", type=Path)
    p.add_argument("--catalog", type=Path, default=Path("data/materials.json"))
    p.add_argument("--svg", type=Path, help="Тека для SVG-схем розкрою")
    args = ap.parse_args(argv)

    catalog = Catalog.load(args.catalog)
    result = process_order(Order.load(args.order), catalog)
    print(json.dumps(result.summary(), ensure_ascii=False, indent=2))

    if args.svg and result.nesting:
        args.svg.mkdir(parents=True, exist_ok=True)
        for i, sheet in enumerate(result.nesting.sheets, 1):
            sheet_to_svg(sheet, args.svg / f"{result.order.order_id}_sheet{i}.svg")

    return 0 if result.status != "rejected" else 2


if __name__ == "__main__":
    sys.exit(main())
