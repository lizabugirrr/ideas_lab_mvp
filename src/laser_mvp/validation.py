"""Валідація заявки: технологічні обмеження верстата, матеріалу та геометрії."""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Catalog, Issue, Order

MAX_QUANTITY = 10_000

__all__ = ["Issue", "ValidationResult", "validate_order"]

@dataclass
class ValidationResult:
    issues: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(i.level == "error" for i in self.issues)

    def add(self, level: str, code: str, message: str, part_id: str | None = None) -> None:
        self.issues.append(Issue(level, code, message, part_id))


def validate_order(order: Order, catalog: Catalog) -> ValidationResult:
    res = ValidationResult()

    mat = catalog.materials.get(order.material)
    if mat is None:
        res.add("error", "unknown_material", f"Невідомий матеріал '{order.material}'")
    elif catalog.thickness_spec(order.material, order.thickness_mm) is None:
        available = ", ".join(mat["thicknesses_mm"].keys())
        res.add(
            "error",
            "unsupported_thickness",
            f"Товщина {order.thickness_mm} мм недоступна для {mat['name']} (є: {available})",
        )

    if not order.parts:
        res.add("error", "no_parts", "Заявка не містить жодної деталі")

    sheets = mat["sheets_mm"] if mat else [catalog.machine["max_sheet_mm"]]
    margin = catalog.machine["sheet_margin_mm"]
    max_w = max(max(s) for s in sheets) - 2 * margin
    max_h = max(min(s) for s in sheets) - 2 * margin

    seen: set[str] = set()
    for p in order.parts:
        if p.id in seen:
            res.add("error", "duplicate_id", f"Дубльований ідентифікатор деталі '{p.id}'", p.id)
        seen.add(p.id)

        if p.width_mm <= 0 or p.height_mm <= 0:
            res.add("error", "bad_dimensions", "Розміри деталі мають бути > 0", p.id)
            continue
        if not 1 <= p.quantity <= MAX_QUANTITY:
            res.add("error", "bad_quantity", f"Кількість має бути в межах 1..{MAX_QUANTITY}", p.id)

        long_side, short_side = max(p.width_mm, p.height_mm), min(p.width_mm, p.height_mm)
        if long_side > max_w or short_side > max_h:
            res.add(
                "error",
                "too_large",
                f"Деталь {p.width_mm}x{p.height_mm} мм не вміщується на лист "
                f"(макс. робоча зона {max_w:.0f}x{max_h:.0f} мм)",
                p.id,
            )

        # Емпіричне правило: діаметр отвору не менше товщини матеріалу
        for h in p.holes:
            if h.diameter_mm < order.thickness_mm:
                res.add(
                    "warning",
                    "small_hole",
                    f"Отвір Ø{h.diameter_mm} мм менший за товщину {order.thickness_mm} мм — "
                    "можливий брак, рекомендується свердління",
                    p.id,
                )
            if h.diameter_mm >= short_side:
                res.add("error", "hole_too_big", f"Отвір Ø{h.diameter_mm} мм більший за деталь", p.id)

        # Аналіз DXF уже повідомив про розімкнені контури детальніше
        if p.open_contours and not p.dxf_issues:
            res.add(
                "error",
                "open_contour",
                f"У кресленні {p.open_contours} незамкнених контурів",
                p.id,
            )
        for issue in p.dxf_issues:
            res.add(issue.level, issue.code, issue.message, p.id)

        if short_side < 2 * order.thickness_mm:
            res.add(
                "warning",
                "thin_part",
                "Деталь вужча за 2× товщину — ризик термодеформації",
                p.id,
            )

    return res
