"""Boletines administrativos bajo demanda."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict

from .auth import current
from .db import db, audit
from .report_data import load_reports
from .report_pdf import generate

router = APIRouter(prefix="/reports/{room}/{year}/{period}", tags=["Boletines"])
PDF = {"content": {"application/pdf": {}}}
ZIP = {"content": {"application/zip": {}}}


def context(room: UUID, year: int, period: int, user=Depends(current), c=Depends(db)):
    return load_reports(c, user, room, year, period)


def find_student(data, enrollment):
    for student in data["students"]:
        if student["id"] == str(enrollment):
            return student
    raise HTTPException(404, "Matrícula no disponible para el salón y periodo.")


def summary(data, students):
    return {**data, "students": [{k: v for k, v in s.items() if k != "lines"} for s in students]}


@router.get("")
def availability(data=Depends(context)):
    """Disponibilidad central del salón. pending_count cuenta matrículas incompletas.

    batch_allowed exige completitud académica global. Cada matrícula incluye
    academic_complete, complete, pending (docente, planilla, configuración,
    actividades y notas), blocks y warnings. Enviar revision al generar.
    """
    return summary(data, data["students"])


@router.get("/students/{enrollment}")
def individual(enrollment: UUID, data=Depends(context)):
    """Disponibilidad de una matrícula del salón."""
    return summary(data, [find_student(data, enrollment)])


def document(c, user, room, data, selected, kind, preview=False):
    if not selected or any(s["blocks"] for s in selected):
        raise HTTPException(409, " ".join(data["blocks"]) or "Emisión bloqueada. Revisa la disponibilidad.")
    try:
        name, content = generate(data, selected, kind)
    except ValueError as exc:
        raise HTTPException(422, "Revisa la extensión de los datos del encabezado.") from exc
    action = "inline" if preview else "attachment"
    audit(c, user, "report.preview" if preview else "report.download",
          org=user["org"], role=user["role"], room=room, year=data["year"],
          period=data["period"], enrollments=[s["id"] for s in selected],
          draft=data["draft"], format=kind)
    return Response(content, media_type="application/zip" if kind == "zip" else "application/pdf",
                    headers={"Content-Disposition": f'{action}; filename="{name}"',
                             "X-Content-Type-Options": "nosniff"})


@router.post("/students/{enrollment}/pdf", response_class=Response, responses={200: PDF})
def student_pdf(room: UUID, enrollment: UUID, preview: bool = False,
                revision: str | None = None,
                data=Depends(context), user=Depends(current), c=Depends(db)):
    """Regenera el PDF individual. preview=true permite visualizar. Revisión obsoleta devuelve 409."""
    student = find_student(data, enrollment)
    if revision is not None and revision != data["revision"]:
        raise HTTPException(409, "Los datos cambiaron. Revisa la disponibilidad actualizada.")
    return document(c, user, room, data, [student], "individual", preview)


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: str
    confirm_partial: bool = False


@router.post("/batch/{kind}", response_class=Response,
             responses={200: {"content": {**PDF["content"], **ZIP["content"]}}})
def batch(room: UUID, kind: Literal["pdf", "zip"], request: Batch,
          data=Depends(context), user=Depends(current), c=Depends(db)):
    """PDF conjunto o ZIP individual. Una revisión desactualizada obliga a revisar el lote."""
    if request.revision != data["revision"]:
        raise HTTPException(409, "Los datos cambiaron. Revisa de nuevo el lote antes de descargar.")
    if not data["batch_allowed"]:
        raise HTTPException(409, " ".join(data["blocks"]) or "Emisión del salón bloqueada. Revisa la disponibilidad.")
    selected = [s for s in data["students"] if not s["blocks"]]
    if selected and len(selected) < len(data["students"]) and not request.confirm_partial:
        raise HTTPException(409, "Confirma la exclusión de los estudiantes bloqueados.")
    return document(c, user, room, data, selected, kind)
