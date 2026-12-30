import base64
import io
import re
import secrets
import os
import smtplib
import ssl
from email.message import EmailMessage
import string
import unicodedata
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from PIL import Image
from pydantic import BaseModel, Field, field_validator, model_validator

from .auth import authenticate, claims, fingerprint, issue, ph, Password, validate_password
from .db import db, one, rows, sql

router = APIRouter(prefix="/global", tags=["Superusuario"])
BOGOTA = ZoneInfo("America/Bogota")


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


def root(req: Request, c=Depends(db)):
    user = sql(c, "select * from global_account where id=:id and version=:version",
               **claims(req, "global")).mappings().first()
    if not user:
        raise HTTPException(401, "Inicia sesión")
    return user


@router.post("/login")
def login(body: Login, req: Request, response: Response, c=Depends(db)):
    email = body.email.strip().lower()
    user = sql(c, "select * from global_account where email=:email", email=email).mappings().first()
    error = authenticate(c, req, "global/"+email, user, body.password)
    if error:
        return error
    issue(response, user, "global")
    sql(c, "insert into global_event(actor,action) values(:id,'login')", id=user.id)
    return {"ok": True}


@router.post("/logout")
def logout(response: Response, user=Depends(root), c=Depends(db)):
    sql(c, "update global_account set version=version+1 where id=:id", id=user.id)
    sql(c, "insert into global_event(actor,action) values(:id,'logout')", id=user.id)
    response.delete_cookie("session")
    return {"ok": True}


@router.get("/institutions")
def catalog(user=Depends(root), c=Depends(db)):
    return rows(c, """select i.id,i.name,i.code,
        coalesce(p.kind,case when i.code='CEDROS' then 'test' else 'production' end) kind,
        (select count(*) from account where org=i.id and role='admin') admins
        from institution i left join institution_profile p on p.org=i.id order by i.name,i.code""")


@router.get("/institutions/{org}")
def detail(org: UUID, user=Depends(root), c=Depends(db)):
    data = one(c, """select i.id,i.name,i.code,p.logo,p.minimum,p.maximum,p.basic,p.high,p.superior
        from institution i left join institution_profile p on p.org=i.id where i.id=:org""", org=org)
    data["accounts"] = rows(c, """select a.id,a.name,a.login,a.active,x.temporary_until
        from account a left join account_access x on x.id=a.id
        where a.org=:org and a.role='admin' order by a.name""", org=org)
    return data


class Operation(BaseModel):
    operation: UUID
    password: str = Field(max_length=128)


class Administrator(Operation):
    given_names: str = Field(min_length=1, max_length=100)
    surnames: str = Field(min_length=1, max_length=100)
    login: str = Field(pattern=r"^[a-z0-9._-]{1,64}$")

    @field_validator("given_names", "surnames")
    @classmethod
    def clean(cls, value):
        if not value.strip():
            raise ValueError()
        return " ".join(value.split())

    @field_validator("login", mode="before")
    @classmethod
    def normalize(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class Institution(Administrator):
    name: str = Field(min_length=1, max_length=160)
    kind: str = Field(pattern="^(test|production)$")
    minimum: Decimal
    maximum: Decimal
    basic: Decimal
    high: Decimal
    superior: Decimal
    logo: str | None = Field(None, max_length=350000)

    @field_validator("minimum", "maximum", "basic", "high", "superior", mode="before")
    @classmethod
    def grade(cls, value):
        value = str(value).strip().replace(",", ".")
        if not re.fullmatch(r"\d{1,8}(\.\d{1,2})?", value):
            raise ValueError()
        return Decimal(value)

    @model_validator(mode="after")
    def scale(self):
        if not self.name.strip() or not self.minimum < self.basic < self.high < self.superior <= self.maximum:
            raise ValueError()
        if self.logo:
            try:
                prefix, data = self.logo.split(",", 1)
                raw = base64.b64decode(data, validate=True)
                with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG"]) as image:
                    if (len(raw) > 256*1024 or max(image.size)>1024 or
                            prefix != "data:image/"+image.format.lower()+";base64"):
                        raise ValueError()
                    image.verify()
            except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
                raise ValueError() from exc
        return self


def receipt(c, actor, operation):
    sql(c, "select pg_advisory_xact_lock(hashtextextended(cast(:op as text),1))", op=operation)
    return sql(c, """select action,org,target from global_event
        where actor=:actor and operation=:op""", actor=actor, op=operation).mappings().first()


@router.get("/operations/{operation}")
def check(operation: UUID, user=Depends(root), c=Depends(db)):
    return {"confirmed": receipt(c, user.id, operation)}


def authorize(c, req, user, body):
    if receipt(c, user.id, body.operation):
        raise HTTPException(409, "Operación ya confirmada. Consulta la institución.")
    error = authenticate(c, req, "global/"+user.email, user, body.password)
    if error and error.status_code == 401:
        error.status_code = 422
    return error


def record(c, user, body, org, target, action):
    sql(c, """insert into global_event(actor,org,target,operation,action)
        values(:actor,:org,:target,:op,:action)""", actor=user.id, org=org,
        target=target, op=body.operation, action=action)


def temporary():
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16))


def deliver(c, org, target, login, password):
    school = one(c, "select name,code from institution where id=:id", id=org)
    sql(c, """insert into account_access(id,temporary_until) values(:id,now()+interval '7 days')
        on conflict(id) do update set temporary_until=excluded.temporary_until,
        version=account_access.version+1""", id=target)
    return dict(**school, org=org, login=login, temporary=password)


def add_admin(c, user, org, body, action):
    password = temporary()
    target = sql(c, """insert into account(org,login,name,role,password_hash)
        values(:org,:login,:name,'admin',:p) returning id""", org=org, login=body.login,
        name=body.given_names+" "+body.surnames, p=ph.hash(password)).scalar_one()
    result = deliver(c, org, target, body.login, password)
    sql(c, "update account_access set given_names=:g,surnames=:s where id=:id",
        g=body.given_names, s=body.surnames, id=target)
    record(c, user, body, org, target, action)
    return result


def calendar(now):
    local = now.astimezone(BOGOTA)
    return local.year, (local+timedelta(days=30)).replace(hour=23, minute=59, second=59, microsecond=0)


@router.post("/institutions", status_code=201)
def create(body: Institution, req: Request, user=Depends(root), c=Depends(db)):
    if error := authorize(c, req, user, body):
        return error
    name = " ".join(body.name.split())
    ascii_name = unicodedata.normalize("NFKD", name.upper()).encode("ascii","ignore").decode()
    stem = re.sub("[^A-Z0-9]", "", ascii_name)[:7] or "INST"
    for _ in range(10):
        code = stem + str(secrets.randbelow(9000)+1000)
        org = sql(c, """insert into institution(code,name) values(:code,:name)
            on conflict(code) do nothing returning id""", code=code, name=name).scalar()
        if org:
            break
    else:
        raise HTTPException(409, "No se pudo reservar un código.")
    sql(c, """insert into institution_profile(org,kind,logo,minimum,maximum,basic,high,superior)
        values(:org,:kind,:logo,:minimum,:maximum,:basic,:high,:superior)""",
        org=org, **body.model_dump(include={"kind","logo","minimum","maximum","basic","high","superior"}))
    if body.kind == "test":
        year, cutoff = calendar(datetime.now(BOGOTA))
        yr = sql(c, """insert into school_year(org,year,minimum,maximum,pass)
            values(:org,:year,:lo,:hi,:basic) returning id""", org=org, year=year,
            lo=body.minimum, hi=body.maximum, basic=body.basic).scalar_one()
        sql(c, "insert into period(yr,number,cutoff) values(:yr,1,:cut)", yr=yr, cut=cutoff)
    return add_admin(c, user, org, body, "institution_created")


@router.post("/institutions/{org}/admins", status_code=201)
def create_admin(org: UUID, body: Administrator, req: Request, user=Depends(root), c=Depends(db)):
    if error := authorize(c, req, user, body):
        return error
    one(c, "select id from institution where id=:org for update", org=org)
    return add_admin(c, user, org, body, "admin_created")


@router.post("/institutions/{org}/admins/{target}/{action}")
def manage(org: UUID, target: UUID, action: str, body: Operation, req: Request,
           user=Depends(root), c=Depends(db)):
    if error := authorize(c, req, user, body):
        return error
    school = one(c, "select code from institution where id=:org for update", org=org)
    admin = one(c, """select login,active from account
        where org=:org and id=:id and role='admin' for update""", id=target, org=org)
    if action == "reset":
        password = temporary()
        sql(c, "update account set password_hash=:p where id=:id", p=ph.hash(password), id=target)
        sql(c, """insert into login_attempt(identity_key,origin,success)
            values(:key,'reset',true)""", key=fingerprint(f"institution/{school['code']}/{admin['login']}"))
        result = deliver(c, org, target, admin["login"], password)
    elif action in ("enable", "disable"):
        active = action == "enable"
        if not active and not sql(c, """select 1 from account where org=:org
                and id<>:id and role='admin' and active""", org=org, id=target).first():
            raise HTTPException(409, "Debe quedar al menos un administrador activo.")
        sql(c, "update account set active=:active where id=:id", active=active, id=target)
        sql(c, """insert into account_access(id,version) values(:id,1)
            on conflict(id) do update set version=account_access.version+1""", id=target)
        result = {"org": org}
    else:
        raise HTTPException(404)
    record(c, user, body, org, target, action)
    return result

class Recovery(BaseModel):
    email: str = Field(max_length=254)


class NewPassword(Password):
    token: str = Field(max_length=100)


@router.post("/recovery")
def request_link(body: Recovery, c=Depends(db)):
    host, sender, password, origin = (os.getenv(k) for k in
        ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "PUBLIC_ORIGIN"))
    if not (host and sender and password and origin and re.fullmatch(r"https://[a-zA-Z0-9.-]+(:\d+)?", origin)):
        raise HTTPException(503, "La recuperación por correo aún no está configurada.")
    user = sql(c, """select id,email from global_account where email=:email
        and (recovery_until is null or recovery_until < now()+interval '14 minutes') for update""",
        email=body.email.strip().lower()).mappings().first()
    if user:
        token = secrets.token_urlsafe(32)
        message = EmailMessage()
        message["To"], message["From"] = user.email, sender
        message["Subject"] = "Planapp · Recuperar acceso"
        message.set_content(f"Enlace de un solo uso válido por 15 minutos.\n{origin}/superadmin#recovery={token}")
        try:
            with smtplib.SMTP_SSL(host, 465, context=ssl.create_default_context(), timeout=10) as smtp:
                smtp.login(sender, password)
                smtp.send_message(message)
        except OSError:
            raise HTTPException(503, "Servicio de correo no disponible.")
        sql(c, """update global_account set recovery_hash=:token,
            recovery_until=now()+interval '15 minutes' where id=:id""", token=fingerprint(token), id=user.id)
        sql(c, "insert into global_event(actor,action) values(:id,'recovery_requested')", id=user.id)
    return {"detail":"Si el correo corresponde a la cuenta, revisa tu bandeja. El enlace caduca en 15 minutos."}


@router.post("/recovery/finish")
def recover(body: NewPassword, c=Depends(db)):
    validate_password(body.password)
    user = sql(c, """select id,email from global_account where recovery_hash=:token
              and recovery_until>clock_timestamp() for update""", token=fingerprint(body.token)).mappings().first()
    if not user:
        raise HTTPException(400, "Enlace inválido o vencido.")
    sql(c, """update global_account set password_hash=:p,version=version+1,
        recovery_until=null,recovery_hash=null where id=:id""", id=user.id, p=ph.hash(body.password))
    sql(c, "insert into global_event(actor,action) values(:id,'recovered')", id=user.id)
    sql(c, "insert into login_attempt(identity_key,origin,success) values(:key,'recovery',true)",
        key=fingerprint("global/"+user.email))
    return {"ok": True}
