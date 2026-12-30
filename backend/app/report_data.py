"""Lectura central coherente de un salón y un periodo para boletines."""
from hashlib import sha256
import json
from decimal import Decimal
from unicodedata import normalize

from fastapi import HTTPException
from .books import confirmed, registered, result
from .db import one

# Una sentencia conserva la misma instantánea de PostgreSQL para todo el lote.
CONTEXT = """
select i.name school, y.year, y.minimum, y.maximum, y.pass, r.label, p.number, p.cutoff,
       p.cutoff <= statement_timestamp() past_cutoff,
       y.year > extract(year from statement_timestamp() at time zone 'America/Bogota') future_year,
       exists(select 1 from period q where q.yr=y.id and q.number<p.number
              and q.cutoff>statement_timestamp()) earlier_open,
       (select json_agg(json_build_object('id',e.id,'first',s.first_name,'last',s.last_name,
                'kind',d.kind,'document',d.document,'grade',g.name))
        from period_roster e join student s on s.id=e.student and s.org=e.org
        left join identification d on d.student=s.id and d.org=s.org
        left join grade_level g on g.id=ri.grade and g.org=s.org and g.yr=e.yr
            and ri.linked<p.cutoff
        where e.period=p.id and e.org=i.id and e.yr=y.id and e.room=r.id and e.active) roster,
       (select json_agg(json_build_object('name',s.name,'book',b.id,'teacher',coalesce(t.name,'Sin responsable'),
           'activities',(select json_agg(json_build_object(
               'id',a.id,'name',a.name,'weight',a.weight::text,'goal',a.goal) order by a.position,a.id)
               from activity a where a.book=b.id and not a.draft)))
        from period_courses x join subject s on s.id=x.subject and s.org=x.org
        left join account t on t.id=x.teacher and t.org=x.org
        left join book b on b.assignment=x.id and b.room=r.id and b.period=p.id
        where x.period=p.id and x.org=i.id and x.yr=y.id and x.room=r.id) subjects,
       (select json_agg(json_build_object('activity',a.id,'student',e.id,'value',sc.value::text))
        from book b join activity a on a.book=b.id and not a.draft
        join score sc on sc.activity=a.id and sc.book=b.id and sc.room=r.id
        join period_roster e on e.period=p.id and e.id=sc.enrollment and e.room=r.id and e.org=i.id and e.active
        where b.period=p.id and b.room=r.id and sc.value is not null) scores
from institution i join school_year y on y.org=i.id
join classroom r on r.yr=y.id join period p on p.yr=y.id
left join room_info ri on ri.room=r.id
where (ri.opened is null or ri.opened<p.cutoff) and i.id=:org and r.id=:room and y.year=:year and p.number=:period
"""


def alphabetical(text):
    return normalize("NFKD", text.casefold().replace("ñ", "n~")).encode("ascii", "ignore")


def goals(activities, values):
    return [(a["name"], a["goal"].strip()) for a in activities if values.get(a["id"]) is not None]


def consolidate(row):
    roster = row.pop("roster") or []
    subjects = sorted(row.pop("subjects") or [], key=lambda s: alphabetical(s["name"]))
    grades = {}
    for cell in row.pop("scores") or []:
        grades.setdefault(cell["student"], {})[cell["activity"]] = Decimal(cell["value"])
    blocked = []
    if row["future_year"] or row["earlier_open"]:
        phase = "Futuro"
        blocked.append("No se emiten boletines de periodos futuros.")
    elif row["past_cutoff"]:
        phase = "Corte alcanzado"
        blocked.append("No es posible verificar el cierre histórico, la matrícula del periodo y los conflictos pendientes. Definitivo bloqueado.")
    else:
        phase = "Abierto"
    if not subjects:
        blocked.append("El salón no tiene asignaturas asignadas.")
    if not roster:
        blocked.append("No hay matrículas activas en el salón.")
    for subject in subjects:
        activities = subject["activities"] = subject["activities"] or []
        weights = {a["id"]: Decimal(a["weight"]) for a in activities}
        subject["weights"] = weights
        subject["configured"] = confirmed(weights)
        if weights and not subject["configured"]:
            blocked.append(f"{subject['name']} tiene porcentajes pendientes de configurar.")

    roster.sort(key=lambda s: (alphabetical(s["last"]), alphabetical(s["first"]), s["id"]))
    for student in roster:
        errors = list(blocked)
        if not student["first"].strip() or not student["last"].strip():
            errors.append("Revisar nombres y apellidos de la matrícula.")
        values = grades.get(student["id"], {})
        if any(not row["minimum"] <= v <= row["maximum"] for v in values.values()):
            errors.append("Hay calificaciones fuera de la escala del año.")
        pending = []
        lines = []
        for subject in subjects:
            weights = subject["weights"]
            activities = subject["activities"]
            total, _ = result(weights, values, row["pass"])
            done = registered(weights, values, row)
            if not subject["configured"] or done != len(weights):
                pending.append(dict(name=subject["name"], teacher=subject["teacher"],
                                    book=subject["book"], configured=subject["configured"], done=done,
                                    activities=[dict(name=a["name"], value=values.get(a["id"]))
                                                for a in activities] if weights else []))
            lines.append(dict(name=subject["name"], goals=goals(activities, values) if weights else [],
                              records=[(k, values.get(k), w) for k, w in weights.items()],
                              grade="" if total is None else f"{total:.2f}".replace(".", ",")))
        if any(not p["activities"] or p["done"] < len(p["activities"]) for p in pending):
            errors.append("Hay notas pendientes o asignaturas sin configurar.")
        student.update(lines=lines, complete=len(subjects) - len(pending), pending=pending,
                       academic_complete=bool(subjects) and not pending, warnings=[], blocks=errors,
                       status="Requiere revisión" if errors else "Disponible")
    available = sum(not s["blocks"] for s in roster)
    missing = sum(not s["academic_complete"] for s in roster)
    status = ("Requiere revisión" if missing or not available else
              "Parcialmente disponible" if available < len(roster) else "Disponible")
    return dict(school=row["school"], label=row["label"], year=row["year"], period=row["number"],
                cutoff=row["cutoff"], phase=phase, status=status, blocks=blocked, students=roster,
                available=available, total=len(subjects), draft=True, pending_count=missing,
                batch_allowed=available > 0 and not missing,
                notices=(["Hay registros sin documento o grado."] if any(
                         not s.get("document") or not s.get("grade") for s in roster) else []) + [
                         "Director de grupo no disponible.", "Convivencia pendiente."])


def load_reports(c, user, room, year, period):
    if user["role"] != "admin":
        raise HTTPException(403, "Solo administración puede consultar boletines.")
    data = consolidate(one(c, CONTEXT, org=user["org"], room=room, year=year, period=period))
    # La confirmación de lote deja de servir si cambió el contenido o la selección.
    data["revision"] = sha256(json.dumps(data, default=str, sort_keys=True).encode()).hexdigest()
    return data
