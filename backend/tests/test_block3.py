"""Escenarios reversibles sobre la semilla aislada."""
from uuid import uuid4

import pytest
from app.db import db
from app.demo_accounts import rename
from app.main import app
from app.science import install
from test_api import api, login
from test_reports import execute, fill, url


def science(api):
    return next(b for b in login(api) if b["subject"] == "Ciencias" and b["label"] == "7A")


def distribute(api, b, amounts, remove=None):
    path = f"gradebooks/{b['id']}/weights"
    current = api.get(path).json()
    remove = remove or []
    ids = [a["id"] for a in current["activities"] if a["id"] not in remove]
    return path, dict(revision=current["revision"], weights=dict(zip(ids, amounts)), remove=remove)


def apply(api, path, payload):
    response = api.post(path + "/preview", json=payload)
    assert response.status_code == 200, response.text
    review = response.json()
    assert api.post(path + "/confirm", json=dict(**payload, review=review["review"],
                                                confirm_removal=True)).status_code == 200
    return review


def test_recalculation(api):
    b = science(api)
    for student, values in zip(b["students"], [[5,4.5,4,2], [4,4,4,1], [2,2,2,5], [0]]):
        for a, value in zip(b["activities"], values):
            execute("""insert into score(book,room,activity,enrollment,value)
                       values(:b,:r,:a,:e,:v)""", b=b["id"], r=b["room"], a=a["id"],
                    e=student["id"], v=value)
    before = science(api)
    path, payload = distribute(api,b,["15,00","20.00",25,40])
    review = apply(api,path,payload)
    first, down, up, partial, empty = review["students"][:5]
    assert (first["old"],first["new"]) == ("3.73","3.45")
    assert down["before"]=="Aprobada" and down["after"]=="Reprobada"
    assert up["before"]=="Reprobada" and up["after"]=="Aprobada"
    assert review["up"]==review["down"]==1
    assert partial["after"]=="Incompleta" and empty["new"] is None
    after = science(api)
    assert after["scores"] == before["scores"]
    assert after["students"][0]["total"]==3.45
    audit = execute("""select details from audit where event='weights.confirm'
                       and details->>'book'=:id order by id desc limit 1""",id=b["id"]).scalar_one()
    assert audit["before"] and audit["after"]["weights"] and audit["org"]


def test_draft_and_validation(api):
    b = science(api)
    for value in [0,-2,101,"15.001","15,2.3",None,25]:
        path,payload = distribute(api,b,[value,20,25,40])
        assert api.post(path+"/preview",json=payload).status_code==422
    path,payload = distribute(api,b,[10,None,25,40])
    assert api.put(path+"/draft",json=payload).status_code==200
    assert api.get(path).json()["draft"]["weights"][b["activities"][0]["id"]]=="10"
    assert science(api)["activities"]==b["activities"]
    assert api.put(path+"/draft",json=payload).status_code==409
    assert api.post(f"gradebooks/{b['id']}/confirm").status_code==409
    path,payload = distribute(api,b,[15,20,25,40])
    apply(api,path,payload)
    assert api.get(path).json()["draft"] is None
    assert not science(api)["scores"]


def test_stale_scores_and_permissions(api):
    b = science(api)
    path,payload=distribute(api,b,[15,20,25,40])
    review=api.post(path+"/preview",json=payload).json()
    fill(b["room"])
    submit=dict(**payload,review=review["review"])
    assert api.post(path+"/confirm",json=submit).status_code==409
    assert science(api)["activities"]==b["activities"]
    login(api,"admin")
    assert api.post(path+"/confirm",json=submit).status_code==403
    assert api.get(path).status_code==403
    login(api)
    execute("update period set cutoff=now()-interval '1 hour'")
    assert api.post(path+"/confirm",json=submit).status_code==403


def test_text_and_new_column(api):
    b=science(api)
    fill(b["room"])
    before=science(api)
    act=b["activities"][0]
    item=dict(book=b["id"],name="Taller nuevo",goal="Línea 1\nLínea 2",weight=act["weight"])
    endpoint="activities/"+act["id"]
    assert api.patch(endpoint,json={**item,"goal":"a"*1001}).status_code==422
    assert api.patch(endpoint,json={**item,"name":"a"*101}).status_code==422
    assert api.patch(endpoint,json={**item,"weight":10}).status_code==409
    assert api.patch(endpoint,json=item).json()["id"]==act["id"]
    after=science(api)
    assert before["students"]==after["students"] and before["scores"]==after["scores"]
    login(api,"admin")
    assert api.patch(endpoint,json=item).status_code==403
    assert api.get(url(b)).json()["batch_allowed"]
    login(api)
    extra=api.post("activities",json={**item,"name":"Extra","weight":"20,00"}).json()
    path,payload=distribute(api,b,[20]*5)
    apply(api,path,payload)
    assert science(api)["students"][0]["status"]=="Incompleta"
    login(api,"admin")
    assert not api.get(url(b)).json()["available"]
    login(api)
    path,payload=distribute(api,b,[25]*4,[act["id"]])
    assert api.post(path+"/preview",json=payload).status_code==409
    path,payload=distribute(api,b,[25]*4,[extra["id"]])
    token=api.post(path+"/preview",json=payload).json()["review"]
    assert api.post(path+"/confirm",json=dict(**payload,review=token)).status_code==409
    apply(api,path,payload)
    assert science(api)["scores"]==before["scores"]
    assert len(science(api)["activities"])==4


def test_directory(api):
    login(api)
    assert api.get("students").status_code==403
    login(api,"admin")
    execute("""insert into student(org,first_name,last_name)
               select id,'Sin','Matrícula' from institution where code='CEDROS'""")
    execute("update enrollment set active=false where id=(select id from enrollment limit 1)")
    execute("""with org as (insert into institution(code,name) values('OTRA','Otra') returning id)
               insert into student(org,first_name,last_name) select id,'Persona','Ajena' from org""")
    data=api.get("students").json()
    assert len(data["rooms"])==3
    people=data["students"]
    assert len(people)==len({s["id"] for s in people})==25
    assert {s["status"] for s in people}=={"Matriculado","Matrícula inactiva","Sin matrícula"}
    assert not any(s["last_name"]=="Ajena" for s in people)


def test_rename_collision_and_identity(api,monkeypatch):
    c=app.dependency_overrides[db]()
    login(api)
    teacher=api.get("auth/me").json()
    device={"device":str(uuid4())}
    key=api.get("auth/device-key",params=device).json()
    execute("""update account set login='mariana',name='Mariana Ruiz' where login='docente'""")
    execute("""update account set login='laura',name='Laura Díaz' where login='admin'""")
    execute("""with org as (insert into institution(code,name) values('OTRA','Otra') returning id)
               insert into account(org,login,name,role,password_hash)
               select id,'laura','Otra','admin','x' from org""")
    with c.begin_nested() as savepoint:
        execute("""insert into account(org,login,name,role,password_hash)
                   select id,'docente','Otro','teacher','x' from institution where code='CEDROS'""")
        with pytest.raises(ValueError,match="colisión"):
            rename(c)
        assert execute("select count(*) from account where login='admin'").scalar_one()==0
        savepoint.rollback()
    assert rename(c)==2 and rename(c)==0
    assert api.get("auth/me").json()==teacher
    assert api.get("auth/device-key",params=device).json()==key
    assert execute("select login from account where name='Otra'").scalar_one()=="laura"
    assert install(c)==[]
    monkeypatch.setenv("LOCAL_DEMO","0")
    with pytest.raises(ValueError):
        rename(c)

def test_science_after_rename(api, monkeypatch):
    from app import seed
    c = app.dependency_overrides[db]()
    # Aislar otra semilla anterior a FB-008 dentro de la transacción reversible.
    execute("update institution set code='ORIGINAL' where code='CEDROS'")
    monkeypatch.setattr(seed, "install", lambda connection: None)
    seed.seed(c)
    assert not execute("select 1 from institution where code='CEDROS'").first()
    # 4A evita sembrar bases no vacías. Solo esta transacción construye la segunda muestra.
    original_sql = seed.sql
    def fixture_sql(conn, query, **params):
        if query == "select id from institution limit 1":
            query = "select id from institution where false"
        return original_sql(conn, query, **params)
    monkeypatch.setattr(seed, "sql", fixture_sql)
    seed.seed(c)
    execute("""update account set login='mariana',name='Mariana Ruiz'
               where role='teacher' and org=(select id from institution where code='CEDROS')""")
    execute("""update account set login='laura',name='Laura Díaz'
               where role='admin' and org=(select id from institution where code='CEDROS')""")
    assert rename(c)==2
    assert install(c)==["7A","7B","8A"] and install(c)==[]
    assert len([b for b in login(api) if b["subject"]=="Ciencias"])==3

def test_revision_and_scale(api):
    b = science(api)
    execute("update school_year set pass=4 where year=2026")
    student = b["students"][0]["id"]
    execute("""update score set value=3.5 where enrollment=:e and book=:b""",e=student,b=b["id"])
    execute("""insert into score(book,room,activity,enrollment,value)
               select book,:r,id,:e,3.5 from activity where book=:b on conflict do nothing""",
            b=b["id"],r=b["room"],e=student)
    path, proposal = distribute(api,b,[25,25,25,25])
    preview = api.post(path+"/preview",json=proposal).json()
    assert preview["students"][0]["after"]=="Reprobada"
    assert api.put(path+"/draft",json=proposal).status_code==200
    assert api.post(path+"/confirm",json=dict(**proposal,review=preview["review"])).status_code==409
    assert science(api)["activities"]==b["activities"]


def test_duplicate_activity(api):
    b = science(api)
    assert api.post("activities",json=dict(book=b["id"],name=" taller ",goal="Logro",
                                           weight=10)).status_code==409


def test_progressive_reports_and_scores(api):
    b = science(api)
    fill(b["room"])
    before = science(api)
    path, payload = distribute(api, b, [10, 20, 20, 30])
    preview = api.post(path+"/preview", json=payload).json()
    assert all(x["old"] is not None and x["new"] is None and x["delta"] is None
               for x in preview["students"])
    assert science(api)["students"] == before["students"]
    apply(api, path, payload)
    partial = science(api)
    assert all(s["total"] is None and not s["complete"] and s["status"]=="Configuración parcial"
               for s in partial["students"])
    login(api, "admin")
    base = url(b)
    data = api.get(base).json()
    assert not data["available"] and not data["batch_allowed"]
    assert any("Ciencias" in block and "porcentajes" in block for block in data["blocks"])
    for student in data["students"]:
        item, = student["pending"]
        assert item["done"] == 4 and not item["configured"]
    single = base+"/students/"+data["students"][0]["id"]+"/pdf"
    for endpoint in (single, single+"?preview=true", base+"/batch/pdf", base+"/batch/zip"):
        r = api.post(endpoint, json={"revision":data["revision"]})
        assert r.status_code==409 and "Ciencias" in r.json()["detail"]
    login(api)
    path, payload = distribute(api, b, [20, 25, 25, 30])
    review = apply(api, path, payload)
    assert all(x["old"] is None and x["delta"] is None for x in review["students"])
    after = science(api)
    assert after["students"] == before["students"]
    assert sorted(after["scores"],key=lambda x:x["id"]) == sorted(before["scores"],key=lambda x:x["id"])
    login(api,"admin")
    assert api.get(base).json()["batch_allowed"]


def test_progressive_limits(api):
    b = next(x for x in login(api) if not x["activities"])
    def add(name, amount):
        return api.post("activities",json=dict(book=b["id"], name=name, goal="Prueba",weight=amount))
    for value in ("0","-1","0.001","100.01","115"):
        assert add("Inválida",value).status_code == 422
    a = add("Primera","0,01").json()
    assert not next(x for x in login(api) if x["id"]==b["id"])["activities"]
    path,payload = distribute(api,b,["0.01"])
    apply(api,path,payload)
    add("Segunda",100)
    for amounts in ([100,"0.01"],[80,35],["0.001",20],[-1,20],[0,20],[None,10]):
        path,payload = distribute(api,b,amounts)
        assert api.post(path+"/preview",json=payload).status_code==422
        assert api.post(path+"/confirm",json=dict(**payload,review="x")).status_code==422
    saved = next(x for x in login(api) if x["id"]==b["id"])
    assert [x["id"] for x in saved["activities"]] == [a["id"]]
    for amounts in ([20,15],[50,"49.99"],["99.99","0.01"]):
        path,payload = distribute(api,b,amounts)
        apply(api,path,payload)
        result = next(x for x in login(api) if x["id"]==b["id"])
        assert result["students"][0]["status"] == ("Sin notas" if amounts[0]=="99.99" else "Configuración parcial")



def test_partial_sync_revalidates_activity_and_cutoff(api):
    b = next(x for x in login(api) if not x["activities"] and x["students"])
    a = api.post("activities", json=dict(book=b["id"], name="Taller", goal="Prueba", weight=10)).json()
    item = dict(book=b["id"], activity=a["id"], enrollment=b["students"][0]["id"],
                value="4.00", version=0, operation=str(uuid4()))
    assert api.post("sync", json=[item]).json()[0]["status"] == 404
    apply(api, *distribute(api, b, [10]))
    result = api.post("sync", json=[item]).json()
    assert result[0]["score"]["version"] == 1
    assert api.post("sync", json=[item]).json() == result
    execute("update period set cutoff=now()-interval '1 hour'")
    late = dict(item, operation=str(uuid4()), version=1, value="3.00")
    assert api.post("sync", json=[late]).json()[0]["status"] == 403
    assert execute("select count(*) from score where activity=:a and value=4 and version=1",
                   a=a["id"]).scalar_one() == 1
