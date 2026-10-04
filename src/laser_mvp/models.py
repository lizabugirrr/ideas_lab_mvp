"""Доменні моделі заявки, деталей і каталогу матеріалів."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Issue:
    level: str  # "error" | "warning"
    code: str
    message: str
    part_id: str | None = None
    id: str | None = None
    at: tuple[float, float] | None = None  # де на кресленні, мм
    fix: dict[str, Any] | None = None  # дія для dxf_check.apply_fixes


@dataclass
class Hole:
    diameter_mm: float
    count: int = 1


@dataclass
class Part:
    id: str
    width_mm: float
    height_mm: float
    quantity: int
    shape: str = "rect"  # "rect" | "circle" | "dxf"
    holes: list[Hole] = field(default_factory=list)
    # Заповнюється з DXF, якщо деталь задана кресленням
    cut_length_mm: float | None = None
    area_mm2: float | None = None
    open_contours: int = 0
    dxf_path: str | None = None
    # Зауваження, знайдені під час аналізу креслення (див. dxf_check.py)
    dxf_issues: list[Issue] = field(default_factory=list)

    @property
    def net_area_mm2(self) -> float:
        if self.area_mm2 is not None:
            return self.area_mm2
        if self.shape == "circle":
            outer = math.pi * (self.width_mm / 2) ** 2
        else:
            outer = self.width_mm * self.height_mm
        holes = sum(math.pi * (h.diameter_mm / 2) ** 2 * h.count for h in self.holes)
        return max(outer - holes, 0.0)

    @property
    def perimeter_mm(self) -> float:
        if self.cut_length_mm is not None:
            return self.cut_length_mm
        if self.shape == "circle":
            outer = math.pi * self.width_mm
        else:
            outer = 2 * (self.width_mm + self.height_mm)
        return outer + sum(math.pi * h.diameter_mm * h.count for h in self.holes)

    @property
    def pierces(self) -> int:
        return 1 + sum(h.count for h in self.holes)

    @classmethod
    def from_dict(cls, d: dict[str, Any], base_dir: Path | None = None) -> Part:
        if "dxf" in d:
            from .dxf_import import part_from_dxf

            dxf = Path(d["dxf"])
            if base_dir is not None and not dxf.is_absolute():
                dxf = base_dir / dxf
            return part_from_dxf(dxf, int(d.get("quantity", 0)), d.get("id"))
        holes = [Hole(**h) for h in d.get("holes", [])]
        return cls(
            id=str(d["id"]),
            width_mm=float(d.get("width_mm", 0)),
            height_mm=float(d.get("height_mm", 0)),
            quantity=int(d.get("quantity", 0)),
            shape=d.get("shape", "rect"),
            holes=holes,
        )


@dataclass
class Order:
    order_id: str
    customer: str
    material: str
    thickness_mm: float
    parts: list[Part]

    @classmethod
    def from_dict(cls, d: dict[str, Any], base_dir: Path | None = None) -> Order:
        return cls(
            order_id=str(d["order_id"]),
            customer=str(d.get("customer", "")),
            material=str(d["material"]),
            thickness_mm=float(d["thickness_mm"]),
            parts=[Part.from_dict(p, base_dir) for p in d.get("parts", [])],
        )

    @classmethod
    def load(cls, path: str | Path) -> Order:
        path = Path(path)
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")), path.parent)


@dataclass
class Catalog:
    machine: dict[str, Any]
    materials: dict[str, Any]
    pricing: dict[str, Any]

    @classmethod
    def load(cls, path: str | Path) -> Catalog:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data["machine"], data["materials"], data["pricing"])

    def thickness_spec(self, material: str, thickness_mm: float) -> dict[str, Any] | None:
        mat = self.materials.get(material)
        if not mat:
            return None
        for t, spec in mat["thicknesses_mm"].items():
            if math.isclose(float(t), thickness_mm):
                return spec
        return None
