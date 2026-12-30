"""Ampliación explícita y transaccional de la demo local de CEDROS."""
import sys
from .demo_accounts import identify

from .db import engine, rows, sql

ACTIVITIES = [
    ("Taller", 20, "Identificar las estructuras celulares y sus funciones principales."),
    ("Laboratorio", 25, "Aplicar el método científico mediante la observación y experimentación."),
    ("Exposición", 25, "Explicar las relaciones entre los seres vivos y su entorno."),
    ("Examen", 30, "Comprender los conceptos fundamentales de los ecosistemas y la biodiversidad."),
]


def install(c):
    teacher = identify(c)["teacher"]
    context = rows(c, """
        select i.id org,y.id yr,p.id period,t.id teacher,r.id room,r.label
        from institution i join school_year y on y.org=i.id and y.year=2026
        join period p on p.yr=y.id and p.number=2
        join account t on t.org=i.id and t.id=:teacher and t.role='teacher'
        join classroom r on r.yr=y.id and r.label in ('7A','7B','8A')
        where i.id=:org order by r.label""", org=teacher["org"], teacher=teacher["id"])
    if len(context) != 3:
        raise ValueError("No se reconoce la demo CEDROS 2026 P2 con docente y los tres salones.")
    org = context[0]["org"]
    existing = rows(c, "select id,name from subject where org=:org and lower(trim(name))='ciencias'", org=org)
    if existing and (len(existing) != 1 or existing[0]["name"] != "Ciencias"):
        raise ValueError("Ya existe una variante de Ciencias. Revisa la configuración.")
    subject = existing[0]["id"] if existing else sql(
        c, "insert into subject(org,name) values(:org,'Ciencias') returning id", org=org
    ).scalar_one()
    created = []
    for room in context:
        assignment = sql(c, """
            select id,teacher from assignment where room=:room and subject=:subject and org=:org
            for update""", subject=subject, **room).first()
        conflict = f"Ciencias en {room['label']} tiene una configuración incompatible."
        if assignment and assignment.teacher != room["teacher"]:
            raise ValueError(conflict)
        link = assignment.id if assignment else sql(c, """
            insert into assignment(org,yr,room,subject,teacher)
            values(:org,:yr,:room,:subject,:teacher) returning id""", subject=subject, **room).scalar_one()
        book = sql(c, "select id from book where assignment=:link and period=:period for update",
                   link=link, **room).scalar_one_or_none()
        if book:
            current = sql(c, """select name,weight,goal,draft from activity
                                where book=:book order by position,id""", book=book).all()
            if current != [(*a, False) for a in ACTIVITIES]:
                raise ValueError(conflict)
            continue
        book = sql(c, """insert into book(yr,room,assignment,period)
                         values(:yr,:room,:link,:period) returning id""", link=link, **room).scalar_one()
        for name, weight, goal in ACTIVITIES:
            sql(c, """insert into activity(book,name,weight,goal,draft)
                      values(:book,:name,:weight,:goal,false)""",
                book=book, name=name, weight=weight, goal=goal)
        created.append(room["label"])
    return created


if __name__ == "__main__":
    if sys.argv[1:] != ["--cedros-2026"]:
        sys.exit("Uso exclusivo de demo local: python -m app.science --cedros-2026")
    try:
        with engine.begin() as connection:
            added = install(connection)
    except ValueError as exc:
        sys.exit(f"{exc} No se aplicaron cambios.")
    print("Planillas nuevas de Ciencias:", ", ".join(added) or "ninguna")
