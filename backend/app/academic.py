"""Administración académica manual. El ámbito siempre procede de la sesión."""
import re
import unicodedata
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .auth import current, ph, fingerprint
from .db import db, sql, rows, one, audit
from .platform_admin import deliver, temporary

router = APIRouter(prefix="/academic", tags=["Administración académica"])


def require(ok, message):
    if not ok:
        raise HTTPException(409, message)


def normalize(value):
    return "".join(x for x in unicodedata.normalize("NFD", " ".join(value.split()).casefold())
                   if not unicodedata.combining(x))


def admin(user=Depends(current)):
    if user["role"] != "admin":
        raise HTTPException(403, "Solo administración.")
    return user


LEVELS = ("Primero", "Segundo", "Tercero", "Cuarto", "Quinto", "Sexto",
          "Séptimo", "Octavo", "Noveno", "Décimo", "Undécimo")


def levels(c, org, yr):
    grades = rows(c, "select id,name,normalized from grade_level where org=:o and yr=:y order by name",
                  o=org, y=yr)
    for g in grades:
        key = g.pop("normalized")
        g["level"] = next((i for i, name in enumerate(LEVELS, 1)
                           if key in (normalize(name), str(i), f"{i}º", f"{i}.º", f"{i}°")), None)
    return grades


ACTIVE = """exists(select from assignment t join period p on p.yr=t.yr
    where t.org=a.org and t.teacher=a.id and p.cutoff>now())"""


def year(c, org):
    return sql(c, """select y.id,y.year,exists(select from period p where p.yr=y.id
          and p.cutoff>clock_timestamp()) as available from school_year y
          where y.org=:org and y.year<=extract(year from now() at time zone 'America/Bogota')
          order by year desc limit 1""", org=org).mappings().first()


@router.get("")
def overview(c=Depends(db), u=Depends(admin)):
    org = u["org"]
    y = year(c, org)
    args = dict(org=org, yr=y.id if y else None)
    return dict(year=y and y.year, available=bool(y and y.available),
        levels=LEVELS, grades=levels(c, org, args["yr"]),
        rooms=rows(c, """select r.id,r.label,i.grade,i.capacity,count(e.id) students
            from classroom r join school_year y on y.id=r.yr
            left join room_info i on i.room=r.id
            left join enrollment e on e.room=r.id and e.active and e.org=y.org
            where y.org=:org and r.yr=:yr group by r.id,i.room order by r.label""", **args),
        teachers=rows(c, f"""select {ACTIVE} as assigned,a.id,a.name,a.login,a.active,x.given_names,x.surnames,
            d.kind,d.document from account a left join account_access x using(id)
            left join identification d on d.teacher=a.id and d.org=a.org
            where a.org=:org and role='teacher' order by a.name""", **args),
        subjects=rows(c, """select s.id,s.name,m.abbreviation,m.description,coalesce(m.active,true) active,
            array(select grade from grade_subject where subject=s.id and yr=:yr) grades
            from subject s left join subject_info m on m.subject=s.id
            where s.org=:org order by s.name""", **args),
        courses=rows(c, """select id,room,subject,teacher from assignment
            where org=:org and yr=:yr order by room,subject""", **args))


@router.get("/operations/{operation}")
def status(operation: UUID, c=Depends(db), u=Depends(admin)):
    return {"confirmed": sql(c, """select body->'academic' from receipt
        where actor=:id and operation=:op""", id=u["id"], op=operation).scalar()}


class Command(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    operation: UUID


def begin(c, u, body, calendar=True):
    # Serializa cupos, consecutivos, planes y reintentos de la misma institución.
    org = u["org"]
    one(c, "select id from institution where id=:org for update", org=org)
    require(not status(body.operation, c, u)["confirmed"], "Operación ya registrada. Actualiza la consulta.")
    y = year(c, org)
    if calendar:
        require(y and y.available, "No hay un año con periodos abiertos o futuros.")
    return y and y.id


def finish(c, u, body, event, target, **changes):
    audit(c, u, event, org=u["org"], role=u["role"], target=target,
          operation=body.operation, source="manual", **changes)
    sql(c, """insert into receipt(actor,operation,body) values(:id,:op,
       jsonb_build_object('academic',cast(:target as text)))""",
        id=u["id"], op=body.operation, target=target)
    return {"id":target}


class Room(Command):
    room: UUID | None = None
    level: int = Field(ge=1, le=11, strict=True)
    letter: str | None = Field(None, pattern="^[A-Z]{1,58}$")
    capacity: int | None = Field(None, gt=0, le=2147483647, strict=True)


def generate(c, org, yr, grade):
    # Solo da de alta los pares nuevos. No toca asignaciones ni planillas previas.
    sql(c, """with created as (
        insert into assignment(org,yr,room,subject,teacher)
        select r.org,r.yr,r.room,p.subject,null from room_info r
        join grade_subject p on p.grade=r.grade and p.org=r.org and p.yr=r.yr
        where r.org=:org and r.yr=:yr and r.grade=:grade
        on conflict(room,subject) do nothing returning id)
        insert into course_start(assignment) select id from created""", org=org, yr=yr, grade=grade)
    sql(c, """insert into book(yr,room,assignment,period)
        select a.yr,a.room,a.id,p.id from assignment a join room_info r on r.room=a.room
        join period p on p.yr=a.yr and p.cutoff>clock_timestamp()
        where a.org=:org and a.yr=:yr and r.grade=:grade
        on conflict(assignment,period) do nothing""", org=org,yr=yr,grade=grade)


@router.post("/rooms")
def create_room(body: Room, c=Depends(db), u=Depends(admin)):
    yr = begin(c,u,body)
    org = u["org"]
    name = LEVELS[body.level-1]
    matches = [g for g in levels(c, org, yr) if g["level"] == body.level]
    require(len(matches) <= 1, "Hay varios grados equivalentes. Revisa los grados antes de continuar.")
    grade = matches[0]["id"] if matches else sql(c, """insert into grade_level(org,yr,name,normalized)
        values(:o,:y,:n,:k) returning id""",o=org,y=yr,n=name,k=normalize(name)).scalar_one()
    room = body.room
    if room:
        require(not body.letter, "Conserva el código del salón anterior.")
        label = one(c, """select label from classroom where yr=:y and id=:r
            and not exists(select from room_info where room=:r)""",y=yr,r=room)["label"]
        code = re.fullmatch(r"(10|11|[1-9])[A-Z]+", label.strip().upper())
        require(not code or int(code[1]) == body.level, "El grado no coincide con el código del salón.")
        count = sql(c,"select count(*) from enrollment where room=:r and active",r=room).scalar()
        require(not body.capacity or count<=body.capacity,"La capacidad es menor que la matrícula actual.")
        # Solo el administrador vincula un salón anterior. No inferir el grado del nombre.
        sql(c, """insert into grade_subject(org,yr,grade,subject)
            select org,yr,:g,subject from assignment where room=:r and org=:o
            on conflict do nothing""",g=grade,r=room,o=org)
    else:
        require(body.letter, "Selecciona una letra disponible.")
        label = f"{body.level}{body.letter}"
        require(all(normalize(x)!=normalize(label) for x in sql(c,
            "select label from classroom where yr=:y",y=yr).scalars()),"El salón ya existe.")
        room = sql(c,"insert into classroom(yr,label) values(:y,:l) returning id",y=yr,l=label).scalar_one()
    sql(c, """insert into room_info(room,org,yr,grade,capacity,opened)
        values(:r,:o,:y,:g,:cap,case when :old then null else now() end)""",
        r=room,o=org,y=yr,g=grade,cap=body.capacity,old=bool(body.room))
    generate(c,org,yr,grade)
    return finish(c,u,body,"room.link" if body.room else "room.create",room,
                  grade=grade,year=yr,label=label,capacity=body.capacity)


class Person(Command):
    identity_checked: bool = Field(False, strict=True)
    given_names: str = Field(min_length=1,max_length=100)
    surnames: str = Field(min_length=1,max_length=100)
    kind: Literal["CC","CE","PA","PPT","OT","TI","RC"]
    document: str = Field(min_length=1,max_length=64,pattern="^[a-zA-Z0-9]+$")

    @field_validator("given_names","surnames")
    @classmethod
    def clean(cls,value):
        return " ".join(value.split())


class Teacher(Person):
    login: str = Field("",max_length=64,pattern="^[A-Za-z0-9._-]*$")
    teacher: UUID | None = None


def identify(c,org,person,body,teacher=False):
    number = body.document.upper()
    kinds = sql(c, """select kind from identification where org=:o
        and upper(trim(document))=:n and person<>:p""",o=org,n=number,p=person).scalars().all()
    require(body.kind not in kinds, "Documento ya registrado. Consulta el registro previo en el directorio.")
    require(not kinds or body.identity_checked,
            "El número figura con otro tipo de documento. Revisa la identidad antes de continuar.")
    sql(c,"""insert into identification(org,person,kind,document,teacher,student)
        values(:o,:p,:k,:n,:t,:s) on conflict(person) do update
        set kind=excluded.kind,document=excluded.document""",o=org,p=person,k=body.kind,
        n=number,t=person if teacher else None,s=None if teacher else person)


def teacher_row(c,org,teacher):
    return one(c, """select id,name,login,active from account where org=:o
        and id=:t and role='teacher' for update""",o=org,t=teacher)


@router.post("/teachers")
def save_teacher(body: Teacher, c=Depends(db), u=Depends(admin)):
    begin(c,u,body,False)
    org = u["org"]
    require(body.kind not in ("TI","RC"),"Tipo de documento docente inválido.")
    name = body.given_names+" "+body.surnames
    target = body.teacher
    if target:
        old = teacher_row(c,org,target)
        require(not body.login or old["login"]==body.login,"El usuario no se modifica.")
        sql(c,"update account set name=:n where id=:t",n=name,t=target)
    else:
        login = body.login.lower()
        if not login:
            stem = re.sub("[^a-z0-9]","",normalize(body.given_names[0]+body.surnames.split()[0]))[:55]
            require(stem, "Escribe un usuario personalizado.")
            taken = set(sql(c,"select login from account where org=:o",o=org).scalars())
            login = stem
            suffix = 2
            while login in taken:
                login = stem+str(suffix)
                suffix += 1
        pw = temporary()
        target = sql(c, """insert into account(org,name,login,role,password_hash)
            values(:o,:n,:l,'teacher',:p) on conflict do nothing returning id""",
            o=org,n=name,l=login,p=ph.hash(pw)).scalar()
        require(target,"Usuario ocupado en esta institución.")
    identify(c,org,target,body,True)
    sql(c, """insert into account_access(id,given_names,surnames) values(:t,:g,:s)
         on conflict(id) do update set given_names=excluded.given_names,surnames=excluded.surnames""",
         t=target,g=body.given_names,s=body.surnames)
    result = finish(c,u,body,"teacher.edit" if body.teacher else "teacher.create",target,
                    before=old["name"] if body.teacher else None,after=name)
    if not body.teacher:
        result.update(deliver(c,org,target,login,pw),teacher_name=name)
    return result


def fill_vacancy(c,u,course,teacher):
    reason = "Asignación inicial"
    require(sql(c, """update assignment set teacher=:t
        where id=:a and org=:o and teacher is null returning id""",
        t=teacher,a=course["id"],o=u["org"]).first(),
        "El salón ya tiene docente para esta asignatura.")
    sql(c, """insert into teaching_history(org,yr,room,assignment,actor,previous,successor,reason)
        values(:o,:y,:r,:a,:actor,:old,:new,:reason)""",o=u["org"],y=course["yr"],
        r=course["room"],a=course["id"],actor=u["id"],old=course["teacher"],new=teacher,reason=reason)
    audit(c,u,"assignment.change",org=u["org"],role=u["role"],assignment=course["id"],
          before=course["teacher"],after=teacher,reason=reason,year=course["yr"],room=course["room"])


@router.post("/teachers/{teacher}/{action}")
def manage(teacher: UUID, action: Literal["disable","enable","reset"],body: Command,
           c=Depends(db),u=Depends(admin)):
    begin(c,u,body,False)
    org = u["org"]
    row = teacher_row(c,org,teacher)
    require(row["active"]==(action!="enable"),"Verifica el estado de la cuenta.")
    if action=="disable":
        require(not sql(c, f"select {ACTIVE} from account a where a.id=:t and a.org=:o",
                        t=teacher,o=org).scalar_one(), "No puedes desactivar al docente con asignaciones activas.")
    result = finish(c,u,body,"teacher."+action,teacher)
    if action=="disable":
        sql(c,"update account set active=false where id=:t",t=teacher)
        sql(c,"""insert into account_access(id,version) values(:t,1)
            on conflict(id) do update set version=account_access.version+1""",t=teacher)
    else:
        pw = temporary()
        sql(c,"update account set active=true,password_hash=:p where id=:t",p=ph.hash(pw),t=teacher)
        result.update(deliver(c,org,teacher,row["login"],pw),teacher_name=row["name"])
        sql(c, """insert into login_attempt(identity_key,origin,success)
          values(:key,'reset',true)""",key=fingerprint(f"institution/{result['code']}/{row['login']}"))
    return result


class Student(Person):
    room: UUID


class Enrollment(Command):
    room: UUID
    student: UUID


def enroll(c,org,yr,student,room):
    dest = one(c, """select i.capacity from classroom r join room_info i on i.room=r.id and i.org=:o
        where r.yr=:y and r.id=:r for update of r""",y=yr,r=room,o=org)
    one(c,"select id from student where id=:s and org=:o for update",s=student,o=org)
    require(not sql(c, """select 1 from enrollment where student=:s and (active or yr=:y)""",
                    s=student,y=yr).first(),"El estudiante ya tiene matrícula o requiere revisión de historial.")
    require(not dest["capacity"] or sql(c,"select count(*) from enrollment where room=:r and active",
        r=room).scalar()<dest["capacity"],"No hay cupos disponibles.")
    sql(c, """with entry as (insert into enrollment(org,yr,room,student)
        values(:o,:y,:r,:s) returning id)
        insert into enrollment_start(enrollment) select id from entry""",o=org,y=yr,r=room,s=student)


@router.post("/students")
def create_student(body: Student,c=Depends(db),u=Depends(admin)):
    yr = begin(c,u,body)
    org = u["org"]
    target = sql(c, """insert into student(org,first_name,last_name) values(:o,:n,:s) returning id""",
        o=org,n=body.given_names,s=body.surnames).scalar_one()
    identify(c,org,target,body)
    enroll(c,org,yr,target,body.room)
    return finish(c,u,body,"student.create",target,year=yr,room=body.room)


@router.post("/enrollments")
def enroll_existing(body: Enrollment,c=Depends(db),u=Depends(admin)):
    yr = begin(c,u,body)
    enroll(c,u["org"],yr,body.student,body.room)
    return finish(c,u,body,"student.enroll",body.student,year=yr,room=body.room)


class Placement(Command):
    teacher: UUID | None = None
    rooms: list[UUID] = Field(default_factory=list)


class Subject(Placement):
    subject: UUID | None = None
    name: str = Field("",max_length=100)
    abbreviation: str = Field("",max_length=10)
    description: str = Field("",max_length=1000)
    grades: list[UUID] = Field(default_factory=list)


class Assignment(Placement):
    subject: UUID


class RoomTeacher(BaseModel):
    model_config = ConfigDict(extra="forbid")
    room: UUID
    teacher: UUID


class RoomAssignments(Command):
    subject: UUID
    assignments: list[RoomTeacher] = Field(min_length=1)


def active_subject(c,org,subject):
    one(c, """select s.id from subject s left join subject_info i on i.subject=s.id
        where s.org=:o and s.id=:s and coalesce(i.active,true)""",o=org,s=subject)


def assign(c,u,yr,subject,body):
    org = u["org"]
    if isinstance(body, RoomAssignments):
        pairs = [(row.room, row.teacher) for row in body.assignments]
    else:
        require(body.teacher and body.rooms, "Selecciona un docente y al menos un salón.")
        pairs = [(room, body.teacher) for room in body.rooms]
    require(len({room for room, _ in pairs}) == len(pairs), "Hay salones repetidos.")
    for teacher in sorted({teacher for _, teacher in pairs}):
        require(teacher_row(c,org,teacher)["active"], "El docente está inactivo.")
    for room, teacher in pairs:
        course = one(c, """select a.* from assignment a left join room_info i on i.room=a.room
            where a.org=:o and a.yr=:y and a.room=:r and a.subject=:s and
            (i.grade is null or exists(select from grade_subject where org=a.org and yr=a.yr and grade=i.grade and subject=a.subject))
            for update of a""",o=org,y=yr,r=room,s=subject)
        fill_vacancy(c,u,course,teacher)
    return [room for room, _ in pairs]


@router.post("/subjects")
def subject(body: Subject,c=Depends(db),u=Depends(admin)):
    yr = begin(c,u,body)
    org = u["org"]
    target = body.subject
    if target:
        active_subject(c,org,target)
        require(body.grades,"Selecciona un grado nuevo.")
    else:
        name = " ".join(body.name.split())
        abbr = body.abbreviation.upper()
        require(name and re.fullmatch("[A-Z0-9]{2,10}",abbr),"Revisa nombre y abreviatura.")
        require(all(normalize(n)!=normalize(name) for n in sql(c,
            "select name from subject where org=:o",o=org).scalars()),"La asignatura ya existe.")
        target = sql(c,"insert into subject(org,name) values(:o,:n) returning id",o=org,n=name).scalar_one()
        sql(c, """insert into subject_info(org,subject,abbreviation,description)
            values(:o,:s,:a,:d)""",o=org,s=target,a=abbr,d=body.description)
    for grade in body.grades:
        one(c,"select id from grade_level where org=:o and yr=:y and id=:g",o=org,y=yr,g=grade)
        sql(c, """insert into grade_subject(org,yr,grade,subject) values(:o,:y,:g,:s)""",
            o=org,y=yr,g=grade,s=target)
        generate(c,org,yr,grade)
    if body.teacher or body.rooms:
        for room in body.rooms:
            require(sql(c,"select grade from room_info where room=:r and org=:o",r=room,o=org).scalar()
                    in body.grades,"Salón fuera del plan seleccionado.")
        assign(c,u,yr,target,body)
    return finish(c,u,body,"subject.link" if body.subject else "subject.create",target,
                  year=yr,grades=body.grades,rooms=body.rooms)


@router.post("/assignments")
def assignment(body: Assignment | RoomAssignments,c=Depends(db),u=Depends(admin)):
    yr = begin(c,u,body)
    active_subject(c,u["org"],body.subject)
    rooms = assign(c,u,yr,body.subject,body)
    return finish(c,u,body,"assignment.save",body.subject,year=yr,rooms=rooms)
