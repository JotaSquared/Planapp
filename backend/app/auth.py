import base64
import hmac
import os
import re
import time
from datetime import datetime, timezone, timedelta
from math import ceil
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from .config import signing_key
from .db import audit, db, rows, sql

secret = signing_key()
router = APIRouter(prefix="/auth")
ph = PasswordHasher()
dummy = ph.hash(os.urandom(24))


class Credentials(BaseModel):
    code: str = Field(max_length=128)
    login: str = Field(max_length=128)
    password: str = Field(max_length=128)


class Password(BaseModel):
    password: str = Field(min_length=8, max_length=128)


def validate_password(value):
    common = re.sub(r"[\W_]", "", value.casefold())
    if (not 8 <= len(value) <= 128 or not value.strip() or len(set(value)) == 1
            or (len(common)>=6 and (common in "12345678901234567890" or common in "09876543210987654321"))
            or re.fullmatch(r"(.{1,4})\1{1,}", value)
            or re.fullmatch(r"(password|passw0rd|contraseña|contrasena|admin|administrador|"
                            r"qwerty(uiop)?|qwertyui|qwertyuiopasdfghjkl|qwerty123|planapp(demo)?|welcome|iloveyou|letmein|abc|abc123abc|"
                            r"football|monkey|princess|tequiero|superuser|changeme|123456abc)\d*", common)):
        raise HTTPException(422, "Usa entre 8 y 128 caracteres y evita claves comunes.")


def issue(response, user, scope, ttl=604800):
    token = jwt.encode(dict(sub=str(user["id"]), scope=scope, v=user["version"], jti=str(uuid4()),
                            exp=int(time.time()) + ttl), secret, algorithm="HS256")
    response.set_cookie("session", token, max_age=ttl, httponly=True,
                        samesite="strict", secure=os.getenv("LOCAL_DEMO") != "1")


def claims(req, scope):
    try:
        data = jwt.decode(req.cookies.get("session", ""), secret, algorithms=["HS256"],
                          options={"require": ["sub", "exp"]})
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Inicia sesión")
    actual = data.get("scope", "institution")
    if actual not in ((scope,) if isinstance(scope, str) else scope):
        raise HTTPException(403, "Acceso restringido")
    # Los JWT anteriores a 006 no tenían jti. Identificar también sus copias.
    return dict(id=data["sub"], version=data.get("v", 0), expires=data["exp"],
                session=fingerprint(f"session/{actual}/{data['sub']}/{data.get('v', 0)}/"
                                    f"{data['exp']}/{data.get('jti', '')}"))


def current(req: Request, c=Depends(db)):
    users = rows(c, """select a.id,a.name,a.role,a.org,i.name school,
             coalesce(p.kind='test',i.code='CEDROS') as testing,
             p.kind as setup
        from account a join institution i on i.id=a.org
        left join account_access x on x.id=a.id
        left join institution_profile p on p.org=i.id
        where a.id=:id and active and coalesce(x.version,0)=:version
          and x.temporary_until is null
          and not exists(select 1 from revoked_session where fingerprint=:session)""",
        **claims(req, "institution"))
    if not users:
        raise HTTPException(401, "Acceso inválido")
    return users[0]


def fingerprint(value):
    return hmac.digest(secret.encode(), value.encode(), "sha256").hex()


def authenticate(c, req, identity, user, password):
    key = fingerprint(identity)
    origin = fingerprint(req.client.host if req.client else "local")
    sql(c, "select pg_advisory_xact_lock(hashtextextended(:key,0))", key=key)
    if sql(c, """select count(*) from login_attempt where origin=:origin
               and at>now()-interval '1 minute' and not success""", origin=origin).scalar() >= 60:
        return JSONResponse({"detail": "Espera un minuto para volver a intentar."}, 429)
    count, until = sql(c, """select count(*),max(blocked_until) from login_attempt
        where identity_key=:key and id>coalesce((select max(id) from login_attempt
        where identity_key=:key and success),0)""", key=key).one()
    now = datetime.now(timezone.utc)
    if until and until > now:
        return JSONResponse({"detail": f"Vuelve a intentar en {ceil((until-now).total_seconds())} s."}, 429)
    try:
        ph.verify(user["password_hash"] if user else dummy, password)
        ok = bool(user and (not user.get("temporary_until") or user["temporary_until"] > now))
    except VerifyMismatchError:
        ok = False
    count += 1
    minutes = (5 if count == 5 else 15 if count == 10 else 30) if not ok and count % 5 == 0 else 0
    sql(c, """insert into login_attempt(identity_key,origin,success,blocked_until)
        values(:key,:origin,:ok,:until)""", key=key, origin=origin, ok=ok,
        until=now + timedelta(minutes=minutes) if minutes else None)
    if minutes:
        return JSONResponse({"detail": f"Vuelve a intentar en {minutes} minutos."}, 429)
    if not ok:
        return JSONResponse({"detail": "Credenciales incorrectas"}, 401)


@router.post("/login")
def login(body: Credentials, req: Request, response: Response, c=Depends(db)):
    code, login = body.code.strip().upper(), body.login.strip().lower()
    user = sql(c, """select a.*,coalesce(x.version,0) version,x.temporary_until
        from account a join institution i on i.id=a.org left join account_access x on x.id=a.id
        where i.code=:code and login=:login and active""", code=code, login=login).mappings().first()
    error = authenticate(c, req, f"institution/{code}/{login}", user, body.password)
    if error:
        return error
    if user["temporary_until"]:
        version = sql(c, """update account_access set version=version+1
            where id=:id and version=:version and temporary_until>clock_timestamp() returning version""",
            id=user.id, version=user.version).scalar()
        if version is None:
            raise HTTPException(401, "Credenciales incorrectas")
        issue(response, dict(id=user.id,version=version), "activation", 900)
        audit(c, user, "activation_started")
        return {"activation": True}
    issue(response, user, "institution")
    audit(c, user, "login")
    return {"role": user["role"], "id": user["id"]}


@router.post("/activate")
def activate(body: Password, req: Request, response: Response, c=Depends(db)):
    validate_password(body.password)
    user = sql(c, """select a.id,a.password_hash,x.version from account a join account_access x using(id)
        where a.id=:id and active and x.version=:version and temporary_until>clock_timestamp()
        and not exists(select 1 from revoked_session where fingerprint=:session)
        for update of a,x""", **claims(req, "activation")).mappings().first()
    if not user:
        raise HTTPException(401, "Activación vencida o utilizada. Solicita otra clave temporal.")
    try:
        ph.verify(user["password_hash"], body.password)
    except VerifyMismatchError:
        pass
    else:
        raise HTTPException(422, "Elige una contraseña diferente de la temporal.")
    sql(c, "update account set password_hash=:p where id=:id", p=ph.hash(body.password), id=user.id)
    sql(c, "update account_access set temporary_until=null,version=version+1 where id=:id", id=user.id)
    audit(c, user, "activated")
    issue(response, dict(id=user.id, version=user.version+1), "institution")
    return {"id": user.id, "role":sql(c,"select role from account where id=:id",id=user.id).scalar_one()}


@router.post("/logout")
def logout(req: Request, response: Response, c=Depends(db, scope="function")):
    try:
        session = claims(req, ("institution", "activation"))
    except HTTPException as error:
        if error.status_code == 403:
            # Un cierre pendiente de Edge no debe borrar una sesión global.
            return {"ok": True}
        session = None
    if session:
        sql(c, "delete from revoked_session where expires_at <= now()")
        inserted = sql(c, """insert into revoked_session(fingerprint,expires_at)
            values(:session,to_timestamp(:expires)) on conflict do nothing returning 1""",
            **session).scalar()
        if inserted:
            audit(c, session, "logout")
    response.delete_cookie("session", httponly=True, samesite="strict",
                           secure=os.getenv("LOCAL_DEMO") != "1")
    return {"ok": True}


@router.get("/device-key")
def key(device: str = "", user=Depends(current)):
    if user["role"] != "teacher" or len(device) != 36:
        raise HTTPException(403)
    return base64.b64encode(
        hmac.digest(
            secret.encode(),
            f"device/{user['org']}/{user['id']}/{device}".encode(),
            "sha256",
        )
    ).decode()


@router.get("/me")
def me(u=Depends(current)):
    return u
