"""Pruebas de integración con la misma transacción reversible de test_api."""
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

from sqlalchemy import text
from test_api import api, login
from app.db import db
from app.main import app
from app.report_data import consolidate, goals, load_reports
from app.science import install, ACTIVITIES
from decimal import Decimal
import pytest
from app.report_pdf import safe


def execute(query, **params):
    return app.dependency_overrides[db]().execute(text(query), params)


def url(b):
    return f"reports/{b['room']}/{b['year']}/{b['number']}"


def test_access(api):
    path = f"reports/{uuid4()}/2026/2"
    assert api.get(path).status_code == 401
    b = login(api)[0]
    assert api.get(url(b)).status_code == 403
    assert api.post(url(b) + "/batch/pdf", json={"revision": "x"}).status_code == 403
    books = login(api, "admin")
    b = books[0]
    assert api.get(path).status_code == 404
    assert api.get(url(b) + "0").status_code == 404
    assert api.get(url(b) + "/students/" + str(uuid4())).status_code == 404
    other = next(x for x in books if x["room"] != b["room"])
    assert api.post(url(b) + "/students/" + other["students"][0]["id"] + "/pdf").status_code == 404
    foreign = execute("""
      with org as (insert into institution(code,name) values ('OTRA','Otra') returning id),
      yr as (insert into school_year(org,year,minimum,maximum,pass)
             select id,2026,0,5,3 from org returning id),
      added as (insert into period(yr,number,cutoff) select id,2,now() from yr)
      insert into classroom(yr,label) select id,'7A' from yr returning id
    """).scalar_one()
    assert api.get(f"reports/{foreign}/2026/2").status_code == 404


def fill(room):
    execute("""insert into score(book,room,activity,enrollment,value)
               select b.id,b.room,a.id,e.id,0 from book b join activity a on a.book=b.id
               join enrollment e on e.room=b.room and e.active
               where b.room=:room and not a.draft on conflict do nothing""", room=room)


def test_files(api):
    b = login(api, "admin")[0]
    fill(b["room"])
    path = url(b)
    data = api.get(path).json()
    assert data["phase"] == "Abierto" and data["available"] == 8
    assert len(data["notices"]) == 3 and data["draft"]
    assert data["students"][0]["complete"] == 3
    assert data["students"][-1]["complete"] == 3
    individual = path + "/students/" + data["students"][0]["id"]
    assert len(api.get(individual).json()["students"]) == 1
    for flag, disposition in [("true", "inline"), ("false", "attachment")]:
        res = api.post(individual + "/pdf?preview=" + flag)
        assert res.headers["content-type"] == "application/pdf"
        assert res.headers["content-disposition"].startswith(disposition)
        assert res.headers["cache-control"] == "no-store"
        assert res.content.startswith(b"%PDF") and res.content.rstrip().endswith(b"%%EOF")
    payload = {"revision": data["revision"]}
    assert api.post(path + "/batch/pdf", json=payload).content.startswith(b"%PDF")
    z = api.post(path + "/batch/zip", json=payload)
    assert z.headers["content-type"] == "application/zip"
    with ZipFile(BytesIO(z.content)) as archive:
        assert len(archive.namelist()) == 8
        assert all(archive.read(n).startswith(b"%PDF") for n in archive.namelist())
    assert execute("select count(*) from audit where event like 'report.%'").scalar_one() >= 4


def test_review_and_cutoff(api):
    b = login(api, "admin")[0]
    fill(b["room"])
    path = url(b)
    execute("update period set cutoff=now()-interval '1 day'")
    data = api.get(path).json()
    assert data["status"] == "Requiere revisión" and not data["available"]
    assert "conflictos" in data["blocks"][0]
    assert api.post(path + "/batch/pdf", json={"revision":data["revision"]}).status_code == 409
    assert api.post(path + "/students/" + b["students"][0]["id"] + "/pdf").status_code == 409
    execute("update period set cutoff=now()+interval '1 day'")
    execute("insert into period(yr,number,cutoff) select yr,3,now()+interval '1 month' from period")
    future = api.get(url({**b,"number":3})).json()
    assert future["phase"] == "Futuro" and future["available"] == 0


def test_partial_and_names(api):
    b = login(api, "admin")[0]
    fill(b["room"])
    path = url(b)
    old = api.get(path).json()
    execute("""update student set last_name='../Muñoz',first_name='Ángel'
               where id in (select student from enrollment where room=:room)""", room=b["room"])
    execute("""update student set first_name='' where id=(
              select student from enrollment where id=:id)""", id=b["students"][0]["id"])
    data = api.get(path).json()
    assert data["status"] == "Parcialmente disponible" and data["available"] == 7
    batch = path + "/batch/zip"
    assert api.post(batch,json={"revision":old["revision"],"confirm_partial":True}).status_code == 409
    payload = {"revision":data["revision"]}
    assert api.post(batch,json=payload).status_code == 409
    res = api.post(batch,json={**payload,"confirm_partial":True})
    with ZipFile(BytesIO(res.content)) as archive:
        names = archive.namelist()
        assert len(set(names)) == len(names) == 7
        assert all("/" not in n and ".." not in n and "Munoz_Angel" in n for n in names)


def test_central_calculation(api):
    books = login(api,"admin")
    b = books[0]
    def read(book):
        conn = app.dependency_overrides[db]()
        org = execute("select id from institution where code='CEDROS'").scalar_one()
        return load_reports(conn, {"org":org,"role":"admin"}, book["room"], book["year"], book["number"])
    before = read(b)
    assert before["students"][5]["lines"][0]["grade"] == "3,13"
    assert before["students"][-1]["lines"][0]["grade"] == ""
    execute("update score set value=0 where book=:id", id=b["id"])
    after = read(b)
    assert after["students"][0]["lines"][0]["grade"] == "0,00"
    assert after["revision"] != before["revision"]
    unconfigured = read(next(x for x in books if not x["activities"]))
    assert unconfigured["students"][0]["lines"][-1]["grade"] == ""
    assert not unconfigured["available"] and not unconfigured["batch_allowed"]
    assert not unconfigured["students"][0]["pending"][-1]["configured"]


def test_activity_goals():
    acts = [dict(id=i, name="Taller", goal="Niño <a> & ñ") for i in range(6)]
    acts[4]["goal"] = ""
    assert goals(acts, dict(enumerate([0, 1, 2, 5, 4, None]))) == [
        ("Taller", "Niño <a> & ñ")] * 4 + [("Taller", "")]
    assert safe("../../:A*?") == "A"


def test_one_missing(api):
    b = next(x for x in login(api,"admin") if x["label"]=="7A" and x["subject"]=="Ciencias")
    path = url(b)
    first, other = [s["id"] for s in b["students"][:2]]
    execute("update enrollment set active=false where room=:room and id not in (:a,:b)",
            room=b["room"], a=first, b=other)
    fill(b["room"])
    activity = b["activities"][0]["id"]
    execute("delete from score where activity=:a and enrollment=:e", a=activity, e=other)
    execute("insert into activity(book,name,goal,weight,draft) values(:b,'Oculta','Borrador',10,true)", b=b["id"])
    def pdf(e):
        return path + "/students/" + e + "/pdf"

    def check_missing():
        data = api.get(path).json()
        assert len(data["students"]) == 2 and data["pending_count"] == data["available"] == 1
        assert not data["batch_allowed"]
        pending = data["students"][1]["pending"]
        assert len(pending)==1 and pending[0]["done"]==3 and len(pending[0]["activities"])==4
        assert api.post(pdf(first)).status_code == 200
        assert api.post(pdf(other)).status_code == api.post(pdf(other)+"?preview=true").status_code == 409
        for kind in ("pdf","zip"):
            assert api.post(path+"/batch/"+kind,json={"revision":data["revision"],"confirm_partial":True}).status_code==409
        return data["revision"]

    old = check_missing()
    login(api)
    response = api.post("scores",json=dict(activity=activity, enrollment=other, book=b["id"],
                                           operation=str(uuid4()), version=0, value="0.00"))
    assert response.status_code==201
    login(api,"admin")
    current = api.get(path).json()
    assert current["batch_allowed"] and current["draft"]
    assert api.post(pdf(other),params={"revision":old}).status_code==409
    assert api.post(pdf(other)+"?preview=true").status_code==200
    for kind in ("pdf","zip"):
        assert api.post(path+"/batch/"+kind,json={"revision":current["revision"]}).status_code==200
    login(api)
    assert api.delete("scores/"+response.json()["id"],params=dict(version=1,operation=str(uuid4()))).status_code==204
    login(api,"admin")
    assert api.post(pdf(other),params={"revision":current["revision"]}).status_code==409
    check_missing()


def test_exact_counts():
    acts = [dict(id=i, name=str(i), goal="", weight="0.05") for i in range(2000)]
    row = dict(school="Prueba",label="A",year=2026,number=2,cutoff=None,minimum=0,maximum=5,
               future_year=False,earlier_open=False,past_cutoff=False,
               roster=[dict(id="e",first="A",last="B")],
               subjects=[dict(name="Ciencias",book="b",teacher="T",activities=acts)],
               scores=[dict(student="e",activity=i,value="1") for i in range(1999)])
    row["pass"] = 3
    assert round(1999/2000*100)==100
    data=consolidate(row)
    assert not data["available"] and not data["batch_allowed"]


def test_invalid_scope(api):
    b = login(api,"admin")[0]
    fill(b["room"])
    path = url(b)
    execute("update activity set weight=24 where book=:b",b=b["id"])
    data=api.get(path).json()
    assert not data["available"] and not data["students"][0]["pending"][0]["configured"]
    room=execute("insert into classroom(yr,label) select yr,'Sin materias' from book where id=:b returning id", b=b["id"]).scalar_one()
    path=url({**b,"room":room})
    assert not api.get(path).json()["batch_allowed"]
    execute("update enrollment set active=false where id=:e",e=b["students"][0]["id"])
    execute("""insert into enrollment(org,yr,room,student)
               select org,yr,:room,student from enrollment where id=:e""", room=room,e=b["students"][0]["id"])
    assert not api.get(path).json()["available"]
    assert api.get(url(b)+"/students/"+b["students"][0]["id"]).status_code==404


def test_science(api,monkeypatch):
    c = app.dependency_overrides[db]()
    books = [b for b in login(api) if b["subject"]=="Ciencias"]
    assert sorted(b["label"] for b in books)==["7A","7B","8A"]
    for b in books:
        assert b["teacher_name"]=="Docente" and b["editable"] and not b["scores"]
        assert [(a["name"],Decimal(a["weight"]),a["goal"]) for a in b["activities"] if not a["draft"]]==ACTIVITIES
        assert sum(Decimal(a["weight"]) for a in b["activities"])==100
    from test_api import change
    assert api.post("scores",json=change(books[0])).status_code==201
    before = login(api)
    assert install(c)==install(c)==[]
    assert login(api)==before
    execute("update activity set goal='Edición posterior' where book=:b", b=books[2]["id"])
    with pytest.raises(ValueError,match="incompatible"):
        install(c)
    assert execute("select distinct goal from activity where book=:b",b=books[2]["id"]).scalar_one()=="Edición posterior"
    monkeypatch.setenv("LOCAL_DEMO","0")
    with pytest.raises(ValueError,match="demo local"):
        install(c)
