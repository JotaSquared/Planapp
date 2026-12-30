from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, ConfigDict, field_validator
import re
from .db import db, one, rows, sql, audit
from .auth import current

router = APIRouter()
BOOK = """select b.id,b.room,b.revision,y.year,y.minimum,y.maximum,y.pass,p.number,p.cutoff,
p.cutoff>clock_timestamp() editable,s.name subject,r.label,pc.teacher,coalesce(u.name,'Sin docente') teacher_name
from book b join assignment a on b.assignment=a.id join subject s on a.subject=s.id join classroom r on b.room=r.id
join period p on p.id=b.period join school_year y on y.id=b.yr join period_courses pc on pc.id=a.id and pc.period=p.id
left join account u on u.id=pc.teacher and u.org=a.org
where a.org=:org and (:admin or (a.teacher=:actor and pc.teacher=:actor and u.active and u.role='teacher'))"""


def scope(u):
    return dict(org=u["org"], actor=u["id"], admin=u["role"] == "admin")


def book(c, u, id, write=False):
    b = one(
        c,
        (BOOK.replace("left join account", "join account") if write else BOOK) + " and b.id=:id" + (" for update of b,p,a for share of y,u" if write else ""),
        id=id,
        **scope(u),
    )
    if write and (u["role"] != "teacher" or not b["editable"] or not sql(
        c, "select cutoff>clock_timestamp() from period where id=(select period from book where id=:id)", id=id
    ).scalar_one()):
        raise HTTPException(403, "Edición bloqueada")
    return b


def result(weights, values, threshold):
    if not confirmed(weights):
        return None, "Configuración parcial" if weights else "Sin configurar"
    recorded = [k for k in weights if values.get(k) is not None]
    if not recorded:
        return None, "Sin notas"
    total = (sum(Decimal(values[k]) * weights[k] for k in recorded) / 100).quantize(
        Decimal(".01"), rounding=ROUND_HALF_UP
    )
    return total, (
        "Incompleta"
        if len(recorded) < len(weights)
        else "Aprobada"
        if total >= threshold
        else "Reprobada"
    )


def confirmed(weights):
    return sum(weights.values()) == 100 and all(w > 0 for w in weights.values())


def registered(weights, values, scale):
    return sum(values.get(k) is not None and scale["minimum"] <= values[k] <= scale["maximum"]
               for k in weights)


def hydrate(c, b, drafts=True):
    acts = rows(
        c,
        "select * from activity where book=:id and (:d or not draft) order by position",
        id=b["id"],
        d=drafts,
    )
    roster = rows(
        c,
        "select e.id,s.last_name,s.first_name from period_roster e join student s on e.student=s.id and e.org=s.org join book b on b.id=:book and e.period=b.period where e.room=:r and e.active order by last_name,first_name",
        r=b["room"], book=b["id"],
    )
    cells = rows(
        c,
        "select sc.* from score sc join period_roster e on sc.enrollment=e.id join book b on b.id=sc.book and b.period=e.period where sc.book=:id and e.active",
        id=b["id"],
    )
    weights = {a["id"]: a["weight"] for a in acts if not a["draft"]}
    configured = confirmed(weights)
    scores = {}
    for cell in cells:
        scores.setdefault(cell["enrollment"], {})[cell["activity"]] = cell["value"]
    for student in roster:
        values = scores.get(student["id"], {})
        student["total"], student["status"] = result(weights, values, b["pass"])
        student["complete"] = configured and registered(weights, values, b) == len(weights)
    return dict(**b, activities=acts, students=roster, scores=cells)


@router.get("/dashboard")
def dashboard(u=Depends(current), c=Depends(db)):
    """Devuelve user y books con complete por matrícula en cada planilla. Solo administración recibe rooms por salón, año, periodo y asignatura, con matrículas activas (students) y planilla (book) opcional."""
    books = rows(
        c,
        BOOK
        + " order by y.year desc,p.number desc,translate(s.name,'ÁÉÍÓÚ','AEIOU'),r.label",
        **scope(u),
    )
    data = dict(user=u, books=[hydrate(c, b, False) for b in books])
    if u["role"] == "admin":
        # Partir del salón conserva vacantes de configuración y planillas faltantes.
        data["counts"] = one(c, """select
          (select count(*) from account where org=:org and role='teacher' and active) teachers,
          (select count(*) from student where org=:org) students,
          (select count(*) from subject s left join subject_info m on m.subject=s.id
             where s.org=:org and coalesce(m.active,true)) subjects,
          (select count(*) from classroom where yr=y.id) classrooms,
          (select count(*) from assignment where yr=y.id and teacher is null) vacancies
          from (select (select id from school_year where org=:org and year<=extract(year from now() at time zone 'America/Bogota')
             order by year desc limit 1) id) y""", org=u["org"])
        data["rooms"] = rows(
            c,
            """select r.id room,r.label,y.year,p.number,s.id subject_id,s.name subject,
                      t.name teacher_name,b.id book,
                      (select count(*) from period_roster e
                       where e.period=p.id and e.org=y.org and e.room=r.id and e.active) students
               from school_year y join classroom r on r.yr=y.id
               join period p on p.yr=y.id
               left join room_info ri on ri.room=r.id
               left join period_courses a on a.period=p.id and a.room=r.id and a.org=y.org
               left join subject s on s.id=a.subject and s.org=y.org
               left join account t on t.id=a.teacher and t.org=y.org
               left join book b on b.assignment=a.id and b.period=p.id
               where y.org=:org and (ri.opened is null or ri.opened<p.cutoff)
               order by y.year desc,p.number desc,r.label,s.name""",
            org=u["org"],
        )
    return data


@router.get("/students")
def directory(u=Depends(current), c=Depends(db)):
    """Directorio institucional por año, independiente de planillas y periodos."""
    if u["role"] != "admin":
        raise HTTPException(403, "Solo administración puede consultar el directorio.")
    rooms = rows(c, """select y.year,r.id,r.label from school_year y
        left join classroom r on r.yr=y.id where y.org=:org order by y.year desc,r.label""", org=u["org"])
    students = rows(c, """select s.id,s.first_name,s.last_name,y.year,e.room,d.document,
        case when e.active then 'Matriculado' when e.id is null then 'Sin matrícula'
             else 'Matrícula inactiva' end status
        from student s join school_year y on y.org=s.org
        left join identification d on d.student=s.id and d.org=s.org
        left join lateral (select id,active,room from enrollment
            where org=s.org and student=s.id and yr=y.id
            order by active desc nulls last,id limit 1) e on true
        where s.org=:org""", org=u["org"])
    return dict(rooms=rooms, students=students)


@router.get("/gradebooks/{id}")
def get_book(id: UUID, u=Depends(current), c=Depends(db)):
    return hydrate(c, book(c, u, id))


def decimal_weight(value):
    text = str(value).strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", text) or not 0 < Decimal(text) <= 100:
        raise ValueError("Usa un porcentaje positivo de hasta 100 con máximo dos decimales.")
    return Decimal(text)


class Activity(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    book: UUID
    name: str = Field(min_length=1, max_length=100)
    weight: Decimal = Field(gt=0, le=100, decimal_places=2)
    goal: str = Field(min_length=1, max_length=1000)
    revision: int | None = None

    _weight = field_validator("weight", mode="before")(decimal_weight)


def touch(c, id, revision):
    if not sql(c, """update book set revision=revision+1 where id=:id
                      and revision=coalesce(:rev,revision) returning id""", id=id, rev=revision).first():
        raise HTTPException(409, "La configuración cambió. Vuelve a abrir el editor.")


@router.get("/activities")
def activities(book_id: UUID, u=Depends(current), c=Depends(db)):
    book(c, u, book_id)
    return rows(c, "select * from activity where book=:b order by position", b=book_id)


def lookup(c, u, id, table, write=False):
    row = one(c, f"select * from {table} where id=:id", id=id)
    book(c, u, row["book"], write)
    if write:
        row = one(c, f"select * from {table} where id=:id", id=id)
    return row


@router.get("/activities/{id}")
def activity(id: UUID, u=Depends(current), c=Depends(db)):
    return lookup(c, u, id, "activity")


@router.post("/activities", status_code=201)
def add(a: Activity, u=Depends(current), c=Depends(db)):
    book(c, u, a.book, True)
    touch(c, a.book, a.revision)
    row = one(
        c,
        "insert into activity(book,name,weight,goal) values(:book,:name,:weight,:goal) returning *",
        **a.model_dump(),
    )
    audit(c, u, "activity.create", org=u["org"], book=a.book, after=row)
    return row


@router.patch("/activities/{id}")
def edit(id: UUID, a: Activity, u=Depends(current), c=Depends(db)):
    old = lookup(c, u, id, "activity", True)
    if old["book"] != a.book or (not old["draft"] and a.weight != old["weight"]):
        raise HTTPException(409, "Requiere revisión global de pesos")
    touch(c, a.book, a.revision)
    row = one(
        c,
        "update activity set name=:name,weight=:weight,goal=:goal where id=:id returning *",
        id=id,
        **a.model_dump(),
    )
    audit(c, u, "activity.update", org=u["org"], book=a.book, before=old, after=row)
    return row


@router.delete("/activities/{id}", status_code=204)
def remove(id: UUID, revision: int | None = None, u=Depends(current), c=Depends(db)):
    old = lookup(c, u, id, "activity", True)
    if not old["draft"]:
        raise HTTPException(
            409, "Actividad confirmada. Se debe conservar la ponderación y sus notas."
        )
    touch(c, old["book"], revision)
    sql(c, "delete from activity where id=:id", id=id)
    audit(c, u, "activity.delete", org=u["org"], book=old["book"], before=old)
    return Response(status_code=204)


@router.post("/gradebooks/{id}/confirm")
def confirm(id: UUID, u=Depends(current), c=Depends(db)):
    book(c, u, id, True)
    if sql(c, """select 1 from book where id=:id and (weight_draft is not null or
              exists(select 1 from activity where book=:id and not draft))""",id=id).first():
        raise HTTPException(409, "Revisa el impacto de la distribución completa.")
    total = sql(c, "select sum(weight) from activity where book=:id", id=id).scalar()
    if not total or total > 100:
        raise HTTPException(409, "La suma debe ser positiva y no superar el 100 %.")
    sql(c, "update activity set draft=false where book=:id", id=id)
    sql(c, "update book set revision=revision+1 where id=:id", id=id)
    audit(c, u, "activity.confirm", book=id, org=u["org"],
          after=rows(c, "select id,weight from activity where book=:id",id=id))
    return {"ok": True}
