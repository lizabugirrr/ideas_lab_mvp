"""Модель даних (SQLite через SQLAlchemy)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, LargeBinary, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Material(Base):
    """Марка металу. Товщини та їхні параметри — у JSON `thicknesses`."""

    __tablename__ = "materials"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    category: Mapped[str]
    grade: Mapped[str]
    name: Mapped[str]
    density_kg_m3: Mapped[float]
    price_per_kg: Mapped[float]
    sheet_sizes: Mapped[list] = mapped_column(JSON)  # стандартні розміри для закупівлі
    thicknesses: Mapped[dict] = mapped_column(JSON)  # {"3": {"cut_speed_mm_min":..., "pierce_s":...}}

    def spec(self, thickness: float) -> dict[str, Any] | None:
        for t, s in self.thicknesses.items():
            if abs(float(t) - thickness) < 1e-9:
                return s
        return None


class Sheet(Base):
    """Лист на складі. `geometry_wkt` — що від нього реально лишилось після порізок."""

    __tablename__ = "sheets"
    id: Mapped[int] = mapped_column(primary_key=True)
    material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"))
    thickness: Mapped[float]
    width: Mapped[float]
    height: Mapped[float]
    geometry_wkt: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="available")  # available|used|removed
    note: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)


class Drawing(Base):
    __tablename__ = "drawings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    filename: Mapped[str]
    original: Mapped[bytes] = mapped_column(LargeBinary)
    current: Mapped[bytes] = mapped_column(LargeBinary)  # після застосованих виправлень
    analysis: Mapped[dict] = mapped_column(JSON)
    outline_wkt: Mapped[str | None] = mapped_column(Text, nullable=True)
    ignored: Mapped[list] = mapped_column(JSON, default=list)  # id проблем, які замовник ігнорує
    fixes_applied: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=_now)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(32), unique=True)  # посилання для замовника
    customer_name: Mapped[str]
    contact: Mapped[str]
    comment: Mapped[str] = mapped_column(Text, default="")
    # new | needs_changes | awaiting_material | in_progress | done | cancelled
    status: Mapped[str] = mapped_column(String(24), default="new")
    preorder: Mapped[bool] = mapped_column(default=False)
    items: Mapped[list] = mapped_column(JSON)
    quote: Mapped[dict] = mapped_column(JSON)
    feedback: Mapped[list] = mapped_column(JSON, default=list)
    plan_preview: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)


def make_sessionmaker(url: str) -> sessionmaker:
    engine = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {})
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)
