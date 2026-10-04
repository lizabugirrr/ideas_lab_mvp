"""Аналіз DXF-креслення перед порізкою.

Збирає з окремих сутностей (LINE, ARC, LWPOLYLINE, SPLINE, блоки ...) контури і знаходить
типові проблеми підготовки файлу:

* розімкнені контури — кінці ліній «роз'їхались» (навіть на 0.1 мм), з пропозицією з'єднати;
* розгалуження (T-подібні з'єднання);
* подвійні та накладені лінії — верстат ріже двічі;
* перетини контурів (напр. коло, що налазить на край деталі);
* текст, розміри, штрихування, які не ріжуться;
* невказані або нестандартні одиниці виміру;
* отвори, менші за товщину металу.

Кожна проблема має `id`, координати `at` і, якщо можливо, дію `fix`, яку застосовує
`apply_fixes`. Потрібен `pip install .[dxf]`.
"""

from __future__ import annotations

import io
import math
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .models import Issue

Point = tuple[float, float]

JOIN_TOL_MM = 0.01  # кінці ближче за це вважаємо з'єднаними
MAX_AUTOFIX_GAP_MM = 15.0  # розриви до цього розміру пропонуємо з'єднати автоматично
OVERLAP_TOL_MM = 0.05  # лінії ближче за це вважаємо накладеними
MIN_DUPLICATE_LEN_MM = 1.0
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
    handle: str | None = None  # None — сутність усередині блока, окремо не видаляється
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
        return _bbox(pts)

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
    def outers(self) -> list[Contour]:
        return [c for c in self.contours if c.closed and c.outer and c.polygon]

    @property
    def holes(self) -> list[Contour]:
        return [c for c in self.contours if c.closed and not c.outer]

    @property
    def net_area(self) -> float:
        return max(sum(c.area for c in self.outers) - sum(c.area for c in self.holes), 0.0)

    @property
    def pierces(self) -> int:
        """Кількість врізок: по одній на кожен контур."""
        return len(self.contours)

    def add(
        self,
        level: str,
        code: str,
        message: str,
        at: Point | None = None,
        fix: dict[str, Any] | None = None,
    ) -> None:
        n = sum(1 for i in self.issues if i.code == code) + 1
        self.issues.append(
            Issue(level, code, message, id=f"{code}-{n}",
                  at=(round(at[0], 3), round(at[1], 3)) if at else None, fix=fix)
        )

    def outline(self):
        """Геометрія деталі для розкрою (shapely): зовнішні контури з отворами.

        Якщо контури розімкнені, повертає опуклу оболонку всіх ліній — достатньо для
        оцінки ціни, але таку деталь має переглянути оператор (`outline_exact` = False).
        """
        from shapely import MultiPoint, Polygon, unary_union

        polys = []
        for o in self.outers:
            outer = Polygon(o.polygon).buffer(0)
            holes = [h for h in self.holes if _bbox_inside(h.bbox, o.bbox) and h.polygon]
            for h in holes:
                outer = outer.difference(Polygon(h.polygon).buffer(0))
            polys.append(outer)
        if self.open_contours or not polys:
            pts = [p for s in self.strokes for p in s.points]
            return MultiPoint(pts).convex_hull if len(pts) >= 3 else None
        return unary_union(polys)

    @property
    def outline_exact(self) -> bool:
        return self.open_contours == 0 and bool(self.outers)

    def to_json(self) -> dict[str, Any]:
        """Дані для візуалізації у браузері."""
        strokes = []
        for s in self.strokes:
            closed = s.contour >= 0 and self.contours[s.contour].closed
            strokes.append({
                "points": [[round(x, 3), round(y, 3)] for x, y in s.points],
                "closed": s.closed,
                "status": "duplicate" if s.duplicate else "ok" if closed else "open",
                "entity": s.entity,
            })
        w, h = self.size
        return {
            "ok": self.ok,
            "bbox": [round(v, 3) for v in self.bbox],
            "size_mm": [round(w, 2), round(h, 2)],
            "cut_length_mm": round(self.cut_length, 1),
            "pierces": self.pierces,
            "net_area_mm2": round(self.net_area, 1),
            "outline_exact": self.outline_exact,
            "hole_sizes_mm": sorted(
                round(min(h.bbox[2] - h.bbox[0], h.bbox[3] - h.bbox[1]), 2) for h in self.holes
            ),
            "unit_scale": self.unit_scale,
            "strokes": strokes,
            "issues": [
                {"id": i.id, "level": i.level, "code": i.code, "message": i.message,
                 "at": i.at, "fix": i.fix}
                for i in self.issues
            ],
        }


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


def load_doc(source: str | Path | bytes):
    """Читає DXF з файлу або байтів; `recover` переживає більшість пошкоджених файлів."""
    from ezdxf import recover

    if isinstance(source, bytes):
        doc, _ = recover.read(io.BytesIO(source))
    else:
        doc, _ = recover.readfile(str(source))
    return doc


def _extract(entities, scale: float, report: DxfReport, skipped: dict[str, int],
             in_block: bool = False) -> None:
    from ezdxf import path as ezpath

    for e in entities:
        kind = e.dxftype()
        if kind == "INSERT":
            _extract(e.virtual_entities(), scale, report, skipped, in_block=True)
            continue
        if kind not in CUT_TYPES:
            skipped[kind] += 1
            continue
        handle = None if in_block else e.dxf.handle
        label = f"{kind} #{handle}" if handle else f"{kind} (у блоці)"
        if kind == "LINE":
            pts = [tuple(e.dxf.start)[:2], tuple(e.dxf.end)[:2]]
        else:
            pts = [(v.x, v.y) for v in ezpath.make_path(e).flattening(FLATTEN_SAGITTA_MM)]
        pts = [(x * scale, y * scale) for x, y in pts]
        # прибираємо послідовні дублікати точок
        pts = [p for i, p in enumerate(pts) if i == 0 or _dist(p, pts[i - 1]) > 1e-9]
        if len(pts) < 2:
            report.add("warning", "zero_length", f"{label}: лінія нульової довжини",
                       at=pts[0] if pts else None,
                       fix={"action": "delete", "handle": handle} if handle else None)
            continue
        closed = len(pts) > 2 and _dist(pts[0], pts[-1]) <= JOIN_TOL_MM
        if closed:
            pts = pts[:-1]
        report.strokes.append(Stroke(pts, closed, label, handle))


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

    for p in branch_points:
        report.add(
            "warning",
            "branching",
            f"У точці {_fmt(p)} сходяться понад дві лінії (T-подібне з'єднання) — "
            "верстат не знатиме, куди різати далі",
            at=p,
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


def _join_fix(a: Point, b: Point) -> dict[str, Any]:
    return {"action": "join", "a": [a[0], a[1]], "b": [b[0], b[1]]}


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
        mid = ((fix.a[0] + fix.b[0]) / 2, (fix.a[1] + fix.b[1]) / 2)
        report.add(
            "error",
            "open_contour",
            f"Розімкнений контур: кінці роз'їхались на {fix.distance:.2f} мм "
            f"між {_fmt(fix.a)} і {_fmt(fix.b)}",
            at=mid,
            fix=_join_fix(fix.a, fix.b),
        )
    rest = [i for i in range(len(pts)) if i not in used]
    for i in rest:
        p = pts[i]
        # Пропонуємо найближчий вільний кінець, але це вже рішення користувача
        partner = min((j for j in rest if j != i), key=lambda j: _dist(p, pts[j]), default=None)
        fix = _join_fix(p, pts[partner]) if partner is not None and i < partner else None
        report.add(
            "error",
            "dangling_end",
            f"Кінець лінії в {_fmt(p)} ні з чим не з'єднаний, а поруч (до {max_gap:.0f} мм) "
            "немає пари" + (f" — найближчий кінець за {_dist(p, pts[partner]):.1f} мм"
                            if partner is not None else ""),
            at=p,
            fix=fix,
        )


def _mark_duplicates(report: DxfReport) -> None:
    """Дублікат — лінія, яку повністю покривають інші (подвійне коло, LINE поверх ребра
    полілінії, коротка лінія на довгій). Часткове накладання — окреме попередження."""
    from shapely import LineString, STRtree, unary_union

    lines = []
    for s in report.strokes:
        pts = s.points + [s.points[0]] if s.closed else s.points
        lines.append(LineString(pts))
    tree = STRtree(lines)
    alive = [True] * len(lines)

    def cover_of(i: int):
        near = [j for j in tree.query(lines[i].buffer(OVERLAP_TOL_MM)) if j != i and alive[j]]
        return unary_union([lines[j] for j in near]).buffer(OVERLAP_TOL_MM) if near else None

    for i, line in enumerate(lines):
        # Короткі лінії (напр. перемичка 0.1 мм після автоз'єднання) завжди лежать у допуску
        # сусідніх ліній — їх не вважаємо дублікатами
        if line.length <= MIN_DUPLICATE_LEN_MM:
            continue
        cover = cover_of(i)
        if cover is None or line.difference(cover).length > OVERLAP_TOL_MM * 2:
            continue
        s = report.strokes[i]
        s.duplicate = True
        alive[i] = False
        c = line.interpolate(0.5, normalized=True)
        report.add(
            "warning",
            "duplicate_geometry",
            f"{s.entity}: подвійна лінія — верстат пройде одним місцем двічі "
            "(зайвий час і перепал)",
            at=(c.x, c.y),
            fix={"action": "delete", "handle": s.handle} if s.handle else None,
        )

    reported: set[tuple[int, int]] = set()  # пара ліній дає одне попередження, а не два
    for i, line in enumerate(lines):
        cover = cover_of(i) if alive[i] else None
        if cover is None:
            continue
        overlap_len = line.length - line.difference(cover).length
        c = line.intersection(cover).centroid if overlap_len > 1.0 else None
        if c is not None and (key := (round(c.x), round(c.y))) not in reported:
            reported.add(key)
            report.add(
                "warning",
                "overlap",
                f"{report.strokes[i].entity}: накладається на іншу лінію на {overlap_len:.1f} мм",
                at=(c.x, c.y),
            )


def _check_intersections(report: DxfReport) -> None:
    """Замкнені контури не мають перетинатися: коло, що налазить на край, дає брак."""
    from shapely import LinearRing, Polygon, STRtree

    closed = [(i, c) for i, c in enumerate(report.contours) if c.closed and len(c.polygon) >= 3]
    rings = [LinearRing(c.polygon) for _, c in closed]
    for k, (_, c) in enumerate(closed):
        if not Polygon(c.polygon).is_valid:
            pt = rings[k].representative_point()
            report.add("error", "self_intersection", "Контур перетинає сам себе", at=(pt.x, pt.y))
    tree = STRtree(rings)
    for a in range(len(rings)):
        for b in tree.query(rings[a]):
            if b <= a or not rings[a].intersects(rings[b]):
                continue
            ca, cb = closed[a][1], closed[b][1]
            small = ca if ca.area <= cb.area else cb
            p = rings[a].intersection(rings[b]).representative_point()
            strokes = [report.strokes[i] for i in small.strokes]
            handle = strokes[0].handle if len(strokes) == 1 else None
            report.add(
                "error",
                "intersection",
                f"Контури перетинаються біля {_fmt((p.x, p.y))} — напр. отвір налазить на край "
                "деталі. Видаліть або пересуньте менший контур",
                at=(p.x, p.y),
                fix={"action": "delete", "handle": handle} if handle else None,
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
                at=((h.bbox[0] + h.bbox[2]) / 2, (h.bbox[1] + h.bbox[3]) / 2),
            )


def analyze_dxf(
    source: str | Path | bytes,
    thickness_mm: float | None = None,
    max_autofix_gap_mm: float = MAX_AUTOFIX_GAP_MM,
) -> DxfReport:
    doc = load_doc(source)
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
    _check_intersections(report)

    outers = report.outers
    if len(outers) > 1:
        report.add(
            "warning",
            "multiple_parts",
            f"У файлі {len(outers)} окремих зовнішніх контурів — вони будуть вирізані "
            "як один комплект. Якщо це різні деталі, завантажте їх окремими файлами",
        )
    if thickness_mm is not None:
        check_small_features(report, thickness_mm)
    return report


# ---------------------------------------------------------------- виправлення


def apply_fixes(source: str | Path | bytes, fixes: list[dict[str, Any]], unit_scale: float) -> bytes:
    """Застосовує дії `fix` з проблем (з'єднати розрив, видалити дублікат) і повертає новий DXF.

    З'єднання додаються лініями на шар AUTOFIX, щоб їх було видно в CAD."""
    doc = load_doc(source)
    if "AUTOFIX" not in doc.layers:
        doc.layers.add("AUTOFIX", color=1)
    msp = doc.modelspace()
    k = unit_scale
    deleted: set[str] = set()
    for fix in fixes:
        if fix["action"] == "join":
            a, b = fix["a"], fix["b"]
            msp.add_line((a[0] / k, a[1] / k), (b[0] / k, b[1] / k), dxfattribs={"layer": "AUTOFIX"})
        elif fix["action"] == "delete":
            h = fix["handle"]
            e = doc.entitydb.get(h)
            if e is not None and h not in deleted:
                msp.delete_entity(e)
                deleted.add(h)
        else:
            raise ValueError(f"Невідома дія виправлення: {fix['action']}")
    stream = io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode(doc.output_encoding)


def apply_gap_fixes(src: str | Path, dst: str | Path, report: DxfReport) -> int:
    """Додає перемички на місці розривів і зберігає новий файл (для CLI)."""
    fixes = [_join_fix(f.a, f.b) for f in report.gap_fixes]
    Path(dst).write_bytes(apply_fixes(src, fixes, report.unit_scale))
    return len(fixes)
