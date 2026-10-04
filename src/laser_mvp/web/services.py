"""Бізнес-логіка вебсервісу: креслення, кошторис кошика, склад листів, план порізки."""

from __future__ import annotations

import json
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import shapely
from shapely.geometry import box
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..dxf_check import analyze_dxf, apply_fixes
from ..smart_nest import NestItem, NestResult, SheetUsage, StockSheet, cut_parts, nest
from .db import Drawing, Material, Order, Sheet

MAX_QUANTITY = 10_000
MAX_UPLOAD_BYTES = 20 * 1024 * 1024

ORDER_STATUSES = {
    "new": "Нове",
    "needs_changes": "Потрібні правки",
    "awaiting_material": "Очікує закупівлі металу",
    "in_progress": "В роботі",
    "done": "Готово",
    "cancelled": "Скасовано",
}


class ServiceError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message, self.status = message, status


@dataclass
class Settings:
    machine: dict[str, Any]
    pricing: dict[str, Any]
    quote_budget_s: float = 1.0
    plan_budget_s: float = 4.0
    material_order: tuple[str, ...] = ()  # порядок марок і категорій, як у файлі каталогу

    @property
    def nest_kwargs(self) -> dict[str, float]:
        return {
            "gap": self.machine["part_gap_mm"],
            "margin": self.machine["sheet_margin_mm"],
            "kerf": self.machine["kerf_mm"],
        }


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# ------------------------------------------------------------------ геометрія


def to_path(g, nd: int = 1) -> str:
    """shapely-геометрія → SVG path (y догори; перевертає фронтенд)."""
    if g is None or g.is_empty:
        return ""
    out = []
    for poly in getattr(g, "geoms", [g]):
        if poly.geom_type != "Polygon":
            continue
        for ring in (poly.exterior, *poly.interiors):
            pts = list(ring.coords)[:-1]
            out.append("M" + "L".join(f"{x:.{nd}f} {y:.{nd}f}" for x, y in pts) + "Z")
    return "".join(out)


def _load_wkt(s: str | None):
    return shapely.from_wkt(s) if s else None


# ------------------------------------------------------------------ каталог і склад


def load_catalog(session: Session, path: str | Path) -> Settings:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for mid, m in data["materials"].items():
        row = session.get(Material, mid) or Material(id=mid)
        row.category = m.get("category", "Інше")
        row.grade = m.get("grade", m["name"])
        row.name = m["name"]
        row.density_kg_m3 = m["density_kg_m3"]
        row.price_per_kg = m["price_per_kg"]
        row.sheet_sizes = m["sheets_mm"]
        row.thicknesses = m["thicknesses_mm"]
        session.add(row)
    return Settings(data["machine"], data["pricing"], material_order=tuple(data["materials"]))


def seed_demo_stock(session: Session) -> None:
    """Демо-склад, щоб сервісом можна було користуватися одразу."""
    if session.scalar(select(Sheet.id).limit(1)) is not None:
        return
    # Лист, з якого вже вирізали 12 деталей: видно реальну форму залишку
    used = cut_parts(
        box(0, 0, 3000, 1500),
        [box(10 + i * 410, 10 + j * 310, 410 + i * 410, 310 + j * 310)
         for i in range(3) for j in range(4)],
    )
    l_remnant = box(0, 0, 2000, 1000).difference(box(0, 0, 1200, 600))
    demo = [
        ("steel_s235", 3, 3000, 1500, None, 2),
        ("steel_s235", 3, 3000, 1500, used, 1),
        ("steel_s235", 2, 2500, 1250, None, 1),
        ("steel_s235", 5, 2000, 1000, None, 1),
        ("steel_dx51d", 1, 2500, 1250, None, 2),
        ("stainless_aisi304", 1, 2000, 1000, None, 1),
        ("stainless_aisi304", 2, 2000, 1000, l_remnant, 1),
        ("aluminum_5754", 2, 2000, 1000, None, 1),
    ]
    for mid, t, w, h, geom, count in demo:
        for _ in range(count):
            g = geom if geom is not None else box(0, 0, w, h)
            session.add(Sheet(material_id=mid, thickness=t, width=w, height=h,
                              geometry_wkt=g.wkt, note="демо"))


def _available_sheets(session: Session, material_id: str, thickness: float) -> list[Sheet]:
    rows = session.scalars(
        select(Sheet).where(Sheet.material_id == material_id, Sheet.status == "available")
    ).all()
    return [r for r in rows if abs(r.thickness - thickness) < 1e-9]


def stock_for_nesting(sheets: list[Sheet]) -> list[StockSheet]:
    """Спершу залишки (від найменшого), потім цілі листи — щоб доїдати обрізки."""
    stock = [StockSheet(s.id, shapely.from_wkt(s.geometry_wkt)) for s in sheets]
    stock = [s for s in stock if not s.geometry.is_empty]

    def key(s: StockSheet):
        x0, y0, x1, y1 = s.geometry.bounds
        is_full = abs(s.geometry.area - (x1 - x0) * (y1 - y0)) < 1.0
        return (is_full, s.geometry.area)

    return sorted(stock, key=key)


def material_label(m: Material, thickness: float) -> str:
    return f"{m.name}, {thickness:g} мм"


def catalog_json(session: Session, order: tuple[str, ...] = ()) -> dict[str, Any]:
    stock: dict[tuple[str, float], list[Sheet]] = defaultdict(list)
    for s in session.scalars(select(Sheet).where(Sheet.status == "available")):
        stock[(s.material_id, s.thickness)].append(s)
    categories: dict[str, list] = defaultdict(list)
    rank = {mid: i for i, mid in enumerate(order)}
    rows = sorted(session.scalars(select(Material)), key=lambda m: (rank.get(m.id, len(rank)), m.id))
    for m in rows:
        ths = []
        for t in sorted(m.thicknesses, key=float):
            sheets = stock.get((m.id, float(t)), [])
            area = sum(shapely.from_wkt(s.geometry_wkt).area for s in sheets) / 1e6
            ths.append({"thickness": float(t), "sheets": len(sheets), "stock_m2": round(area, 2)})
        categories[m.category].append({
            "id": m.id, "grade": m.grade, "name": m.name, "price_per_kg": m.price_per_kg,
            "sheet_sizes": m.sheet_sizes, "thicknesses": ths,
        })
    return {"categories": [{"name": k, "materials": v} for k, v in categories.items()]}


def sheet_json(s: Sheet, m: Material | None = None) -> dict[str, Any]:
    g = shapely.from_wkt(s.geometry_wkt)
    full = s.width * s.height
    return {
        "id": s.id,
        "material_id": s.material_id,
        "material": m.name if m else s.material_id,
        "thickness": s.thickness,
        "width": s.width,
        "height": s.height,
        "status": s.status,
        "note": s.note,
        "version": s.version,
        "area_m2": round(g.area / 1e6, 3),
        "used_pct": round(100 * (1 - g.area / full), 1) if full else 0,
        "outline": to_path(g),
        "updated_at": s.updated_at.isoformat(timespec="seconds"),
    }


def list_sheets(session: Session, include_inactive: bool = False) -> list[dict[str, Any]]:
    q = select(Sheet).order_by(Sheet.material_id, Sheet.thickness, Sheet.id)
    if not include_inactive:
        q = q.where(Sheet.status == "available")
    mats = {m.id: m for m in session.scalars(select(Material))}
    return [sheet_json(s, mats.get(s.material_id)) for s in session.scalars(q)]


def add_sheets(session: Session, material_id: str, thickness: float, width: float,
               height: float, count: int = 1, note: str = "") -> list[Sheet]:
    m = session.get(Material, material_id)
    if m is None or m.spec(thickness) is None:
        raise ServiceError("Немає такого металу або товщини в каталозі")
    if not (0 < width <= 12000 and 0 < height <= 3000) or not 1 <= count <= 100:
        raise ServiceError("Некоректні розміри або кількість листів")
    rows = [Sheet(material_id=material_id, thickness=thickness, width=width, height=height,
                  geometry_wkt=box(0, 0, width, height).wkt, note=note) for _ in range(count)]
    session.add_all(rows)
    return rows


def remove_sheet(session: Session, sheet_id: int) -> None:
    s = session.get(Sheet, sheet_id)
    if s is None:
        raise ServiceError("Лист не знайдено", 404)
    s.status = "removed"
    s.version += 1


# ------------------------------------------------------------------ креслення


def _issue_key(issue: dict[str, Any]) -> str:
    """Стабільний ключ проблеми: id перенумеровуються після кожного виправлення."""
    return f"{issue['code']}@{issue['at']}"


def _store_analysis(d: Drawing, data: bytes) -> None:
    report = analyze_dxf(data)
    d.analysis = report.to_json()
    outline = report.outline()
    d.outline_wkt = outline.wkt if outline is not None and not outline.is_empty else None
    keys = {_issue_key(i) for i in d.analysis["issues"]}
    d.ignored = [k for k in (d.ignored or []) if k in keys]


def create_drawing(session: Session, filename: str, data: bytes) -> Drawing:
    ext = Path(filename).suffix.lower()
    if ext == ".dwg":
        raise ServiceError("Формат DWG поки не підтримується — збережіть креслення як DXF "
                           "(у будь-якому CAD: «Зберегти як» → DXF)")
    if ext != ".dxf":
        raise ServiceError("Підтримується формат .dxf")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ServiceError("Файл завеликий (макс. 20 МБ)")
    d = Drawing(id=uuid.uuid4().hex, filename=Path(filename).name, original=data, current=data,
                ignored=[])
    try:
        _store_analysis(d, data)
    except Exception as e:  # пошкоджений або не-DXF файл
        raise ServiceError(f"Не вдалося прочитати DXF: {e}") from e
    session.add(d)
    return d


def get_drawing(session: Session, drawing_id: str) -> Drawing:
    d = session.get(Drawing, drawing_id)
    if d is None:
        raise ServiceError("Креслення не знайдено", 404)
    return d


def drawing_json(d: Drawing) -> dict[str, Any]:
    a = dict(d.analysis)
    ignored = set(d.ignored or [])
    a["issues"] = [{**i, "ignored": _issue_key(i) in ignored} for i in a["issues"]]
    open_errors = [i for i in a["issues"] if i["level"] == "error" and not i["ignored"]]
    return {
        "id": d.id,
        "filename": d.filename,
        "analysis": a,
        "outline": to_path(_load_wkt(d.outline_wkt)),
        "open_errors": len(open_errors),
        "fixes_applied": d.fixes_applied,
    }


def fix_issues(d: Drawing, issue_ids: list[str]) -> int:
    fixes = [i["fix"] for i in d.analysis["issues"] if i["id"] in issue_ids and i.get("fix")]
    if not fixes:
        raise ServiceError("Для вибраних проблем немає автоматичного виправлення")
    d.current = apply_fixes(d.current, fixes, d.analysis["unit_scale"])
    _store_analysis(d, d.current)
    d.fixes_applied += len(fixes)
    return len(fixes)


def ignore_issues(d: Drawing, issue_ids: list[str], ignored: bool) -> None:
    keys = {_issue_key(i) for i in d.analysis["issues"] if i["id"] in issue_ids}
    current = set(d.ignored or [])
    d.ignored = sorted(current | keys if ignored else current - keys)


# ------------------------------------------------------------------ кошторис


def _usage_json(u: SheetUsage, sheets: dict[Any, Sheet]) -> dict[str, Any]:
    x0, y0, x1, y1 = u.geometry.bounds
    row = sheets.get(u.sheet_id)
    if u.is_new:
        label = f"Новий лист {x1 - x0:g}×{y1 - y0:g} (закупівля)"
    elif row is not None and abs(u.geometry.area - row.width * row.height) > 1:
        label = f"Залишок #{u.sheet_id} ({row.width:g}×{row.height:g})"
    else:
        label = f"Лист #{u.sheet_id} {x1 - x0:g}×{y1 - y0:g}"
    return {
        "sheet_id": u.sheet_id,
        "is_new": u.is_new,
        "label": label,
        "bbox": [x0, y0, x1, y1],
        "outline": to_path(u.geometry),
        "remnant": to_path(u.remnant),
        "placements": [
            {"key": p.key, "rotation": p.rotation, "dx": round(p.dx, 3), "dy": round(p.dy, 3)}
            for p in u.placements
        ],
        "consumed_m2": round(u.consumed_area / 1e6, 3),
        "utilization": round(u.part_area / u.consumed_area, 3) if u.consumed_area else 0,
    }


def _alternatives(session: Session, materials: dict[str, Material], m: Material, t: float,
                  part_area: float, part_dims: tuple[float, float]) -> list[dict[str, Any]]:
    stock: dict[tuple[str, float], list] = defaultdict(list)
    for s in session.scalars(select(Sheet).where(Sheet.status == "available")):
        stock[(s.material_id, s.thickness)].append(shapely.from_wkt(s.geometry_wkt))
    need_long, need_short = max(part_dims), min(part_dims)
    out = []
    for (mid, tt), geoms in stock.items():
        alt = materials.get(mid)
        if alt is None or (mid == m.id and abs(tt - t) < 1e-9) or alt.spec(tt) is None:
            continue
        area = sum(g.area for g in geoms)
        fits = any(
            max(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1]) >= need_long
            and min(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1]) >= need_short
            for g in geoms
        )
        if area < part_area * 1.25 or not fits:
            continue
        same_t = abs(tt - t) < 1e-9
        if alt.category == m.category and same_t:
            rank, reason = 0, "Схожий метал тієї ж товщини"
        elif mid == m.id:
            rank, reason = 1, "Та сама марка, інша товщина"
        elif same_t:
            rank, reason = 2, "Інший метал тієї ж товщини"
        else:
            rank, reason = 3, "Інший метал"
        out.append(((rank, abs(tt - t), alt.price_per_kg), {
            "material_id": mid, "thickness": tt, "label": material_label(alt, tt),
            "reason": reason, "stock_m2": round(area / 1e6, 2),
        }))
    return [x for _, x in sorted(out, key=lambda x: x[0])[:4]]


def quote(session: Session, settings: Settings, items: list[dict[str, Any]],
          preorder: bool = False, budget_s: float | None = None) -> dict[str, Any]:
    """Ціна кожної позиції, партії (метал + товщина) і всього кошика + розкрій на складі."""
    materials = {m.id: m for m in session.scalars(select(Material))}
    ids = {str(i.get("drawing_id")) for i in items}
    drawings = {d.id: d for d in session.scalars(select(Drawing).where(Drawing.id.in_(ids)))}

    out_items: dict[str, dict[str, Any]] = {}
    groups: dict[tuple[str, float], list] = defaultdict(list)
    for it in items:
        iid = str(it["id"])
        d = drawings.get(str(it.get("drawing_id")))
        m = materials.get(str(it.get("material_id")))
        try:
            t, q = float(it.get("thickness")), int(it.get("quantity"))
        except (TypeError, ValueError):
            t, q = 0.0, 0
        errors, warnings = [], []
        if d is None:
            errors.append("Креслення не знайдено — завантажте його ще раз")
        elif not d.outline_wkt:
            errors.append("У кресленні немає контуру деталі")
        else:
            dj = drawing_json(d)
            if dj["open_errors"]:
                errors.append(f"У кресленні є невиправлені помилки ({dj['open_errors']})")
            if any(i["ignored"] and i["level"] == "error" for i in dj["analysis"]["issues"]):
                warnings.append("Є проігноровані помилки — оператор перевірить креслення вручну")
            small = [h for h in d.analysis.get("hole_sizes_mm", []) if h < t]
            if small:
                warnings.append(f"{len(small)} отв. менші за товщину {t:g} мм — можливий брак")
        if m is None or m.spec(t) is None:
            errors.append("Такого металу або товщини немає в каталозі")
        if not 1 <= q <= MAX_QUANTITY:
            errors.append(f"Кількість має бути від 1 до {MAX_QUANTITY}")
        out_items[iid] = {
            "id": iid, "drawing_id": d.id if d else None, "filename": d.filename if d else None,
            "material_id": m.id if m else None, "thickness": t, "quantity": q,
            "material_label": material_label(m, t) if m else None,
            "outline": to_path(_load_wkt(d.outline_wkt)) if d else "",
            "errors": errors, "warnings": warnings, "price": None,
        }
        if not errors:
            groups[(m.id, t)].append((iid, d, q))

    batches = [
        _quote_batch(session, settings, materials, materials[mid], t, group, preorder,
                     budget_s or settings.quote_budget_s, out_items)
        for (mid, t), group in groups.items()
    ]

    subtotal = round(sum(b["price"] for b in batches), 2)
    setup = settings.pricing.get("setup_fee", 0.0) if batches else 0.0
    min_order = settings.pricing.get("min_order", 0.0) if batches else 0.0
    total = round(max(subtotal + setup, min_order), 2)

    blocking = []
    for i in out_items.values():
        blocking += [f"{i['filename'] or 'Позиція'}: {e}" for e in i["errors"]]
    for b in batches:
        if b["status"] == "insufficient":
            blocking.append(f"{b['label']}: не вистачає металу на складі — оберіть інший "
                            "або оформіть передзамовлення")
        elif b["status"] == "too_large":
            blocking.append(f"{b['label']}: деталь не вміщується навіть на новий лист")
    if not items:
        blocking.append("Кошик порожній")
    return {
        "currency": settings.pricing.get("currency", "грн"),
        "items": list(out_items.values()),
        "batches": batches,
        "subtotal": subtotal,
        "setup_fee": setup,
        "min_order": min_order,
        "min_order_applied": total > subtotal + setup,
        "total": total,
        "preorder": preorder,
        "can_order": not blocking,
        "blocking": blocking,
    }


def _quote_batch(session, settings, materials, m: Material, t: float, group, preorder: bool,
                 budget_s: float, out_items: dict) -> dict[str, Any]:
    spec = m.spec(t)
    geoms = {iid: shapely.from_wkt(d.outline_wkt) for iid, d, _ in group}
    nest_items = [NestItem(iid, geoms[iid], q) for iid, _, q in group]
    rows = _available_sheets(session, m.id, t)
    stock = stock_for_nesting(rows)
    kw = settings.nest_kwargs

    result: NestResult = nest(nest_items, stock, None, time_budget_s=budget_s, **kw)
    status, suggestions = "ok", []
    priced = result
    if not result.complete:
        largest = max(m.sheet_sizes, key=lambda s: s[0] * s[1])
        with_new = nest(nest_items, stock, tuple(largest), time_budget_s=budget_s, **kw)
        if with_new.complete:
            status, priced = ("preorder" if preorder else "insufficient"), with_new
        else:
            status = "too_large"
        part_area = sum(geoms[iid].area * q for iid, _, q in group)
        dims = [(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1]) for g in geoms.values()]
        biggest = max(dims, key=lambda d: max(d))
        suggestions = _alternatives(session, materials, m, t, part_area, biggest)

    rate = settings.pricing["machine_rate_per_hour"]
    batch_part_area = priced.part_area or 1.0
    consumed = priced.consumed_area if priced.sheets else 0.0
    price = 0.0
    for iid, d, q in group:
        placed = sum(1 for p in priced.placements if p.key == iid)
        share = consumed * geoms[iid].area * placed / batch_part_area
        kg = share / 1e6 * t / 1000 * m.density_kg_m3
        cut_m = d.analysis["cut_length_mm"] / 1000 * q
        pierces = d.analysis["pierces"] * q
        cut_min = cut_m * 1000 / spec["cut_speed_mm_min"]
        pierce_min = pierces * spec.get("pierce_s", settings.pricing.get("pierce_time_s", 1.0)) / 60
        metal = kg * m.price_per_kg
        cutting = cut_min / 60 * rate
        piercing = pierce_min / 60 * rate
        total = metal + cutting + piercing
        price += total
        out_items[iid]["price"] = {
            "metal": round(metal, 2), "cutting": round(cutting, 2), "piercing": round(piercing, 2),
            "total": round(total, 2), "unit": round(total / q, 2), "metal_kg": round(kg, 2),
            "cut_length_m": round(cut_m, 2), "pierces": pierces,
            "time_min": round(cut_min + pierce_min, 1),
        }

    messages = {
        "ok": "Метал є на складі",
        "insufficient": "Не вистачає металу на складі",
        "preorder": "Передзамовлення: майстерня закупить листи, ціну пораховано на нових листах",
        "too_large": "Деталь більша за найбільший лист",
    }
    sheets_by_id = {r.id: r for r in rows}
    return {
        "material_id": m.id,
        "thickness": t,
        "label": material_label(m, t),
        "status": status,
        "message": messages[status],
        "items": [iid for iid, _, _ in group],
        "missing": result.unplaced,
        "suggestions": suggestions,
        "sheets": [_usage_json(u, sheets_by_id) for u in priced.sheets],
        "utilization": round(priced.utilization, 3),
        "consumed_m2": round(consumed / 1e6, 3),
        "price": round(price, 2),
        "search": {"evaluations": priced.evaluations, "generations": priced.generations,
                   "elapsed_s": round(priced.elapsed_s, 2)},
    }


# ------------------------------------------------------------------ замовлення


def create_order(session: Session, settings: Settings, payload: dict[str, Any]) -> Order:
    customer = payload.get("customer") or {}
    name, contact = str(customer.get("name", "")).strip(), str(customer.get("contact", "")).strip()
    if not name or not contact:
        raise ServiceError("Вкажіть ім'я та телефон або email")
    preorder = bool(payload.get("preorder"))
    q = quote(session, settings, payload.get("items") or [], preorder)
    if not q["can_order"]:
        raise ServiceError("; ".join(q["blocking"]), 409)
    snapshot = [{k: v for k, v in i.items() if k != "outline"} for i in q["items"]]
    needs_material = any(b["status"] == "preorder" for b in q["batches"])
    order = Order(
        token=uuid.uuid4().hex,
        customer_name=name,
        contact=contact,
        comment=str(customer.get("comment", "")).strip(),
        status="awaiting_material" if needs_material else "new",
        preorder=needs_material,
        items=snapshot,
        quote={k: q[k] for k in ("currency", "subtotal", "setup_fee", "min_order",
                                 "min_order_applied", "total")}
        | {"batches": [{k: b[k] for k in ("label", "status", "price", "utilization")}
                       for b in q["batches"]]},
        feedback=[],
    )
    session.add(order)
    return order


def get_order(session: Session, order_id: int) -> Order:
    o = session.get(Order, order_id)
    if o is None:
        raise ServiceError("Замовлення не знайдено", 404)
    return o


def order_json(o: Order, session: Session | None = None, full: bool = False) -> dict[str, Any]:
    out = {
        "id": o.id,
        "token": o.token,
        "status": o.status,
        "status_label": ORDER_STATUSES.get(o.status, o.status),
        "customer_name": o.customer_name,
        "contact": o.contact if full else None,
        "comment": o.comment,
        "preorder": o.preorder,
        "items": o.items,
        "quote": o.quote,
        "feedback": o.feedback,
        "created_at": o.created_at.isoformat(timespec="seconds"),
    }
    if full and session is not None:
        ids = {i["drawing_id"] for i in o.items}
        drawings = session.scalars(select(Drawing).where(Drawing.id.in_(ids)))
        out["drawings"] = {d.id: drawing_json(d) for d in drawings}
        out["plan_preview"] = _public_plan(o.plan_preview)
        out["plan"] = _public_plan(o.plan)
    return out


def _public_plan(plan: dict | None) -> dict | None:
    if plan is None:
        return None
    return {k: v for k, v in plan.items() if k != "commit"}


def list_orders(session: Session) -> list[dict[str, Any]]:
    rows = session.scalars(select(Order).order_by(Order.id.desc()))
    return [order_json(o, full=False) | {"contact": o.contact} for o in rows]


def add_feedback(o: Order, text: str, status: str | None) -> None:
    text = text.strip()
    if not text:
        raise ServiceError("Порожній відгук")
    if status is not None and status not in ORDER_STATUSES:
        raise ServiceError("Невідомий статус")
    o.feedback = [*o.feedback, {"at": _now(), "text": text, "status": status}]
    if status:
        o.status = status


def set_status(o: Order, status: str) -> None:
    if status not in ("new", "done", "cancelled", "needs_changes"):
        raise ServiceError("Цей статус встановлюється інакше")
    o.status = status


def plan_order(session: Session, settings: Settings, o: Order,
               budget_s: float | None = None) -> dict[str, Any]:
    """Розкрій замовлення на поточних листах складу (без збереження)."""
    if o.status not in ("new", "needs_changes", "awaiting_material"):
        raise ServiceError(f"Замовлення має статус «{ORDER_STATUSES[o.status]}»", 409)
    materials = {m.id: m for m in session.scalars(select(Material))}
    drawings = {d.id: d for d in session.scalars(
        select(Drawing).where(Drawing.id.in_({i["drawing_id"] for i in o.items})))}
    groups: dict[tuple[str, float], list] = defaultdict(list)
    for it in o.items:
        groups[(it["material_id"], it["thickness"])].append(it)

    batches, commit, complete = [], [], True
    for (mid, t), its in groups.items():
        rows = _available_sheets(session, mid, t)
        stock = stock_for_nesting(rows)
        nest_items = [NestItem(it["id"], shapely.from_wkt(drawings[it["drawing_id"]].outline_wkt),
                               it["quantity"]) for it in its]
        r = nest(nest_items, stock, None, time_budget_s=budget_s or settings.plan_budget_s,
                 **settings.nest_kwargs)
        complete &= r.complete
        by_id = {s.id: s for s in rows}
        batches.append({
            "label": material_label(materials[mid], t),
            "items": [it["id"] for it in its],
            "outlines": {it["id"]: to_path(shapely.from_wkt(drawings[it["drawing_id"]].outline_wkt))
                         for it in its},
            "sheets": [_usage_json(u, by_id) for u in r.sheets],
            "missing": r.unplaced,
            "utilization": round(r.utilization, 3),
        })
        commit += [{"sheet_id": u.sheet_id, "version": by_id[u.sheet_id].version,
                    "remnant_wkt": u.remnant.wkt if not u.remnant.is_empty else ""}
                   for u in r.sheets]
    o.plan_preview = {"created_at": _now(), "complete": complete, "batches": batches,
                      "commit": commit}
    return _public_plan(o.plan_preview)


def start_order(session: Session, o: Order) -> None:
    """«В роботу»: зберігає залишки листів після порізки за підготовленим планом."""
    plan = o.plan_preview
    if not plan:
        raise ServiceError("Спершу побудуйте план порізки", 409)
    if not plan["complete"]:
        raise ServiceError("Металу на складі не вистачає — додайте листи й перебудуйте план", 409)
    sheets = []
    for c in plan["commit"]:
        s = session.get(Sheet, c["sheet_id"])
        if s is None or s.status != "available" or s.version != c["version"]:
            raise ServiceError("Склад змінився після побудови плану — перебудуйте план", 409)
        sheets.append((s, c))
    for s, c in sheets:
        s.geometry_wkt = c["remnant_wkt"] or box(0, 0, 0, 0).wkt
        if not c["remnant_wkt"]:
            s.status = "used"
        s.version += 1
        s.note = (s.note + "; " if s.note else "") + f"порізка замовлення #{o.id}"
    o.plan = plan
    o.plan_preview = None
    o.status = "in_progress"
