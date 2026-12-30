"""Escenarios de 4C con el testigo de dos periodos y transacciones revertidas."""
from uuid import uuid4
from datetime import datetime
import os
import pytest
from sqlalchemy.exc import IntegrityError
from app.db import sql
from app.platform_admin import BOGOTA
from test_global import client, env, signin, create

pytestmark=pytest.mark.skipif(os.getenv("ISOLATED_4B")!="TESTIGO",reason="Solo servidor aislado de 4B")


def write(api,path,expected=200,**data):
    result=api.post("academic/"+path,json={"operation":str(uuid4()),**data})
    assert result.status_code==expected,(path,result.status_code,result.json().get("detail"))
    return result.json()


def catalog(api):
    return api.get("academic").json()


def person(number="00007"):
    return dict(given_names="José",surnames="Núñez",kind="CC",document=number)


@pytest.mark.parametrize("own,foreign", [("TESTIGO", "LAB"), ("LAB", "TESTIGO")])
def test_two_schools(env, own, foreign):
    def load(code):
        admin, teacher = client(), client()
        assert signin(admin, code).status_code == 200
        assert signin(teacher, code, "teacher").status_code == 200
        book, = [b for b in teacher.get("dashboard").json()["books"] if b["editable"]]
        return admin, teacher, book

    a, t, mine = load(own)
    b, other, theirs = load(foreign)
    x, y = catalog(a), catalog(b)
    for group in ("rooms", "teachers", "subjects"):
        assert x[group] and y[group]
        assert {r["id"] for r in x[group]}.isdisjoint(r["id"] for r in y[group])
    student, = b.get("students").json()["students"]
    assert student["id"] not in a.get("students").text
    write(a, "students", 404, room=theirs["room"], **person())
    write(a, "teachers/"+y["teachers"][0]["id"]+"/reset", 404)
    write(a, "assignments", 404, subject=y["subjects"][0]["id"],
          assignments=[dict(room=mine["room"], teacher=x["teachers"][0]["id"])])
    report = f"reports/{theirs['room']}/{theirs['year']}/{theirs['number']}"
    assert b.get(report).status_code == 200
    assert a.get(report).status_code == 404
    cell = theirs["scores"][0]
    assert a.post(report+"/students/"+cell["enrollment"]+"/pdf").status_code == 404
    for path in ("gradebooks/"+theirs["id"], "activities/"+cell["activity"],
                 "scores?book_id="+theirs["id"]):
        assert other.get(path).status_code == 200
        assert t.get(path).status_code == 404
    assert t.post("activities", json=dict(book=theirs["id"], name="Otra", weight=10,
                                           goal="Prueba")).status_code == 404
    def change(book):
        score = book["scores"][0]
        return dict(book=book["id"], activity=score["activity"], enrollment=score["enrollment"],
                    version=score["version"], value=4, operation=str(uuid4()))
    bad, good = change(theirs), change(mine)
    assert t.post("scores", json=bad).status_code == 404
    mixed = [bad, dict(change(mine), enrollment=bad["enrollment"]),
             dict(change(mine), activity=bad["activity"]), good]
    results = {r["operation"]: r for r in t.post("sync", json=mixed).json()}
    assert len(results) == len(mixed)
    for rejected in mixed[:-1]:
        assert results[rejected["operation"]]["status"] == 404
    accepted = results[good["operation"]]
    assert accepted["score"]["value"] == "4.00"
    assert t.post("sync", json=[good]).json() == [accepted]
    assert other.get("gradebooks/"+theirs["id"]).json()["scores"] == theirs["scores"]


def school():
    a=client()
    assert signin(a).status_code==200
    r=catalog(a)["rooms"][0]
    write(a,"rooms",room=r["id"],level=6,capacity=2)
    return a,r["id"],catalog(a)["grades"][0]["id"]


def test_history(env):
    a=client()
    signin(a)
    before=a.get("dashboard").json()
    old=next(b for b in before["books"] if not b["editable"])
    path=f"reports/{old['room']}/{old['year']}/"
    original=a.get(path+"1").json()
    assert a.get(path+"2").json()["batch_allowed"]
    a,r,g=school()
    write(a,"subjects",name="Inglés",abbreviation="IN",grades=[g])
    write(a,"students",room=r,**person())
    after=a.get("dashboard").json()
    assert [b for b in after["books"] if b["number"]==1]==[old]
    assert a.get(path+"1").json()==original
    current=a.get(path+"2").json()
    assert current["total"]==2 and not current["batch_allowed"]
    new,=[b for b in after["books"] if b["subject"]=="Inglés"]
    assert new["number"]==2 and new["teacher"] is None and not new["activities"] and not new["scores"]
    assert len(new["students"])==2 and all(x["total"] is None for x in new["students"])


def test_capacity_and_identity(env):
    a,room,g=school()
    write(a,"rooms",409,level=6,letter="A")
    write(a,"rooms",422,level=12,letter="A")
    write(a,"rooms",422,level=6,letter="B",capacity=0)
    write(a,"students",422,**person())
    student=write(a,"students",room=room,**person())["id"]
    write(a,"students",409,room=room,**{**person(),"given_names":"Otra"})
    assert any(s["document"]=="00007" for s in a.get("students").json()["students"])
    write(a,"enrollments",409,student=student,room=room)
    write(a,"students",409,room=room,**{**person("00008"),"given_names":"Otra"})
    assert len(a.get("students").json()["students"])==2


def test_common_plan(env):
    a,room,g=school()
    op=str(uuid4())
    s=write(a,"subjects",name="  Inglés   básico ",abbreviation="IN",operation=op,grades=[g])["id"]
    assert a.get("academic/operations/"+op).json()["confirmed"]==s
    write(a,"subjects",409,name="Otra",abbreviation="OT",operation=op)
    write(a,"subjects",409,name="ingles BASICO",abbreviation="OT")
    write(a,"subjects",409,name="Otra",abbreviation="in")
    second=write(a,"rooms",level=6,letter="B")["id"]
    new=[b for b in a.get("dashboard").json()["books"] if b["room"]==second]
    assert len(new)==2 and all(not b["teacher"] and not b["students"] for b in new)
    write(a,"rooms",level=7,letter="A")
    other=next(x["id"] for x in catalog(a)["grades"] if x["id"]!=g)
    write(a,"subjects",subject=s,grades=[other])
    assert len([x for x in catalog(a)["courses"] if x["subject"]==s])==3


def test_replacement(env):
    a,r,g=school()
    t=write(a,"teachers",**person())
    assert t["login"]=="jnunez"
    write(a,"teachers",409,login="jnunez",**person("999"))
    b=client()
    signin(b,t["code"],t["login"],t["temporary"])
    assert b.get("dashboard").status_code==403
    assert b.post("auth/activate",json=dict(password=str(uuid4()))).status_code==200
    assert not b.get("dashboard").json()["books"]
    course=catalog(a)["courses"][0]
    placement=dict(teacher=t["id"],rooms=[r],subject=course["subject"])
    write(a,"assignments",409,**placement)
    original=a.get("dashboard").json()["books"][0]
    write(a,"assignments",422,**placement,previous=course["teacher"],reason="Licencia",
          effective=str(datetime.now(BOGOTA).date()))
    write(a,"teachers/"+course["teacher"]+"/disable",409)
    assert not b.get("dashboard").json()["books"]
    assert original in a.get("dashboard").json()["books"]
    write(a,"teachers/"+t["id"]+"/disable")
    assert b.get("dashboard").status_code==401
    new=write(a,"teachers/"+t["id"]+"/enable")
    assert new["temporary"]!=t["temporary"]
    rooms=[write(a,"rooms",level=6,letter=x)["id"] for x in ("B","AA")]
    placement["rooms"]=rooms+[r]
    write(a,"assignments",409,**placement)
    placement["rooms"]=rooms
    write(a,"assignments",**placement)
    write(a,"teachers/"+t["id"]+"/disable",409)
    assert len([x for x in catalog(a)["courses"] if x["teacher"]==t["id"]])==2


def test_names_and_existing(env):
    _,c=env
    a,r,g=school()
    other=write(a,"rooms",level=10,letter="C")["id"]
    write(a,"students",room=r,**person("00ab"))
    write(a,"students",room=other,**person("0AB"))
    write(a,"students",409,room=other,**person("00AB"))
    alternate={**person("00AB"),"kind":"TI"}
    write(a,"students",409,room=other,**alternate)
    write(a,"students",room=other,identity_checked=True,**alternate)
    old=sql(c,"""insert into student(org,first_name,last_name)
        select org,'Ana','Anterior' from room_info where room=:r returning id""",r=r).scalar_one()
    with pytest.raises(IntegrityError, match="identification_document"), c.begin_nested():
        sql(c, """insert into identification(org,person,kind,document,student)
            select org,id,'CC',' 00ab ',id from student where id=:s""",s=old)
    write(a,"enrollments",student=str(old),room=other)
    assert str(sql(c,"select room from enrollment where student=:s",s=old).scalar_one())==other


def test_access_and_scope(env):
    root,c=env
    a,r,g=school()
    other=create(root)
    b=client()
    signin(b,other["code"],password=other["temporary"])
    b.post("auth/activate",json=dict(password=str(uuid4())))
    write(b,"rooms",404,room=r,level=6)
    write(b,"students",404,room=r,**person())
    write(b,"subjects",404,name="Otra",abbreviation="OT",grades=[g])
    write(b,"teachers/"+catalog(a)["teachers"][0]["id"]+"/reset",404)
    assert not catalog(b)["subjects"] and not b.get("students").json()["students"]
    t=client()
    signin(t,login="teacher")
    for actor in (root,t):
        assert actor.get("academic").status_code==403
        write(actor,"students",403,**person())
    sql(c,"update period set cutoff=now()-interval '1 hour' where yr=(select yr from classroom where id=:r)",r=r)
    write(a,"subjects",409,name="Cerrada",abbreviation="CE",grades=[g])


def test_room_assignments(env):
    a,r,g=school()
    teacher=catalog(a)["teachers"][0]["id"]
    second=write(a,"rooms",level=6,letter="B")["id"]
    other=write(a,"teachers",**person())["id"]
    s=write(a,"subjects",name="Sociales",abbreviation="SOC",grades=[g])["id"]
    item=dict(room=r,teacher=teacher)
    def assign(rows,status):
        write(a,"assignments",status,subject=s,assignments=rows)
    assign([item,item],409)
    assign([item,dict(room=second,teacher=str(uuid4()))],404)
    write(a,"teachers/"+other+"/disable")
    assign([item,dict(room=second,teacher=other)],409)
    write(a,"teachers/"+other+"/enable")
    before=[x for x in catalog(a)["courses"] if x["subject"]==s]
    assert len(before)==2 and all(not x["teacher"] for x in before)
    assign([item],200)
    vacant=dict(room=second,teacher=other)
    assign([vacant,dict(room=r,teacher=other)],409)
    assert not next(x for x in catalog(a)["courses"] if x["subject"]==s and x["room"]==second)["teacher"]
    assign([vacant],200)
    assert {x["room"]:x["teacher"] for x in catalog(a)["courses"] if x["subject"]==s}=={r:teacher,second:other}
    assign([item],409)
    sql(env[1],"update period set cutoff=now()-interval '1 hour' where yr=(select yr from classroom where id=:r)",r=r)
    assign([vacant],409)
