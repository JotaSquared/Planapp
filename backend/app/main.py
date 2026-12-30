from fastapi import FastAPI, Request, Depends
from fastapi.responses import JSONResponse, FileResponse
from fastapi.exceptions import RequestValidationError
from . import platform_admin, academic
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from pathlib import Path
from . import auth, books, scores, reports, weights
from .db import db, sql
from .config import environment

app = FastAPI(title="Planapp", version="0.1.0",
              openapi_url=None if environment() == "cloud" else "/openapi.json")
for module in (auth, books, scores, reports, weights, platform_admin, academic):
    app.include_router(module.router, prefix="/api/v1")


@app.middleware("http")
async def protect(req: Request, call_next):
    if (
        req.method not in ("GET", "HEAD", "OPTIONS")
        and req.headers.get("x-planapp") != "1"
    ):
        return JSONResponse({"detail": "Falta X-Planapp"}, 403)
    res = await call_next(req)
    if req.url.path.startswith("/api/"):
        res.headers["Cache-Control"] = "no-store"
    return res


@app.exception_handler(RequestValidationError)
async def invalid(req, error):
    if req.url.path.startswith(("/api/v1/auth/", "/api/v1/global/")):
        return JSONResponse({"detail": "Verifica los datos ingresados."}, 422)
    if req.url.path.startswith("/api/v1/academic/"):
        return JSONResponse({"detail": "Verifica los campos obligatorios y los valores seleccionados."}, 422)
    from fastapi.exception_handlers import request_validation_exception_handler
    return await request_validation_exception_handler(req, error)


@app.exception_handler(IntegrityError)
async def conflict(req, error):
    return JSONResponse({"detail": "Registro duplicado o relación inválida"}, 409)


@app.get("/api/v1/health")
def health(c=Depends(db)):
    return {"db": sql(c, "select 1").scalar() == 1}


if Path("static").is_dir():
    @app.get("/superadmin", include_in_schema=False)
    def global_page():
        return FileResponse("static/index.html")

    app.mount("/", StaticFiles(directory="static", html=True))
