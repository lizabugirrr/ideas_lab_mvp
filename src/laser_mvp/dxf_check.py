"""Аналіз DXF-креслення перед порізкою.

Збирає з окремих сутностей (LINE, ARC, LWPOLYLINE, SPLINE, блоки ...) контури і знаходить
типові проблеми підготовки файлу:

* розімкнені контури — кінці ліній «роз'їхались», з пропозицією з'єднати розрив;
* розгалуження (T-подібні з'єднання, накладені лінії);
* подвійні лінії — верстат ріже двічі;
* текст, розміри, штрихування, які не ріжуться;
* невказані або нестандартні одиниці виміру;
* отвори, менші за товщину металу.

Потрібен `pip install .[dxf]`.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .models import Issue

Point = tuple[float, float]

JOIN_TOL_MM = 0.01  # кінці ближче за це вважаємо з'єднаними
MAX_AUTOFIX_GAP_MM = 15.0  # розриви до цього розміру пропонуємо з'єднати автоматично
FLATTEN_SAGITTA_MM = 0.05

# $INSUNITS → множник до мм; 0 — одиниці не вказані
UNIT_TO_MM = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0}

NON_CUT_TYPES = {
    "TEXT", "MTEXT", "DIMENSION", "HATCH", "LEADER", "MLEADER", "POINT", "SOLID", "IMAGE",
    "ATTRIB", "ATTDEF", "WIPEOUT",
}
CUT_TYPES = {"LINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE", "LWPOLYLINE", "POLYLINE"}


@dataclass
class Stroke:
    """Одна лінія різу, сплощена до ламаної, у мм."""

    points: list[Point]
    closed: bool
    entity: str  # напр. "LINE #2A" — для повідомлень
    contour: int = -1
    duplicate: bool = False  # повністю повторює іншу лінію — у топології не враховується

    @property
    def segments(self) -> list[tuple[Point, Point]]:
        n = len(self.points)
        return [(self.points[i], self.points[(i + 1) % n]) for i in range(n if self.closed else n - 1)]

    @property
    def length(self) -> float:
        return sum(_dist(a, b) for a, b in self.segments)


@dataclass
class Contour:
    strokes: list[int]
    closed: bool
    polygon: list[Point] = field(default_factory=list)
    area: float = 0.0
    bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    outer: bool = False


@dataclass
class GapFix:
    a: Point
    b: Point

    @property
    def distance(self) -> float:
        return _dist(self.a, self.b)


@dataclass
class DxfReport:
    strokes: list[Stroke] = field(default_factory=list)
    contours: list[Contour] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    gap_fixes: list[GapFix] = field(default_factory=list)
    dangling: list[Point] = field(default_factory=list)
    unit_scale: float = 1.0

    @property
    def ok(self) -> bool:
        return not any(i.level == "error" for i in self.issues)

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        pts = [p for s in self.strokes for p in s.points]
        if not pts:
            return (0.0, 0.0, 0.0, 0.0)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    @property
    def size(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.bbox
        return (x1 - x0, y1 - y0)

    @property
    def cut_length(self) -> float:
        return sum(s.length for s in self.strokes)

    @property
    def open_contours(self) -> int:
        return sum(1 for c in self.contours if not c.closed)

    @property
    def holes(self) -> list[Contour]:
        return [c for c in self.contours if c.closed and not c.outer]

    @property
    def net_area(self) -> float:
        outer = sum(c.area for c in self.contours if c.closed and c.outer)
        return max(outer - sum(c.area for c in self.holes), 0.0)

    def add(self, level: str, code: str, message: str) -> None:
        self.issues.append(Issue(level, code, message))


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _fmt(p: Point) -> str:
    return f"({p[0]:.1f}; {p[1]:.1f})"


def _shoelace(poly: list[Point]) -> float:
    n = len(poly)
    return abs(sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1]
                   for i in range(n))) / 2


def _bbox(points: list[Point]) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _bbox_inside(inner: tuple, outer: tuple) -> bool:
    return (inner[0] >= outer[0] and inner[1] >= outer[1]
            and inner[2] <= outer[2] and inner[3] <= outer[3] and inner != outer)


# ---------------------------------------------------------------- читання DXF


def _extract(entities, scale: float, report: DxfReport, skipped: dict[str, int]) -> None:
    from ezdxf import path as ezpath

    for e in entities:
        kind = e.dxftype()
        if kind == "INSERT":
            _extract(e.virtual_entities(), scale, report, skipped)
            continue
        if kind not in CUT_TYPES:
            skipped[kind] += 1
            continue
        label = f"{kind} #{e.dxf.handle}" if e.dxf.handle else kind
        if kind == "LINE":
            pts = [tuple(e.dxf.start)[:2], tuple(e.dxf.end)[:2]]
        else:
            pts = [(v.x, v.y) for v in ezpath.make_path(e).flattening(FLATTEN_SAGITTA_MM)]
        pts = [(x * scale, y * scale) for x, y in pts]
        # прибираємо послідовні дублікати точок
        pts = [p for i, p in enumerate(pts) if i == 0 or _dist(p, pts[i - 1]) > 1e-9]
        if len(pts) < 2:
            report.add("warning", "zero_length", f"{label}: лінія нульової довжини")
            continue
        closed = len(pts) > 2 and _dist(pts[0], pts[-1]) <= JOIN_TOL_MM
        if closed:
            pts = pts[:-1]
        report.strokes.append(Stroke(pts, closed, label))


# ---------------------------------------------------------------- топологія


class _NodeIndex:
    """Кластеризує кінці ліній, що лежать ближче за tol, у спільні вузли."""

    def __init__(self, tol: float) -> None:
        self.tol = tol
        self.grid: dict[tuple[int, int], list[int]] = defaultdict(list)
        self.points: list[Point] = []

    def get(self, p: Point) -> int:
        cx, cy = round(p[0] / self.tol), round(p[1] / self.tol)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for n in self.grid[(cx + dx, cy + dy)]:
                    if _dist(self.points[n], p) <= self.tol:
                        return n
        self.points.append(p)
        self.grid[(cx, cy)].append(len(self.points) - 1)
        return len(self.points) - 1


def _build_contours(report: DxfReport) -> None:
    nodes = _NodeIndex(JOIN_TOL_MM)
    ends: dict[int, tuple[int, int]] = {}
    for i, s in enumerate(report.strokes):
        if s.duplicate:
            continue
        if s.closed:
            c = Contour([i], True, list(s.points))
            s.contour = len(report.contours)
            report.contours.append(c)
        else:
            ends[i] = (nodes.get(s.points[0]), nodes.get(s.points[-1]))

    adj: dict[int, list[int]] = defaultdict(list)
    for i, (a, b) in ends.items():
        adj[a].append(i)
        adj[b].append(i)

    # Компоненти зв'язності графа «вузли — лінії»
    seen_edges: set[int] = set()
    branch_points: list[Point] = []
    for start in ends:
        if start in seen_edges:
            continue
        comp_edges, comp_nodes, stack = [], set(), [start]
        seen_edges.add(start)
        while stack:
            e = stack.pop()
            comp_edges.append(e)
            for n in ends[e]:
                comp_nodes.add(n)
                for nxt in adj[n]:
                    if nxt not in seen_edges:
                        seen_edges.add(nxt)
                        stack.append(nxt)

        degrees = {n: len(adj[n]) for n in comp_nodes}
        dangling = [n for n, d in degrees.items() if d == 1]
        branch_points += [nodes.points[n] for n, d in degrees.items() if d > 2]
        closed = not dangling
        contour = Contour(sorted(comp_edges), closed)
        if closed and all(d == 2 for d in degrees.values()):
            contour.polygon = _walk(comp_edges[0], ends, adj, report.strokes)
        idx = len(report.contours)
        for e in comp_edges:
            report.strokes[e].contour = idx
        report.contours.append(contour)
        report.dangling += [nodes.points[n] for n in dangling]

    for c in report.contours:
        if c.polygon:
            c.area = _shoelace(c.polygon)
            c.bbox = _bbox(c.polygon)
        else:
            c.bbox = _bbox([p for i in c.strokes for p in report.strokes[i].points])

    # Отвір — замкнений контур усередині іншого (зокрема й розімкненого зовнішнього)
    for c in report.contours:
        if c.closed:
            c.outer = not any(_bbox_inside(c.bbox, o.bbox) for o in report.contours if o is not c)

    if branch_points:
        report.add(
            "warning",
            "branching",
            f"{len(branch_points)} точок, де сходяться понад дві лінії (T-подібні з'єднання "
            f"або накладені лінії), напр. {_fmt(branch_points[0])}",
        )


def _walk(e0: int, ends, adj, strokes: list[Stroke]) -> list[Point]:
    poly: list[Point] = []
    used: set[int] = set()
    node, e = ends[e0][0], e0
    while True:
        used.add(e)
        a, b = ends[e]
        pts = strokes[e].points
        seq, node = (pts, b) if a == node else (pts[::-1], a)
        poly.extend(seq[:-1])
        nxt = [x for x in adj[node] if x not in used]
        if not nxt:
            return poly
        e = nxt[0]


# ---------------------------------------------------------------- перевірки


def _propose_gap_fixes(report: DxfReport, max_gap: float) -> None:
    pts = report.dangling
    pairs = sorted(
        (_dist(pts[i], pts[j]), i, j) for i in range(len(pts)) for j in range(i + 1, len(pts))
    )
    used: set[int] = set()
    for d, i, j in pairs:
        if d > max_gap:
            break
        if i in used or j in used:
            continue
        used.update((i, j))
        report.gap_fixes.append(GapFix(pts[i], pts[j]))

    for fix in report.gap_fixes:
        report.add(
            "error",
            "open_contour",
            f"Розімкнений контур: кінці роз'їхались на {fix.distance:.2f} мм "
            f"між {_fmt(fix.a)} і {_fmt(fix.b)} — можна з'єднати автоматично",
        )
    for i, p in enumerate(pts):
        if i not in used:
            report.add(
                "error",
                "dangling_end",
                f"Кінець лінії в {_fmt(p)} ні з чим не з'єднаний, а поруч (до {max_gap:.0f} мм) "
                "немає пари — потрібне ручне виправлення",
            )


def _seg_key(a: Point, b: Point) -> tuple:
    ra, rb = (round(a[0], 2), round(a[1], 2)), (round(b[0], 2), round(b[1], 2))
    return (ra, rb) if ra <= rb else (rb, ra)


def _mark_duplicates(report: DxfReport) -> None:
    """Лінія — дублікат, якщо кожен її відрізок уже є в якійсь іншій лінії
    (напр. LINE поверх ребра полілінії). Із двох однакових ліній дублікатом стає одна."""
    owners: dict[tuple, set[int]] = defaultdict(set)
    for i, s in enumerate(report.strokes):
        for a, b in s.segments:
            owners[_seg_key(a, b)].add(i)
    dupes = 0
    for i, s in enumerate(report.strokes):
        keys = [_seg_key(a, b) for a, b in s.segments]
        if keys and all(owners[k] - {i} for k in keys):
            s.duplicate = True
            dupes += 1
            for k in keys:
                owners[k].discard(i)
    if dupes:
        report.add(
            "warning",
            "duplicate_geometry",
            f"{dupes} подвійних ліній — верстат пройде одним місцем двічі (зайвий час і перепал)",
        )


def check_small_features(report: DxfReport, thickness_mm: float) -> None:
    for h in report.holes:
        size = min(h.bbox[2] - h.bbox[0], h.bbox[3] - h.bbox[1])
        if size < thickness_mm:
            report.add(
                "warning",
                "small_hole",
                f"Отвір {size:.1f} мм біля {_fmt((h.bbox[0], h.bbox[1]))} менший за товщину "
                f"{thickness_mm} мм — можливий брак, рекомендується свердління",
            )


def analyze_dxf(
    path: str | Path,
    thickness_mm: float | None = None,
    max_autofix_gap_mm: float = MAX_AUTOFIX_GAP_MM,
) -> DxfReport:
    import ezdxf

    doc = ezdxf.readfile(str(path))
    report = DxfReport()

    units = doc.header.get("$INSUNITS", 0)
    if units == 0:
        report.add("warning", "units_unknown", "Одиниці виміру не вказані — вважаємо, що це мм")
    elif units in UNIT_TO_MM:
        report.unit_scale = UNIT_TO_MM[units]
        if units != 4:
            report.add(
                "warning",
                "units_converted",
                f"Креслення не в мм (код $INSUNITS={units}) — перераховано ×{report.unit_scale}",
            )
    else:
        report.add("warning", "units_unsupported", f"Невідомі одиниці $INSUNITS={units}, вважаємо мм")

    skipped: dict[str, int] = defaultdict(int)
    _extract(doc.modelspace(), report.unit_scale, report, skipped)

    non_cut = {k: v for k, v in skipped.items() if k in NON_CUT_TYPES}
    other = {k: v for k, v in skipped.items() if k not in NON_CUT_TYPES}
    if non_cut:
        listed = ", ".join(f"{k}×{v}" for k, v in sorted(non_cut.items()))
        report.add(
            "warning",
            "non_cut_entity",
            f"Елементи, які не ріжуться: {listed} — видаліть або підтвердіть, що це лише примітки",
        )
    if other:
        listed = ", ".join(f"{k}×{v}" for k, v in sorted(other.items()))
        report.add("warning", "unsupported_entity", f"Непідтримувані елементи пропущено: {listed}")

    if not report.strokes:
        report.add("error", "empty_drawing", "У кресленні немає жодної лінії різу")
        return report

    _mark_duplicates(report)
    _build_contours(report)
    _propose_gap_fixes(report, max_autofix_gap_mm)

    outers = [c for c in report.contours if c.closed and c.outer]
    if len(outers) > 1:
        report.add(
            "warning",
            "multiple_parts",
            f"У файлі {len(outers)} окремих зовнішніх контурів — це кілька деталей? "
            "Уточніть кількість для кожної",
        )
    if thickness_mm is not None:
        check_small_features(report, thickness_mm)
    return report


def apply_gap_fixes(src: str | Path, dst: str | Path, report: DxfReport) -> int:
    """Додає перемички на місці розривів (шар AUTOFIX) і зберігає новий файл."""
    import ezdxf

    doc = ezdxf.readfile(str(src))
    if "AUTOFIX" not in doc.layers:
        doc.layers.add("AUTOFIX", color=1)
    msp = doc.modelspace()
    k = report.unit_scale
    for fix in report.gap_fixes:
        msp.add_line(
            (fix.a[0] / k, fix.a[1] / k), (fix.b[0] / k, fix.b[1] / k), dxfattribs={"layer": "AUTOFIX"}
        )
    doc.saveas(str(dst))
    return len(report.gap_fixes)
