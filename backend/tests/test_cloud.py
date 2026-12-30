"""Validación sin red ni credenciales reales."""
import secrets

import pytest
from sqlalchemy import URL

from app import config, start, seed


@pytest.fixture
def cloud(monkeypatch):
    for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "PUBLIC_ORIGIN", "DB_POOL_SIZE"):
        monkeypatch.delenv(key, raising=False)
    url = URL.create("postgresql+psycopg", username="test", password=secrets.token_hex(16),
                     host="db.example.invalid", database="test", query={"sslmode": "verify-full"})
    monkeypatch.setenv("APP_ENV", "cloud")
    monkeypatch.setenv("K_SERVICE", "test")
    monkeypatch.setenv("LOCAL_DEMO", "0")
    monkeypatch.setenv("SECRET_KEY", secrets.token_hex(32))
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    monkeypatch.setattr(start.subprocess, "run", lambda *a, **kw: pytest.fail("Proceso inesperado"))
    return url


@pytest.mark.parametrize("name,value", [
    ("APP_ENV", None), ("APP_ENV", "local"), ("APP_ENV", "prod"), ("LOCAL_DEMO", "1"),
    ("LOCAL_DEMO", "true"), ("DATABASE_URL", None), ("DATABASE_URL", "dato-privado"),
    ("SECRET_KEY", None), ("SECRET_KEY", "0" * 64), ("SECRET_KEY", "0123456789abcdef" * 4),
    ("DB_POOL_SIZE", "0"), ("DB_POOL_SIZE", "21"), ("PORT", "65536"),
    ("PUBLIC_ORIGIN", "http://example.invalid"), ("SMTP_USER", "test"),
])
def test_reject(cloud, monkeypatch, name, value):
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(start.os, "execvp", lambda *a: pytest.fail("Arranque inesperado"))
    with pytest.raises(RuntimeError) as error:
        start.main()
    assert "dato-privado" not in str(error.value)


@pytest.mark.parametrize("query", [
    {}, {"sslmode": "require"}, {"sslmode": "verify-ca"},
    {"sslmode": "verify-full", "sslrootcert": "otro"},
    {"sslmode": "verify-full", "host": "otro"},
    {"sslmode": "verify-full", "channel_binding": "disable"},
])
def test_tls(cloud, monkeypatch, query):
    url = cloud.set(query=query)
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    with pytest.raises(RuntimeError) as error:
        config.database()
    assert url.password not in str(error.value)


def test_start(cloud, monkeypatch):
    calls = []
    monkeypatch.setenv("PORT", "9123")
    monkeypatch.setenv("DB_POOL_SIZE", "2")
    monkeypatch.setattr(start.os, "execvp", lambda cmd, args: calls.append(args))
    start.main()
    assert calls == [["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "9123"]]
    url, options = config.database()
    assert url.query["sslrootcert"] == "system"
    assert options["pool_size"] == 2 and options["max_overflow"] == 0
    assert options["pool_pre_ping"]


def test_cookie(cloud):
    from fastapi import Response
    from app.auth import issue
    response = Response()
    issue(response, {"id": "ficticio", "version": 0}, "institution")
    attributes = response.headers["set-cookie"].lower().split("; ")[1:]
    assert {"secure", "httponly", "samesite=strict"}.issubset(attributes)


def test_documentation_by_environment(cloud):
    import runpy
    from fastapi.testclient import TestClient
    from app import main
    private = runpy.run_path(main.__file__, run_name="app.cloud_check")["app"]
    with TestClient(main.app) as local, TestClient(private) as deployed:
        for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
            assert local.get(path).status_code == 200
            assert deployed.get(path).status_code == 404


def test_seed_blocked(cloud, monkeypatch):
    with pytest.raises(RuntimeError):
        seed.seed(None)
    monkeypatch.delenv("K_SERVICE")
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.delenv("LOCAL_DEMO")
    with pytest.raises(RuntimeError):
        seed.seed(None)
