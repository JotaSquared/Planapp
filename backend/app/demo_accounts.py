"""Cambio explícito de identidad visible de la demo local, sin recrear usuarios."""
import os
import sys

from .db import engine, rows, sql

ACCOUNTS = (
    ("laura", "Laura Díaz", "admin", "Administrador", "admin"),
    ("mariana", "Mariana Ruiz", "docente", "Docente", "teacher"),
)


def identify(c):
    if os.getenv("LOCAL_DEMO") != "1":
        raise ValueError("Operación exclusiva de la demo local.")
    org = sql(c, """select id from institution where code='CEDROS'
                    and name='Colegio Los Cedros' for update""").scalar_one_or_none()
    if not org:
        raise ValueError("No se reconoce la demo CEDROS.")
    found = {}
    for old, previous, new, name, role in ACCOUNTS:
        matches = rows(c, """select id, org, login, name, role from account
                           where org=:org and lower(trim(login)) in (:old,:new) for update""",
                       org=org, old=old, new=new)
        if len(matches) != 1 or matches[0]["role"] != role or (
            matches[0]["login"], matches[0]["name"]
        ) not in ((old, previous), (new, name)):
            raise ValueError(f"Identidad incompatible o colisión para {new}.")
        found[role] = matches[0]
    return found


def rename(c):
    found = identify(c)
    changed = 0
    for old, _, new, name, role in ACCOUNTS:
        account = found[role]
        if account["login"] == old:
            sql(c, """update account set login=:login,name=:name
                      where id=:id and org=:org""", login=new, name=name,
                id=account["id"], org=account["org"])
            changed += 1
    return changed


if __name__ == "__main__":
    if sys.argv[1:] != ["--cedros"]:
        sys.exit("Uso exclusivo de demo local: python -m app.demo_accounts --cedros")
    try:
        with engine.begin() as connection:
            count = rename(connection)
    except ValueError as exc:
        sys.exit(f"{exc} No se aplicaron cambios.")
    print("Cuentas actualizadas:", count)
