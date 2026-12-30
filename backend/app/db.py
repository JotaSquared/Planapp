import json
from .config import database
from sqlalchemy import create_engine, text
from fastapi import HTTPException

url, options = database()
engine = create_engine(url, **options)


def db():
    with engine.begin() as conn:
        yield conn


def sql(c, query, **values):
    return c.execute(text(query), values)


def rows(c, query, **values):
    return [dict(x) for x in sql(c, query, **values).mappings()]


def one(c, query, **values):
    data = rows(c, query, **values)
    if not data:
        raise HTTPException(404, "Registro no disponible")
    return data[0]


def audit(c, user, event, **details):
    sql(
        c,
        "insert into audit(actor,event,details) values(:id,:event,cast(:data as jsonb))",
        id=user["id"],
        event=event,
        data=json.dumps(details, default=str),
    )
