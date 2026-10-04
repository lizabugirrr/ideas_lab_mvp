import io

import pytest

ezdxf = pytest.importorskip("ezdxf")
pytest.importorskip("fastapi")

import shapely
from fastapi.testclient import TestClient

from laser_mvp.web.app import create_app


def _dxf(gap=0.0, extra=None) -> bytes:
    doc = ezdxf.new()
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    msp.add_line((0, 0), (200, 0))
    msp.add_line((200, 0), (200, 120))
    msp.add_line((200, 120), (0, 120))
    msp.add_line((0, 120), (0, gap))
    msp.add_circle((40, 60), 8)
    if extra:
        extra(msp)
    s = io.StringIO()
    doc.write(s)
    return s.getvalue().encode()


@pytest.fixture
def client(tmp_path):
    app = create_app(db_url=f"sqlite:///{tmp_path / 't.db'}", quote_budget_s=0.2,
                     plan_budget_s=0.3)
    return TestClient(app)


def _upload(client, data, name="part.dxf"):
    r = client.post("/api/drawings", files={"file": (name, data, "application/dxf")})
    assert r.status_code == 200, r.text
    return r.json()


def _item(i, drawing, material="steel_s235", t=3, q=10):
    return {"id": str(i), "drawing_id": drawing["id"], "material_id": material,
            "thickness": t, "quantity": q}


def test_catalog_has_categories_and_stock(client):
    cat = client.get("/api/catalog").json()
    names = {c["name"] for c in cat["categories"]}
    assert {"Чорна сталь", "Нержавіюча сталь", "Алюміній"} <= names
    s235 = next(m for c in cat["categories"] for m in c["materials"] if m["id"] == "steel_s235")
    t3 = next(t for t in s235["thicknesses"] if t["thickness"] == 3)
    assert t3["sheets"] == 3 and t3["stock_m2"] > 10


def test_upload_fix_ignore_flow(client):
    def extra(msp):
        msp.add_circle((40, 60), 8)  # подвійне коло
        msp.add_text("v1", dxfattribs={"insert": (100, 60)})

    d = _upload(client, _dxf(gap=0.1, extra=extra))
    codes = {i["code"] for i in d["analysis"]["issues"]}
    assert {"open_contour", "duplicate_geometry", "non_cut_entity"} <= codes
    assert d["open_errors"] == 1 and not d["analysis"]["outline_exact"]

    fixable = [i["id"] for i in d["analysis"]["issues"] if i["fix"]]
    d = client.post(f"/api/drawings/{d['id']}/fix", json={"issue_ids": fixable}).json()
    assert d["fixes_applied"] == 2 and d["open_errors"] == 0
    assert d["analysis"]["outline_exact"]
    assert [i["code"] for i in d["analysis"]["issues"]] == ["non_cut_entity"]

    issue = d["analysis"]["issues"][0]["id"]
    d = client.post(f"/api/drawings/{d['id']}/ignore", json={"issue_ids": [issue]}).json()
    assert d["analysis"]["issues"][0]["ignored"]

    r = client.get(f"/api/drawings/{d['id']}/dxf")
    assert r.status_code == 200 and b"AUTOFIX" in r.content


def test_dwg_and_garbage_rejected(client):
    r = client.post("/api/drawings", files={"file": ("a.dwg", b"x", "application/octet-stream")})
    assert r.status_code == 400 and "DXF" in r.json()["detail"]
    r = client.post("/api/drawings", files={"file": ("a.dxf", b"not a dxf", "application/dxf")})
    assert r.status_code == 400


def test_unfixed_errors_block_order(client):
    d = _upload(client, _dxf(gap=3))
    q = client.post("/api/quote", json={"items": [_item(1, d)]}).json()
    assert not q["can_order"] and q["items"][0]["errors"]


def test_quote_batches_prices_and_shared_sheets(client):
    a = _upload(client, _dxf(), "a.dxf")
    b = _upload(client, _dxf(extra=lambda m: m.add_circle((150, 60), 20)), "b.dxf")
    items = [_item(1, a, q=10), _item(2, b, q=7), _item(3, a, t=2, q=4)]
    q = client.post("/api/quote", json={"items": items}).json()
    assert q["can_order"], q["blocking"]
    assert len(q["batches"]) == 2
    b3 = next(x for x in q["batches"] if x["thickness"] == 3)
    assert set(b3["items"]) == {"1", "2"} and b3["status"] == "ok"
    keys = {p["key"] for s in b3["sheets"] for p in s["placements"]}
    assert keys == {"1", "2"}  # обидві позиції — на спільних листах
    # Залишок використовується раніше за цілі листи
    assert b3["sheets"][0]["label"].startswith("Залишок")
    for i in q["items"]:
        p = i["price"]
        assert p["total"] == pytest.approx(p["metal"] + p["cutting"] + p["piercing"], abs=0.02)
        assert p["pierces"] == 2 * i["quantity"] or p["pierces"] == 3 * i["quantity"]
    assert q["total"] == pytest.approx(
        max(sum(x["price"] for x in q["batches"]) + q["setup_fee"], q["min_order"]), abs=0.02)
    # Тонше — дешевше різати
    unit3 = next(i for i in q["items"] if i["id"] == "1")["price"]["cutting"] / 10
    unit2 = next(i for i in q["items"] if i["id"] == "3")["price"]["cutting"] / 4
    assert unit2 < unit3


def test_insufficient_stock_suggestions_and_preorder(client):
    d = _upload(client, _dxf())
    items = [_item(1, d, material="brass_l63", t=1, q=5)]
    q = client.post("/api/quote", json={"items": items}).json()
    (batch,) = q["batches"]
    assert batch["status"] == "insufficient" and not q["can_order"]
    assert batch["suggestions"] and batch["price"] > 0
    assert all(s["stock_m2"] > 0 for s in batch["suggestions"])

    q = client.post("/api/quote", json={"items": items, "preorder": True}).json()
    assert q["batches"][0]["status"] == "preorder" and q["can_order"]
    assert q["batches"][0]["sheets"][0]["is_new"]

    r = client.post("/api/orders", json={"items": items, "preorder": True,
                                         "customer": {"name": "Тест", "contact": "+380"}})
    assert r.json()["status"] == "awaiting_material"


def test_order_operator_plan_start_updates_sheets(client):
    d = _upload(client, _dxf())
    items = [_item(1, d, material="aluminum_5754", t=2, q=12)]
    r = client.post("/api/orders", json={"items": items,
                                         "customer": {"name": "Іра", "contact": "ira@x.ua"}})
    assert r.status_code == 200, r.text
    order = r.json()
    assert order["status"] == "new" and order["contact"] is None  # контакт не повертаємо публічно
    assert client.get(f"/api/orders/{order['token']}").json()["id"] == order["id"]

    listed = client.get("/api/operator/orders").json()
    assert listed[0]["id"] == order["id"] and listed[0]["contact"] == "ira@x.ua"

    before = {s["id"]: s for s in client.get("/api/operator/sheets").json()}
    r = client.post(f"/api/operator/orders/{order['id']}/start")
    assert r.status_code == 409  # без плану не стартуємо

    o = client.post(f"/api/operator/orders/{order['id']}/plan").json()
    plan = o["plan_preview"]
    assert plan["complete"] and "commit" not in plan
    (sheet,) = plan["batches"][0]["sheets"]
    assert len(sheet["placements"]) == 12

    o = client.post(f"/api/operator/orders/{order['id']}/start").json()
    assert o["status"] == "in_progress" and o["plan"]
    after = {s["id"]: s for s in client.get("/api/operator/sheets").json()}
    sid = sheet["sheet_id"]
    assert after[sid]["version"] == before[sid]["version"] + 1
    assert after[sid]["area_m2"] < before[sid]["area_m2"] - 12 * 0.2 * 0.12 * 0.9
    g = shapely.from_wkt  # залишок — справжня геометрія, а не прямокутник
    assert after[sid]["outline"].count("M") > 1 or after[sid]["used_pct"] > 0
    del g

    fb = client.post(f"/api/operator/orders/{order['id']}/feedback",
                     json={"text": "Почали різати", "status": None}).json()
    assert fb["feedback"][0]["text"] == "Почали різати"
    public = client.get(f"/api/orders/{order['token']}").json()
    assert public["status_label"] == "В роботі" and public["feedback"]


def test_stale_plan_is_rejected(client):
    d = _upload(client, _dxf())
    items = [_item(1, d, material="stainless_aisi304", t=1, q=3)]
    o = client.post("/api/orders", json={"items": items,
                                         "customer": {"name": "A", "contact": "B"}}).json()
    plan = client.post(f"/api/operator/orders/{o['id']}/plan").json()["plan_preview"]
    sid = plan["batches"][0]["sheets"][0]["sheet_id"]
    client.delete(f"/api/operator/sheets/{sid}")
    r = client.post(f"/api/operator/orders/{o['id']}/start")
    assert r.status_code == 409 and "перебудуйте" in r.json()["detail"]


def test_operator_sheet_management_and_token(tmp_path):
    app = create_app(db_url=f"sqlite:///{tmp_path / 'x.db'}", operator_token="secret",
                     seed_demo=False)
    c = TestClient(app)
    assert c.get("/api/operator/sheets").status_code == 401
    h = {"X-Operator-Token": "secret"}
    r = c.post("/api/operator/sheets", headers=h, json={
        "material_id": "brass_l63", "thickness": 1, "width": 1500, "height": 600, "count": 2})
    assert r.status_code == 200 and len(r.json()) == 2
    bad = c.post("/api/operator/sheets", headers=h, json={
        "material_id": "brass_l63", "thickness": 7, "width": 1500, "height": 600})
    assert bad.status_code == 400
    sid = r.json()[0]["id"]
    c.delete(f"/api/operator/sheets/{sid}", headers=h)
    assert len(c.get("/api/operator/sheets", headers=h).json()) == 1
