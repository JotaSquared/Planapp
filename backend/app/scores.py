import json
from decimal import Decimal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from .db import db, one, rows, sql, audit
from .auth import current
from .books import lookup, book

router = APIRouter()


class Prior(BaseModel):
    value: Decimal = Field(decimal_places=2, max_digits=10)
    when: str = Field(max_length=40)


class Change(BaseModel):
    history: list[Prior] = Field(default_factory=list)
    when: str | None = Field(default=None, max_length=40)
    book: UUID
    activity: UUID
    enrollment: UUID
    value: Decimal = Field(decimal_places=2, max_digits=10)
    version: int = Field(ge=0)
    operation: UUID


def write(c, u, x, mode="sync", id=None):
    b = book(c, u, x.book, True)
    body = x.model_dump(mode="json")
    prior = rows(
        c,
        "select body from receipt where actor=:actor and operation=:op",
        actor=u["id"],
        op=x.operation,
    )
    if prior:
        if prior[0]["body"]["request"] != body:
            raise HTTPException(409, "Operación reutilizada")
        return prior[0]["body"]["result"]
    one(
        c,
        """select id from activity where id=:a and book=:b and not draft
           and (select sum(weight) from activity where book=:b and not draft) <= 100""",
        a=x.activity,
        b=x.book,
    )
    one(
        c,
        "select id from enrollment where id=:e and room=:r and active for share",
        e=x.enrollment,
        r=b["room"],
    )
    if mode != "delete" and not b["minimum"] <= x.value <= b["maximum"]:
        raise HTTPException(400, "Fuera de escala")
    old = rows(
        c,
        "select * from score where enrollment=:e and activity=:a",
        e=x.enrollment,
        a=x.activity,
    )
    prev = old[0] if old else dict(version=0, value=None)
    if mode == "create" and prev["value"] is not None:
        raise HTTPException(409, "Ya existe")
    if id and (prev.get("id") != id or prev["value"] is None):
        raise HTTPException(404)
    if prev["version"] != x.version:
        if mode != "sync" or prev["value"] != x.value:
            raise HTTPException(409, "Conflicto de versión")
        row = prev
    else:
        row = one(
            c,
            """insert into score(book,room,activity,enrollment,value) values(:b,:r,:a,:e,:v)
        on conflict(activity,enrollment) do update set value=excluded.value,version=score.version+1,changed=clock_timestamp() returning *""",
            b=x.book,
            r=b["room"],
            a=x.activity,
            e=x.enrollment,
            v=None if mode == "delete" else x.value,
        )
    audit(
        c,
        u,
        "score." + mode,
        before=prev,
        after=row,
        operation=x.operation,
        history=body["history"],
        client_time=x.when,
    )
    payload = json.dumps(dict(request=body, result=row), default=str)
    sql(
        c,
        "insert into receipt values(:actor,:op,cast(:payload as jsonb))",
        actor=u["id"],
        op=x.operation,
        payload=payload,
    )
    return json.loads(payload)["result"]


@router.post("/scores", status_code=201)
def create(x: Change, c=Depends(db), u=Depends(current)):
    return write(c, u, x, "create")


@router.get("/scores")
def scores(book_id: UUID, c=Depends(db), u=Depends(current)):
    book(c, u, book_id)
    return rows(c, "select * from score where book=:b and value is not null", b=book_id)


@router.get("/scores/{id}")
def score(id: UUID, c=Depends(db), u=Depends(current)):
    row = lookup(c, u, id, "score")
    if row["value"] is None:
        raise HTTPException(404)
    return row


@router.patch("/scores/{id}")
def update(id: UUID, x: Change, c=Depends(db), u=Depends(current)):
    return write(c, u, x, "update", id)


@router.delete("/scores/{id}", status_code=204)
def delete(id: UUID, version: int, operation: UUID, c=Depends(db), u=Depends(current)):
    row = score(id, c, u)
    write(
        c,
        u,
        Change(**{**row, "version": version, "operation": operation}),
        "delete",
        id,
    )
    return Response(status_code=204)


@router.post("/sync")
def sync(changes: list[Change], c=Depends(db), u=Depends(current)):
    results = []
    if not 1 <= len(changes) <= 500:
        raise HTTPException(400, "Lote de 1 a 500 cambios")
    for x in sorted(changes, key=lambda x: x.book):
        item = {"operation": x.operation}
        try:
            with c.begin_nested():
                item["score"] = write(c, u, x)
        except HTTPException as error:
            item.update(error=error.detail, status=error.status_code)
        results.append(item)
    return results
