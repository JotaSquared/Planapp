"""Regresión 4A en el entorno sintético preparado con witness.py."""
import os
import secrets
from datetime import datetime
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import db, engine, sql
from app import platform_admin as platform
from app.auth import fingerprint

pytestmark = pytest.mark.skipif(os.getenv("ISOLATED_4A") != "TESTIGO", reason="Solo demo aislada 4A")
CAT = "global/institutions"


def client():
    return TestClient(app, base_url="https://testserver/api/v1/", headers={"X-Planapp":"1"})


def op(**kw):
    return dict(operation=str(uuid4()), password=os.environ["ROOT_PASSWORD"], **kw)


def institution(**kw):
    return op(**(dict(name="Escuela Ñandú", kind="test", minimum="0", maximum="5.00",
        basic="3,00", high=4, superior="4.5", login="admin", given_names="Sol", surnames="Prueba") | kw))


@pytest.fixture
def env():
    with engine.connect() as c, client() as root:
        trx = c.begin()
        assert sql(c, "select count(*) from institution where code='TESTIGO'").scalar() == 1
        def connection():
            with c.begin_nested():
                yield c
        app.dependency_overrides[db] = connection
        try:
            assert root.post("global/login", json=dict(email="root@example.test", password=os.environ["ROOT_PASSWORD"])).status_code == 200
            yield root, c
        finally:
            app.dependency_overrides.clear()
            trx.rollback()


def signin(api, code="TESTIGO", login="admin", password=None):
    return api.post("auth/login", json=dict(code=code, login=login, password=password or os.environ["WITNESS_PASSWORD"]))


def create(root, **kw):
    r = root.post(CAT, json=institution(**kw))
    assert r.status_code == 201
    return r.json()


def test_scopes(env):
    root, c = env
    assert root.get(CAT).status_code == 200
    for path in ("auth/me","dashboard","students","scores","activities",f"reports/{uuid4()}/2026/1",
                 f"gradebooks/{uuid4()}", "auth/device-key"):
        assert root.get(path).status_code == 403
    for role in ("teacher","admin"):
        api = client()
        assert signin(api, login=role).status_code == 200
        assert api.get(CAT).status_code == api.post(CAT,json=institution()).status_code == 403
    assert root.post("global/logout").status_code == 200
    assert root.get(CAT).status_code == 401


def test_lockout(env):
    root, c = env
    for i in range(6):
        res = root.post("global/login", json=dict(email="root@example.test", password=secrets.token_hex()))
        assert res.status_code == (401 if i<4 else 429)
    data = institution()
    data["password"] = secrets.token_hex(80)
    r = root.post(CAT, json=data)
    assert r.status_code == 422 and data["password"] not in r.text


def test_recovery(env, monkeypatch):
    root, c = env
    monkeypatch.delenv("SMTP_HOST", raising=False)
    assert root.post("global/recovery", json=dict(email="root@example.test")).status_code == 503
    body = dict(token=secrets.token_hex(), password=secrets.token_hex())
    sql(c, "update global_account set recovery_hash=:t,recovery_until=now()+interval '15 minutes'", t=fingerprint(body["token"]))
    assert root.post("global/recovery/finish",json=body).status_code == 200
    assert root.post("global/recovery/finish",json=body).status_code == 400
    assert root.get(CAT).status_code == 401


def test_gmail_implicit_tls(env, monkeypatch):
    import ssl
    from unittest.mock import patch
    from app.config import validate_mail
    root, _ = env
    sender = "sender@example.test"
    password = secrets.token_hex(16)
    with monkeypatch.context() as m:
        m.setenv("APP_ENV", "cloud")
        m.setenv("LOCAL_DEMO", "0")
        m.setenv("SMTP_HOST", "smtp.gmail.com")
        m.setenv("SMTP_USER", sender)
        m.setenv("SMTP_PASSWORD", password)
        m.setenv("PUBLIC_ORIGIN", "https://example.test")
        validate_mail()
        with patch.object(platform.smtplib, "SMTP_SSL") as connect:
            assert root.post("global/recovery", json={"email":"root@example.test"}).status_code == 200
            assert connect.call_args.args == ("smtp.gmail.com", 465)
            context = connect.call_args.kwargs["context"]
            assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
            smtp = connect.return_value.__enter__.return_value
            smtp.login.assert_called_once_with(sender, password)
            mail = smtp.send_message.call_args.args[0]
            assert mail["From"] == sender and mail["To"] == "root@example.test"
            assert "https://example.test/superadmin#recovery=" in mail.get_content()


@pytest.mark.parametrize("login", ["admin", "teacher"])
def test_individual_logout(env, login):
    a, b, copy = client(), client(), client()
    for session in (a, b):
        assert signin(session, login=login).status_code == 200
    copy.cookies.update(a.cookies)
    assert copy.get("auth/me").status_code == 200
    assert a.post("auth/logout").status_code == 200
    assert copy.get("auth/me").status_code == 401
    assert copy.get("dashboard").status_code == 401
    assert copy.post("sync", json=[]).status_code == 401
    assert copy.post("auth/logout").status_code == 200
    assert b.get("auth/me").status_code == 200
    assert signin(a, login=login).status_code == 200
    assert a.get("auth/me").status_code == 200


def test_logout_activation(env):
    school = create(env[0])
    a, copy = client(), client()
    assert signin(a, school["code"], password=school["temporary"]).json()["activation"]
    copy.cookies.update(a.cookies)
    assert a.post("auth/logout").status_code == 200
    assert copy.post("auth/activate", json={"password": secrets.token_hex()}).status_code == 401


def test_creation(env):
    root, c = env
    data = institution()
    a = root.post(CAT, json=data).json()
    assert root.post(CAT, json=data).status_code == 409
    check = root.get("global/operations/"+data["operation"])
    assert check.json()["confirmed"]["org"] == a["org"]
    b = create(root, maximum=10, basic=6, high=7, superior=9)
    assert a["org"] != b["org"] and a["code"] != b["code"]
    other = client()
    signin(other)
    book = other.get("dashboard").json()["books"][0]
    for school, threshold in ((a,3),(b,6)):
        org = school["org"]
        assert sql(c, """select y.pass from school_year y join period p on p.yr=y.id
                   where org=:o and cutoff>now()""", o=org).scalar_one()==threshold
        assert sql(c,"select role from account where org=:o",o=org).scalar_one()=="admin"
        for table in ("subject","student","assignment","enrollment"):
            assert not sql(c,f"select 1 from {table} where org=:o",o=org).first()
        secret = school["temporary"]
        assert len(secret)==16 and all(secret not in r.text for r in (root.get(CAT),root.get(CAT+"/"+org),check))
        assert secret not in str(sql(c,"select * from global_event").all())
        api = client()
        assert signin(api,school["code"],password=secret).json()=={"activation":True}
        assert api.get("dashboard").status_code==403
        assert api.post("auth/activate",json=dict(password="12345678")).status_code==422
        new = secrets.token_urlsafe(16)+" con espacio"
        assert api.post("auth/activate",json=dict(password=new)).status_code==200
        assert signin(api,school["code"],password=secret).status_code==401
        assert signin(api,school["code"],password=new).status_code==200
        dash = api.get("dashboard").json()
        assert dash["user"]["org"]==org and dash["rooms"]==dash["books"]==[]
        assert api.get("students").json()["students"]==[]
        assert api.get("gradebooks/"+book["id"]).status_code==404
        assert api.get(f"reports/{book['room']}/{book['year']}/1").status_code in (403,404)
        assert api.get(CAT).status_code==403
    prod = create(root,kind="production")
    assert not sql(c,"select 1 from school_year where org=:o",o=prod["org"]).first()


def test_admin(env):
    root, c = env
    a = create(root)
    base = CAT+"/"+a["org"]
    first = root.get(base).json()["accounts"][0]["id"]
    path = base+"/admins/"+first
    assert root.post(path+"/disable",json=op()).status_code==409
    person = op(given_names="Luz",surnames="Test",login="otro")
    assert root.post(base+"/admins",json=person).status_code==201
    assert root.post(base+"/admins",json={**person,**op()}).status_code==409
    assert root.post(path+"/disable",json=op()).status_code==200
    api = client()
    assert signin(api,a["code"],password=a["temporary"]).status_code==401
    assert root.post(path+"/enable",json=op()).status_code==200
    assert signin(api,a["code"],password=a["temporary"]).status_code==200
    new = root.post(path+"/reset",json=op()).json()
    assert api.post("auth/activate",json=dict(password=secrets.token_hex())).status_code==401
    assert signin(api,a["code"],password=a["temporary"]).status_code==401
    assert signin(api,a["code"],password=new["temporary"]).status_code==200
    sql(c,"update account_access set temporary_until=now()-interval '1 second' where id=:i",i=first)
    assert signin(api,a["code"],password=new["temporary"]).status_code==401
    foreign = create(root)
    assert root.post(CAT+"/"+foreign["org"]+"/admins/"+first+"/reset",json=op()).status_code==404


def test_atomic(env,monkeypatch):
    root,c = env
    before = root.get(CAT).json()
    for kw in [dict(high=3),dict(minimum="0.001"),dict(superior=6),dict(logo="data:image/png;base64,AA==")]:
        assert root.post(CAT,json=institution(**kw)).status_code==422
    def fail(*args):
        from fastapi import HTTPException
        raise HTTPException(409)
    monkeypatch.setattr(platform,"record",fail)
    assert root.post(CAT,json=institution()).status_code==409
    assert root.get(CAT).json()==before


def test_calendar():
    for stamp,year in [("2027-01-01T04:59:59+00:00",2026),("2027-01-01T05:00:00+00:00",2027),
                       ("2026-12-29T12:00:00+00:00",2026)]:
        actual,end = platform.calendar(datetime.fromisoformat(stamp))
        assert actual==year and end>datetime.fromisoformat("2027-01-03T05:00:00+00:00")


def test_academic_regression(env):
    teacher = client()
    signin(teacher,login="teacher")
    b = teacher.get("dashboard").json()["books"][0]
    path = "gradebooks/"+b["id"]+"/weights"
    config = teacher.get(path).json()
    payload = dict(revision=config["revision"],weights={a["id"]:50 for a in config["activities"]})
    preview = teacher.post(path+"/preview",json=payload).json()
    assert teacher.post(path+"/confirm",json=dict(**payload,review=preview["review"])).status_code==200
    assert teacher.get("dashboard").json()["books"][0]["students"][0]["total"]==float(preview["students"][0]["new"])
    admin = client()
    signin(admin)
    path = f"reports/{b['room']}/{b['year']}/{b['number']}"
    report = admin.get(path).json()
    for kind,magic in (("pdf",b"%PDF"),("zip",b"PK")):
        assert admin.post(path+"/batch/"+kind,json=dict(revision=report["revision"])).content.startswith(magic)

def test_duplicate_code_and_reauthentication(env, monkeypatch):
    root, c = env
    body = institution()
    body["password"] = secrets.token_hex()
    assert root.post(CAT, json=body).status_code == 422
    values = iter([100, 100, 101])
    monkeypatch.setattr(platform.secrets, "randbelow", lambda limit: next(values))
    first = create(root,name="Árbol")
    second = create(root,name="Árbol")
    assert first["code"]=="ARBOL1100" and second["code"]=="ARBOL1101"


def test_single_activation_and_session_revocation(env):
    root,c = env
    school = create(root)
    a,b = client(),client()
    for api in (a,b):
        assert signin(api,school["code"],password=school["temporary"]).json()=={"activation":True}
    body = dict(password=secrets.token_urlsafe())
    assert a.post("auth/activate",json=body).status_code == 401
    assert b.post("auth/activate",json=body).status_code == 200
    assert b.get("dashboard").status_code == 200
    base = CAT+"/"+school["org"]
    target = root.get(base).json()["accounts"][0]["id"]
    assert root.post(base+"/admins/"+target+"/reset",json=op()).status_code == 200
    assert b.get("dashboard").status_code == 401


def test_ids_and_sync(env):
    root,c = env
    school = create(root)
    admin,teacher = client(),client()
    signin(teacher,login="teacher")
    book = teacher.get("dashboard").json()["books"][0]
    signin(admin, school["code"], password=school["temporary"])
    assert admin.post("auth/activate",json=dict(password=secrets.token_hex())).status_code==200
    cell = book["scores"][0]
    for path in ("scores/"+cell["id"],"activities/"+cell["activity"],
                 "scores?book_id="+book["id"], "activities?book_id="+book["id"],
                 "gradebooks/"+book["id"]+"/weights"):
        assert admin.get(path).status_code==404
    update = dict(book=book["id"],activity=cell["activity"],enrollment=cell["enrollment"],
                  version=cell["version"],value=4,operation=str(uuid4()))
    assert root.post("sync",json=[update]).status_code==403
    assert admin.post("sync",json=[update]).json()[0]["status"]==404
    result = teacher.post("sync",json=[update]).json()
    assert result[0]["score"]["value"]=="4.00"
    assert teacher.post("sync",json=[update]).json()==result
    assert teacher.post("sync",json=[dict(update,value=5,operation=str(uuid4()))]).json()[0]["status"]==409
