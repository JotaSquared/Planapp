"""Solo para la base desechable de 4A. Nunca ejecuta la semilla de Planapp."""
import hashlib
import os
import sys
from uuid import uuid4
from datetime import datetime, timezone, timedelta
from app.db import sql, engine
from app.auth import ph
from app.bootstrap import initialize

TABLES = """institution account school_year period classroom subject student enrollment
assignment book activity score audit receipt""".split()


def prepare(c, code="TESTIGO", historical=False):
    if historical:
        assert os.environ.get("ISOLATED_4B") == "TESTIGO"
        assert sql(c, "select version_num from alembic_version").scalar_one() == "003"
        assert sql(c, "select code from institution").scalars().all() == ["CEDROS"]
    elif code == "TESTIGO":
        assert sql(c, "select version_num from alembic_version").scalar_one() == "002"
        assert not sql(c, "select 1 from institution").first()
    else:
        assert code == "LAB" and sql(c,"select 1 from institution where code='TESTIGO'").first()

    def add(table, **values):
        uid = uuid4()
        sql(c, f"insert into {table}(id,{','.join(values)}) values(:id,{','.join(':'+k for k in values)})",
            id=uid, **values)
        return uid

    org = add("institution", code=code, name="Instituto Horizonte" if code=="TESTIGO" else "Laboratorio Edge")
    for role in ("admin", "teacher"):
        teacher = add("account", org=org, login=role, role=role, name="Persona "+role,
                      password_hash=ph.hash(os.environ["WITNESS_PASSWORD"]))
    now = datetime.now(timezone.utc)
    yr = add("school_year", org=org, year=now.year, minimum=1, maximum=5, **{"pass":3})
    period = add("period", yr=yr, number=2 if historical else 1, cutoff=now+timedelta(days=45))
    room = add("classroom", yr=yr, label="6A")
    subject = add("subject", org=org, name="Historia")
    assignment = add("assignment", org=org, yr=yr, room=room, teacher=teacher, subject=subject)
    book = add("book", yr=yr, room=room, assignment=assignment, period=period)
    student = add("student", org=org, first_name="Eva", last_name="Ficticia")
    enrollment = add("enrollment", org=org, yr=yr, room=room, student=student)
    if historical:
        closed = add("period", yr=yr, number=1, cutoff=now-timedelta(days=10))
        previous = add("book", yr=yr, room=room, assignment=assignment, period=closed)
        activity = add("activity", book=previous, name="Inicial", goal="Historia", weight=100, draft=False)
        add("score", room=room, book=previous, enrollment=enrollment, activity=activity, value=4.5)
    for weight in (40, 60):
        activity = add("activity", book=book, name=f"Taller {weight}", goal="Comprende el periodo", weight=weight, draft=False)
        add("score", room=room, book=book, enrollment=enrollment, activity=activity, value=weight/20)
    sql(c, "insert into audit(actor,event,details) values(:id,'testigo','{}')", id=teacher)


def snapshot(c):
    digest = hashlib.sha256()
    for table in TABLES:
        data = sql(c, f"select to_jsonb(t)::text from {table} t order by 1").scalars().all()
        digest.update(str((table, data)).encode())
        print(table, len(data))
    print(digest.hexdigest())


if __name__ == "__main__":
    assert os.environ.get("ISOLATED_4A") == "TESTIGO"
    with engine.begin() as c:
        if sys.argv[1] == "prepare":
            prepare(c)
        elif sys.argv[1] == "academic":
            prepare(c, historical=True)
            prepare(c, "LAB")
            initialize(c, "root@example.test", os.environ["ROOT_PASSWORD"])
        elif sys.argv[1] == "lab":
            prepare(c, "LAB")
        elif sys.argv[1] == "bootstrap":
            assert sql(c, "select code from institution where code='TESTIGO'").first()
            print("Alta global", initialize(c, "root@example.test", os.environ["ROOT_PASSWORD"]))
        snapshot(c)
