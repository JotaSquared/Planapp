"""Validación previa al acceso a PostgreSQL. Nunca imprimir valores del entorno."""
import os
import re

from sqlalchemy.engine import make_url


def environment():
    mode = os.getenv("APP_ENV")
    if mode not in ("local", "cloud"):
        raise RuntimeError("Define APP_ENV como local o cloud.")
    if mode == "local" and any(k in os.environ for k in ("K_SERVICE", "K_REVISION", "CLOUD_RUN_JOB")):
        raise RuntimeError("Cloud Run exige APP_ENV=cloud.")
    if os.getenv("LOCAL_DEMO", "0") not in (("0", "1") if mode == "local" else ("0",)):
        raise RuntimeError("LOCAL_DEMO incompatible con el ambiente.")
    return mode


def require_demo():
    if environment() != "local" or os.getenv("LOCAL_DEMO") != "1":
        raise RuntimeError("Semilla bloqueada. Se requiere demo local explícita.")


def weak_secret(value):
    return (len(value.strip()) < 16 or len(set(value)) < 6
            or re.fullmatch(r"(.+)\1+", value)
            or re.search(r"password|changeme|placeholder|planappdemo|cambiar|replace_me", value, re.I))


def signing_key():
    key = os.getenv("SECRET_KEY", "")
    if len(key) < 32 or (environment() == "cloud" and (
        not re.fullmatch(r"[0-9a-fA-F]{64}", key) or len(set(key.lower())) < 10
        or weak_secret(key.lower())
    )):
        raise RuntimeError("SECRET_KEY ausente o insegura para este ambiente.")
    return key


def validate_mail():
    if environment() == "cloud":
        mail = [os.getenv(k, "").strip() for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")]
        origin = os.getenv("PUBLIC_ORIGIN", "")
        if origin and not re.fullmatch(r"https://[a-zA-Z0-9.-]+(:[0-9]+)?", origin):
            raise RuntimeError("PUBLIC_ORIGIN requiere un origen HTTPS.")
        if any(mail) and (not all(mail) or not origin or weak_secret(mail[2])):
            raise RuntimeError("Configuración SMTP incompleta o insegura.")


def number(name, default, maximum):
    value = os.getenv(name, default)
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= maximum:
        raise RuntimeError(f"Valor inválido para {name}.")
    return int(value)


def database():
    cloud = environment() == "cloud"
    try:
        url = make_url(os.environ["DATABASE_URL"])
        if url.drivername != "postgresql+psycopg" or not all(
            (url.username, url.password, url.host, url.database)
        ):
            raise ValueError
        if cloud:
            # Permitir solo parámetros que no puedan redirigir o debilitar TLS.
            if (set(url.query) - {"sslmode", "sslrootcert", "channel_binding"}
                    or url.query.get("sslmode") != "verify-full"
                    or url.query.get("sslrootcert", "system") != "system"
                    or url.query.get("channel_binding", "require") != "require"
                    or not re.fullmatch(r"[a-zA-Z0-9.-]+", url.host)
                    or (url.port is not None and not 1 <= url.port <= 65535)
                    or weak_secret(url.password)):
                raise ValueError
            url = url.update_query_dict({"sslrootcert": "system"})
    except Exception:
        raise RuntimeError("DATABASE_URL inválida o insegura para este ambiente.") from None
    options = dict(pool_pre_ping=True, hide_parameters=True)
    if cloud:
        options.update(pool_size=number("DB_POOL_SIZE", "3", 20), max_overflow=0,
                       pool_timeout=10, pool_recycle=600, connect_args={"connect_timeout": 10})
    return url, options
