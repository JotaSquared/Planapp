"""Revisión y confirmación indivisible de la configuración de una planilla."""
import json
from hashlib import sha256
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, field_validator

from .auth import current
from .books import book, decimal_weight, result, touch
from .db import audit, db, rows, sql

router = APIRouter(prefix="/gradebooks/{id}/weights", tags=["Ponderaciones"])


class Distribution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int
    weights: dict[UUID, Decimal | None]
    remove: list[UUID] = []

    @field_validator("weights", mode="before")
    @classmethod
    def parse_weights(cls, values):
        if not isinstance(values, dict):
            raise ValueError("Faltan los porcentajes por actividad.")
        return {k: decimal_weight(v) if v is not None else None for k, v in values.items()}


class Confirmation(Distribution):
    review: str
    confirm_removal: bool = False


def configuration(c, u, id):
    # Mismo bloqueo de planilla que las escrituras de notas y de actividades.
    b = book(c, u, id, True)
    acts = rows(c, """select a.*,exists(select 1 from score s where s.book=a.book
        and s.activity=a.id) protected from activity a where a.book=:id order by position,id""", id=id)
    return b, acts


@router.get("")
def editor(id: UUID, u=Depends(current), c=Depends(db)):
    """Actividades vigentes, borradores y distribución provisional del titular."""
    b, acts = configuration(c, u, id)
    for activity in acts:
        activity["weight"] = str(activity["weight"])
    draft = sql(c, "select weight_draft from book where id=:id", id=id).scalar_one()
    return dict(revision=b["revision"], activities=acts, draft=draft)


def validate(c, u, id, request, draft=False):
    b, acts = configuration(c, u, id)
    if b["revision"] != request.revision:
        raise HTTPException(409, "La configuración cambió. Vuelve a abrir el editor.")
    removed = set(request.remove)
    if removed.intersection(request.weights) or removed.union(request.weights) != {a["id"] for a in acts}:
        raise HTTPException(422, "Revisa todas las actividades de esta planilla.")
    if any(a["protected"] and a["id"] in removed for a in acts):
        raise HTTPException(409, "No se puede eliminar una actividad con registros.")
    if not draft:
        values = request.weights.values()
        if not request.weights or None in values or sum(values) > 100:
            raise HTTPException(422, "Asigna pesos positivos sin superar el 100 %.")
    return b, acts


@router.put("/draft")
def save(id: UUID, request: Distribution, u=Depends(current), c=Depends(db)):
    """Guarda la revisión, incluso incompleta, sin cambiar pesos oficiales."""
    validate(c, u, id, request, draft=True)
    touch(c, id, request.revision)
    payload = request.model_dump_json(exclude={"revision"})
    sql(c, "update book set weight_draft=cast(:payload as jsonb) where id=:id", id=id, payload=payload)
    audit(c, u, "weights.draft", org=u["org"], book=id, proposal=json.loads(payload))
    return {"revision": request.revision + 1}


def impact(c, b, acts, request):
    previous = {a["id"]: a["weight"] for a in acts if not a["draft"]}
    roster = rows(c, """select e.id,s.first_name,s.last_name from enrollment e
        join student s on s.org=e.org and s.id=e.student where e.room=:room and e.active
        order by s.last_name,s.first_name,e.id for share of e,s""", room=b["room"])
    cells = rows(c, """select activity,enrollment,value,version from score
        where book=:id order by enrollment,activity""", id=b["id"])
    scores = {}
    for cell in cells:
        scores.setdefault(cell["enrollment"], {})[cell["activity"]] = cell["value"]
    changed = up = down = 0
    for student in roster:
        values = scores.get(student["id"], {})
        old, before = result(previous, values, b["pass"])
        new, after = result(request.weights, values, b["pass"])
        delta = new - old if new is not None and old is not None else None
        student.update(old=str(old) if old is not None else None,
                       new=str(new) if new is not None else None, before=before, after=after,
                       delta=str(delta) if delta is not None else None)
        changed += (old, before) != (new, after)
        up += before == "Reprobada" and after == "Aprobada"
        down += before == "Aprobada" and after == "Reprobada"
    # Incluir las versiones de celda incluso si el redondeo oculta un cambio.
    state = [b["id"], b["teacher"], b["revision"], b["pass"], b["cutoff"], roster, cells,
             sorted((str(k), str(v.normalize())) for k, v in request.weights.items())]
    token = sha256(json.dumps(state, default=str).encode()).hexdigest()
    return dict(students=roster, changed=changed, up=up, down=down, review=token)


@router.post("/preview")
def preview(id: UUID, request: Distribution, u=Depends(current), c=Depends(db)):
    """Calcula los resultados anterior y propuesto, estados, diferencias y revisión."""
    b, acts = validate(c, u, id, request)
    return impact(c, b, acts, request)


@router.post("/confirm")
def apply(id: UUID, request: Confirmation, u=Depends(current), c=Depends(db)):
    """Revalida el impacto. Un cambio concurrente devuelve 409 y exige revisar otra vez."""
    b, acts = validate(c, u, id, request)
    if request.remove and not request.confirm_removal:
        raise HTTPException(409, "Confirma la eliminación de las actividades seleccionadas.")
    if impact(c, b, acts, request)["review"] != request.review:
        raise HTTPException(409, "Las notas o el grupo cambiaron. Revisa nuevamente el impacto.")
    touch(c, id, request.revision)
    for a in acts:
        if a["id"] in request.weights:
            sql(c, "update activity set weight=:weight,draft=false where book=:book and id=:id",
                weight=request.weights[a["id"]], book=id, id=a["id"])
        else:
            sql(c, "delete from activity where book=:book and id=:id", book=id, id=a["id"])
    sql(c, "update book set weight_draft=null where id=:id", id=id)
    audit(c, u, "weights.confirm", org=u["org"], role=u["role"], book=id,
          before=acts, after=request.model_dump(mode="json", include={"weights","remove"}))
    return {"revision": request.revision + 1}
