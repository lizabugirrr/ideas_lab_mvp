"""Розкрій листа: прямокутний nesting за алгоритмом MaxRects (Best Short Side Fit).

MVP працює з габаритними прямокутниками деталей. Справжній nesting за контуром
(no-fit polygon) — наступний етап, див. docs/roadmap.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Catalog, Order


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float

    def contains(self, o: Rect) -> bool:
        return (
            o.x >= self.x
            and o.y >= self.y
            and o.x + o.w <= self.x + self.w
            and o.y + o.h <= self.y + self.h
        )

    def intersects(self, o: Rect) -> bool:
        return not (
            o.x >= self.x + self.w
            or o.x + o.w <= self.x
            or o.y >= self.y + self.h
            or o.y + o.h <= self.y
        )


@dataclass
class Placement:
    part_id: str
    x: float
    y: float
    w: float
    h: float
    rotated: bool


@dataclass
class Sheet:
    width: float
    height: float
    placements: list[Placement] = field(default_factory=list)
    used_area: float = 0.0  # фактична площа деталей (з урахуванням отворів)

    @property
    def utilization(self) -> float:
        return self.used_area / (self.width * self.height)


class MaxRectsBin:
    def __init__(self, w: float, h: float) -> None:
        self.free: list[Rect] = [Rect(0, 0, w, h)]

    def find(self, w: float, h: float, allow_rotate: bool) -> tuple[Rect, bool] | None:
        best: tuple[float, float, Rect, bool] | None = None
        options = [(w, h, False)] + ([(h, w, True)] if allow_rotate and w != h else [])
        for fr in self.free:
            for rw, rh, rot in options:
                if rw <= fr.w and rh <= fr.h:
                    short = min(fr.w - rw, fr.h - rh)
                    long_ = max(fr.w - rw, fr.h - rh)
                    if best is None or (short, long_) < (best[0], best[1]):
                        best = (short, long_, Rect(fr.x, fr.y, rw, rh), rot)
        return (best[2], best[3]) if best else None

    def place(self, r: Rect) -> None:
        new_free: list[Rect] = []
        for fr in self.free:
            if not fr.intersects(r):
                new_free.append(fr)
                continue
            if r.x > fr.x:
                new_free.append(Rect(fr.x, fr.y, r.x - fr.x, fr.h))
            if r.x + r.w < fr.x + fr.w:
                new_free.append(Rect(r.x + r.w, fr.y, fr.x + fr.w - r.x - r.w, fr.h))
            if r.y > fr.y:
                new_free.append(Rect(fr.x, fr.y, fr.w, r.y - fr.y))
            if r.y + r.h < fr.y + fr.h:
                new_free.append(Rect(fr.x, r.y + r.h, fr.w, fr.y + fr.h - r.y - r.h))
        # Прибираємо вкладені вільні області
        self.free = [
            a for i, a in enumerate(new_free)
            if not any(j != i and b.contains(a) and (b != a or j < i) for j, b in enumerate(new_free))
        ]


@dataclass
class NestingResult:
    sheet_size: tuple[float, float]
    sheets: list[Sheet]
    unplaced: list[str]

    @property
    def total_sheet_area(self) -> float:
        return len(self.sheets) * self.sheet_size[0] * self.sheet_size[1]

    @property
    def utilization(self) -> float:
        if not self.sheets:
            return 0.0
        return sum(s.used_area for s in self.sheets) / self.total_sheet_area


def _nest_on_size(
    order: Order, sheet_w: float, sheet_h: float, gap: float, margin: float
) -> NestingResult:
    # Кожну деталь «роздуваємо» на gap, а робочу зону — теж на gap, щоб між деталями
    # лишався зазор, а від краю листа — рівно margin.
    work_w, work_h = sheet_w - 2 * margin + gap, sheet_h - 2 * margin + gap
    items = [p for p in order.parts for _ in range(p.quantity)]
    items.sort(key=lambda p: (max(p.width_mm, p.height_mm), p.width_mm * p.height_mm), reverse=True)

    sheets: list[Sheet] = []
    bins: list[MaxRectsBin] = []
    unplaced: list[str] = []
    for p in items:
        w, h = p.width_mm + gap, p.height_mm + gap
        placed = False
        for sheet, b in zip(sheets, bins):
            hit = b.find(w, h, allow_rotate=True)
            if hit:
                r, rot = hit
                b.place(r)
                sheet.placements.append(
                    Placement(p.id, r.x + margin, r.y + margin, r.w - gap, r.h - gap, rot)
                )
                sheet.used_area += p.net_area_mm2
                placed = True
                break
        if placed:
            continue
        b = MaxRectsBin(work_w, work_h)
        hit = b.find(w, h, allow_rotate=True)
        if hit is None:
            unplaced.append(p.id)
            continue
        r, rot = hit
        b.place(r)
        sheet = Sheet(sheet_w, sheet_h)
        sheet.placements.append(Placement(p.id, r.x + margin, r.y + margin, r.w - gap, r.h - gap, rot))
        sheet.used_area += p.net_area_mm2
        sheets.append(sheet)
        bins.append(b)
    return NestingResult((sheet_w, sheet_h), sheets, unplaced)


def nest_order(order: Order, catalog: Catalog) -> NestingResult:
    """Підбирає формат листа з каталогу, що дає мінімальну сумарну площу листів."""
    mat = catalog.materials[order.material]
    gap = catalog.machine["part_gap_mm"]
    margin = catalog.machine["sheet_margin_mm"]
    best: NestingResult | None = None
    for w, h in mat["sheets_mm"]:
        res = _nest_on_size(order, float(w), float(h), gap, margin)
        key = (len(res.unplaced), res.total_sheet_area)
        if best is None or key < (len(best.unplaced), best.total_sheet_area):
            best = res
    assert best is not None
    return best
