import pytest
from uuid import uuid4
from decimal import Decimal as D
from app.db import engine, db
from app.books import result
from app.main import app
from fastapi.testclient import TestClient


@pytest.fixture
def api():
    from sqlalchemy import text

    with engine.connect() as conn:
        trx = conn.begin()
        conn.execute(
            text(
                "delete from score where enrollment in (select e.id from enrollment e join student s on s.id=e.student join institution i on i.id=s.org where i.code='CEDROS' and s.last_name='Suárez Ortiz')"
            )
        )
        app.dependency_overrides[db] = lambda: conn
        with TestClient(
            app, base_url="https://testserver/api/v1/", headers={"X-Planapp": "1"}
        ) as client:
            yield client
        app.dependency_overrides.clear()
        trx.rollback()


def login(api, name="docente"):
    assert (
        api.post(
            "auth/login",
            json=dict(code="CEDROS", login=name, password="PlanappDemo!27"),
        ).status_code
        == 200
    )
    return api.get("dashboard").json()["books"]


def change(b, i=-1):
    return dict(
        book=b["id"],
        activity=b["activities"][0]["id"],
        enrollment=b["students"][i]["id"],
        operation=str(uuid4()),
        version=0,
        value="4.00",
    )


def test_auth(api):
    assert api.get("dashboard").status_code == 401
    for retired in ("laura", "mariana"):
        assert api.post("auth/login",json=dict(code="CEDROS",login=retired,
                        password="PlanappDemo!27")).status_code==401
    assert (
        api.post(
            "auth/login", json=dict(code="CEDROS", login="docente", password="wrong")
        ).status_code
        == 401
    )


def test_admin(api):
    assert api.post("scores", json=change(login(api, "admin")[0])).status_code == 403


def test_admin_rooms(api):
    from sqlalchemy import text

    login(api)
    assert "rooms" not in api.get("dashboard").json()
    conn = app.dependency_overrides[db]()
    conn.execute(text("""
        with org as (insert into institution(code,name) values ('OTRA','Otra') returning id),
        yr as (insert into school_year(org,year,minimum,maximum,pass)
               select id,2026,0,5,3 from org returning id),
        period_added as (insert into period(yr,number,cutoff) select id,2,now() from yr)
        insert into classroom(yr,label) select id,'Ajeno' from yr
    """))
    conn.execute(text("""
        insert into classroom(yr,label) select y.id,'Vacío' from school_year y
        join institution i on i.id=y.org where i.code='CEDROS'
    """))
    books = login(api, "admin")
    rooms = api.get("dashboard").json()["rooms"]
    assert {r["label"] for r in rooms} == {"7A", "7B", "8A", "Vacío"}
    empty = next(r for r in rooms if r["label"] == "Vacío")
    assert empty["students"] == 0 and empty["subject_id"] is None
    for b in books:
        r = next(r for r in rooms if r["book"] == b["id"])
        assert r["room"] == b["room"] and r["students"] == len(b["students"]) == 8
        assert (r["year"], r["number"], r["subject"]) == (b["year"], b["number"], b["subject"])


def test_activities(api):
    b = next(b for b in login(api) if not b["activities"])
    x = dict(book=b["id"], name="Taller", weight="50", goal="Practicar")
    r = api.post("activities", json=x)
    assert r.status_code == 201
    path = "activities/" + r.json()["id"]
    assert api.get(path).json()["name"] == "Taller"
    assert api.patch(path, json={**x, "name": "Quiz"}).status_code == 200
    assert api.delete(path).status_code == 204
    assert api.get(path).status_code == 404
    assert api.post("gradebooks/" + b["id"] + "/confirm").status_code == 409
    assert api.post("activities", json=x).status_code == 201
    assert api.post("gradebooks/" + b["id"] + "/confirm").status_code == 200
    assert not api.get("activities",params={"book_id": b["id"]}).json()[0]["draft"]


def test_scores(api):
    b = login(api)[0]
    x = change(b)
    assert api.post("scores", json={**x, "value": 6}).status_code == 400
    r = api.post("scores", json=x)
    assert r.status_code == 201
    path = "scores/" + r.json()["id"]
    assert api.get(path).status_code == 200
    assert (
        api.patch(
            path, json={**x, "operation": str(uuid4()), "version": 1, "value": "3.20"}
        ).status_code
        == 200
    )
    assert (
        api.delete(path, params=dict(version=2, operation=str(uuid4()))).status_code
        == 204
    )
    assert api.get(path).status_code == 404
    assert api.delete("activities/" + x["activity"]).status_code == 409


def test_partial_and_replay(api):
    b = login(api)[0]
    x = change(b)
    items = [x, {**change(b, 0), "value": "1.50"}]
    r = api.post("sync", json=items).json()
    assert r[0]["score"]["version"] == 1 and r[1]["status"] == 409
    assert api.post("sync", json=items).json() == r


def test_isolation(api):
    books = login(api)
    assert (
        api.post(
            "scores",
            json={**change(books[0]), "enrollment": books[1]["students"][0]["id"]},
        ).status_code
        == 404
    )


def test_calculation():
    assert result({1: 50, 2: 50}, {1: "3", 2: "2.99"}, 3) == (D("3.00"), "Aprobada")
    assert result({1: 50, 2: 50}, {1: "0"}, 3) == (0, "Incompleta")
    assert result({1: 50, 2: 50}, {}, 3)[0] is None

def test_cutoff(api):
    from sqlalchemy import text
    b = login(api)[0]
    conn = app.dependency_overrides[db]()
    conn.execute(text("update period set cutoff=now()-interval '1 hour'"))
    assert api.post("sync", json=[change(b)]).json()[0]["status"] == 403

def test_revoke(api):
    from sqlalchemy import text
    b = login(api)[0]
    conn = app.dependency_overrides[db]()
    conn.execute(text("update account set active=false where login='docente'"))
    assert api.post("sync", json=[change(b)]).status_code == 401
