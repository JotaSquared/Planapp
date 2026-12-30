"""Alta global interactiva, exclusivamente desde la consola del servidor."""
import re
import sys
from getpass import getpass
from fastapi import HTTPException
from .auth import ph, validate_password
from .db import engine, sql


def initialize(c, email, password):
    email = email.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("Correo inválido")
    validate_password(password)
    actor = sql(c, """insert into global_account(email,password_hash)
        values(:email,:p) on conflict do nothing returning id""",
        email=email, p=ph.hash(password)).scalar()
    if actor:
        sql(c, "insert into global_event(actor,action) values(:id,'bootstrap')", id=actor)
    return bool(actor)


if __name__ == "__main__":
    if not sys.stdin.isatty():
        sys.exit("Usa una terminal interactiva.")
    with engine.begin() as c:
        if sql(c, "select 1 from global_account").first():
            print("Ya existe la cuenta global. Sin cambios.")
        else:
            email = input("Correo del superusuario: ")
            pw = getpass("Contraseña (8 a 128 caracteres, evita claves comunes): ")
            if pw != getpass("Repite la contraseña: "):
                sys.exit("Las contraseñas no coinciden.")
            try:
                print("Cuenta creada." if initialize(c, email, pw) else "Ya existe la cuenta.")
            except (ValueError, HTTPException) as exc:
                sys.exit(str(exc))
