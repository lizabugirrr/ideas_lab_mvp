"""FastAPI-застосунок: API для сторінки замовника та кабінету оператора.

Запуск: `laser-mvp serve` (або `uvicorn laser_mvp.web.app:app`).
Налаштування через змінні середовища:
    LASER_DB_URL          — рядок підключення SQLAlchemy (за замовчуванням SQLite у data/private/)
    LASER_CATALOG         — шлях до каталогу матеріалів (за замовчуванням data/materials.json)
    LASER_OPERATOR_TOKEN  — якщо задано, API оператора вимагає заголовок X-Operator-Token
    LASER_CORS_ORIGINS    — дозволені origin фронтенду через кому (напр. http://localhost:3000)
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import services as svc
from .db import make_sessionmaker

ROOT = Path(__file__).resolve().parents[3]


class CartItem(BaseModel):
    id: str
    drawing_id: str
    material_id: str
    thickness: float
    quantity: int


class QuoteRequest(BaseModel):
    items: list[CartItem]
    preorder: bool = False


class Customer(BaseModel):
    name: str
    contact: str
    comment: str = ""


class OrderRequest(QuoteRequest):
    customer: Customer


class IssueIds(BaseModel):
    issue_ids: list[str]


class IgnoreRequest(IssueIds):
    ignored: bool = True


class SheetCreate(BaseModel):
    material_id: str
    thickness: float
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    count: int = Field(default=1, ge=1, le=100)
    note: str = ""


class FeedbackRequest(BaseModel):
    text: str
    status: str | None = None


class StatusRequest(BaseModel):
    status: str


def create_app(
    db_url: str | None = None,
    catalog_path: str | Path | None = None,
    seed_demo: bool = True,
    operator_token: str | None = None,
    quote_budget_s: float = 1.0,
    plan_budget_s: float = 4.0,
) -> FastAPI:
    if db_url is None:
        db_url = os.environ.get("LASER_DB_URL")
    if db_url is None:
        (ROOT / "data/private").mkdir(parents=True, exist_ok=True)
        db_url = f"sqlite:///{ROOT / 'data/private/laser.db'}"
    catalog_path = catalog_path or os.environ.get("LASER_CATALOG", ROOT / "data/materials.json")
    operator_token = operator_token or os.environ.get("LASER_OPERATOR_TOKEN")

    session_factory = make_sessionmaker(db_url)
    with session_factory() as s:
        settings = svc.load_catalog(s, catalog_path)
        if seed_demo:
            svc.seed_demo_stock(s)
        s.commit()
    settings.quote_budget_s, settings.plan_budget_s = quote_budget_s, plan_budget_s

    app = FastAPI(title="Laser MVP", version="0.2.0")
    origins = [o for o in os.environ.get("LASER_CORS_ORIGINS", "").split(",") if o]
    if origins:
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"],
                           allow_headers=["*"])

    @app.exception_handler(svc.ServiceError)
    def _service_error(_: Request, e: svc.ServiceError) -> JSONResponse:
        return JSONResponse({"detail": e.message}, status_code=e.status)

    def db() -> Iterator[Session]:
        with session_factory() as s:
            yield s

    def operator(x_operator_token: str | None = Header(default=None)) -> None:
        if operator_token and x_operator_token != operator_token:
            raise HTTPException(401, "Потрібен токен оператора")

    # -------------------------------------------------------------- замовник

    @app.get("/api/catalog")
    def catalog(s: Session = Depends(db)) -> dict[str, Any]:
        return svc.catalog_json(s, settings.material_order) | {"pricing": settings.pricing}

    @app.post("/api/drawings")
    async def upload_drawing(file: UploadFile = File(...), s: Session = Depends(db)):
        data = await file.read()
        d = svc.create_drawing(s, file.filename or "drawing.dxf", data)
        s.commit()
        return svc.drawing_json(d)

    @app.get("/api/drawings/{drawing_id}")
    def drawing(drawing_id: str, s: Session = Depends(db)):
        return svc.drawing_json(svc.get_drawing(s, drawing_id))

    @app.post("/api/drawings/{drawing_id}/fix")
    def fix(drawing_id: str, req: IssueIds, s: Session = Depends(db)):
        d = svc.get_drawing(s, drawing_id)
        svc.fix_issues(d, req.issue_ids)
        s.commit()
        return svc.drawing_json(d)

    @app.post("/api/drawings/{drawing_id}/ignore")
    def ignore(drawing_id: str, req: IgnoreRequest, s: Session = Depends(db)):
        d = svc.get_drawing(s, drawing_id)
        svc.ignore_issues(d, req.issue_ids, req.ignored)
        s.commit()
        return svc.drawing_json(d)

    @app.get("/api/drawings/{drawing_id}/dxf")
    def download_dxf(drawing_id: str, s: Session = Depends(db)):
        d = svc.get_drawing(s, drawing_id)
        name = Path(d.filename).stem + ("_fixed" if d.fixes_applied else "") + ".dxf"
        return Response(d.current, media_type="application/dxf",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.post("/api/quote")
    def quote(req: QuoteRequest, s: Session = Depends(db)):
        return svc.quote(s, settings, [i.model_dump() for i in req.items], req.preorder)

    @app.post("/api/orders")
    def create_order(req: OrderRequest, s: Session = Depends(db)):
        o = svc.create_order(s, settings, req.model_dump())
        s.commit()
        return svc.order_json(o)

    @app.get("/api/orders/{token}")
    def order_by_token(token: str, s: Session = Depends(db)):
        o = s.query(svc.Order).filter_by(token=token).one_or_none()
        if o is None:
            raise svc.ServiceError("Замовлення не знайдено", 404)
        return svc.order_json(o)

    # -------------------------------------------------------------- оператор

    op = [Depends(operator)]

    @app.get("/api/operator/sheets", dependencies=op)
    def sheets(include_inactive: bool = False, s: Session = Depends(db)):
        return svc.list_sheets(s, include_inactive)

    @app.post("/api/operator/sheets", dependencies=op)
    def add_sheets(req: SheetCreate, s: Session = Depends(db)):
        rows = svc.add_sheets(s, req.material_id, req.thickness, req.width, req.height,
                              req.count, req.note)
        s.commit()
        return [svc.sheet_json(r) for r in rows]

    @app.delete("/api/operator/sheets/{sheet_id}", dependencies=op)
    def remove_sheet(sheet_id: int, s: Session = Depends(db)):
        svc.remove_sheet(s, sheet_id)
        s.commit()
        return {"ok": True}

    @app.get("/api/operator/orders", dependencies=op)
    def orders(s: Session = Depends(db)):
        return svc.list_orders(s)

    @app.get("/api/operator/orders/{order_id}", dependencies=op)
    def order(order_id: int, s: Session = Depends(db)):
        return svc.order_json(svc.get_order(s, order_id), s, full=True)

    @app.post("/api/operator/orders/{order_id}/feedback", dependencies=op)
    def feedback(order_id: int, req: FeedbackRequest, s: Session = Depends(db)):
        o = svc.get_order(s, order_id)
        svc.add_feedback(o, req.text, req.status)
        s.commit()
        return svc.order_json(o, s, full=True)

    @app.post("/api/operator/orders/{order_id}/status", dependencies=op)
    def status(order_id: int, req: StatusRequest, s: Session = Depends(db)):
        o = svc.get_order(s, order_id)
        svc.set_status(o, req.status)
        s.commit()
        return svc.order_json(o, s, full=True)

    @app.post("/api/operator/orders/{order_id}/plan", dependencies=op)
    def plan(order_id: int, s: Session = Depends(db)):
        o = svc.get_order(s, order_id)
        svc.plan_order(s, settings, o)
        s.commit()
        return svc.order_json(o, s, full=True)

    @app.post("/api/operator/orders/{order_id}/start", dependencies=op)
    def start(order_id: int, s: Session = Depends(db)):
        o = svc.get_order(s, order_id)
        svc.start_order(s, o)
        s.commit()
        return svc.order_json(o, s, full=True)

    @app.get("/api/operator/drawings/{drawing_id}/dxf", dependencies=op)
    def operator_dxf(drawing_id: str, s: Session = Depends(db)):
        return download_dxf(drawing_id, s)

    return app


def __getattr__(name: str):
    # `uvicorn laser_mvp.web.app:app` — створюємо застосунок лише на вимогу
    if name == "app":
        return create_app()
    raise AttributeError(name)
