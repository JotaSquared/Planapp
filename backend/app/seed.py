from .config import require_demo
from .db import engine, sql
from .science import install
from argon2 import PasswordHasher
from datetime import datetime, timezone, timedelta
from uuid import uuid4


def seed(c):
    require_demo()

    def add(table, **kw):
        uid = uuid4()
        sql(
            c,
            f"insert into {table}(id,{','.join(kw)}) values(:id,{','.join(':' + k for k in kw)})",
            id=uid,
            **kw,
        )
        return uid

    if sql(c, "select id from institution limit 1").first():
        return
    org = add("institution", code="CEDROS", name="Colegio Los Cedros")
    for login, name, role in [
        ("admin", "Administrador", "admin"),
        ("docente", "Docente", "teacher"),
    ]:
        teacher = add(
            "account",
            org=org,
            login=login,
            name=name,
            role=role,
            password_hash=PasswordHasher().hash("PlanappDemo!27"),
        )
    yr = add("school_year", org=org, year=2026, minimum=0, maximum=5, **{"pass": 3})
    period = add(
        "period", yr=yr, number=2, cutoff=datetime.now(timezone.utc) + timedelta(days=8)
    )
    subjects = [add("subject", org=org, name=n) for n in ["Álgebra", "Geometría"]]
    names = [
        "Arbeláez Torres,Samuel",
        "Cárdenas Rojas,Valentina",
        "Gallego López,Andrés",
        "Hernández Patiño,Mariana",
        "Mejía Guzmán,Daniel",
        "Pineda Uribe,Sofía",
        "Restrepo Salazar,Juan Esteban",
        "Suárez Ortiz,Elena",
    ]
    for r, label in enumerate(["7A", "7B", "8A"]):
        room = add("classroom", yr=yr, label=label)
        roster = []
        for i, pair in enumerate(names):
            last, first = pair.split(",")
            st = add(
                "student",
                org=org,
                last_name=last,
                first_name=names[(i + r) % 8].split(",")[1],
            )
            roster.append(add("enrollment", org=org, yr=yr, room=room, student=st))
        for j, subject in enumerate(subjects):
            a = add(
                "assignment",
                org=org,
                yr=yr,
                room=room,
                subject=subject,
                teacher=teacher,
            )
            book = add("book", yr=yr, room=room, assignment=a, period=period)
            if r == 2 and j:
                continue
            for k, title in enumerate(["Taller", "Quiz", "Proyecto", "Examen"]):
                act = add(
                    "activity",
                    book=book,
                    name=title,
                    weight=25,
                    goal="Aplicar los conceptos del periodo",
                    draft=False,
                )
                for i, en in enumerate(roster):
                    val = [
                        [4, 4.5, 5, 4.5],
                        [3.5, 4, 3.5, 4],
                        [2, 2.5, 2, 2.5],
                        [4.5, 4.5, 4.5, 5],
                        [5, 4.5, 5, 5],
                        [4, 4, None, 4.5],
                        [4.5, 4.5, 4, None],
                        [None] * 4,
                    ][i][k]
                    if val is not None and i < 8 - r - j:
                        add(
                            "score",
                            book=book,
                            room=room,
                            activity=act,
                            enrollment=en,
                            value=val,
                        )
    install(c)


if __name__ == "__main__":
    require_demo()
    with engine.begin() as c:
        seed(c)
