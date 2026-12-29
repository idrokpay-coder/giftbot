import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .api import admin, auth, deals, images, market, me, webhooks
from .config import ROOT, get_settings
from .db import Session, engine
from .errors import AppError
from .services import telegram

s = get_settings()
log = logging.getLogger("api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    s.upload_dir.mkdir(parents=True, exist_ok=True)
    yield
    await telegram.close()
    await engine.dispose()


app = FastAPI(title=s.app_name, lifespan=lifespan, docs_url="/api/docs" if s.is_test else None, redoc_url=None,
              openapi_url="/api/openapi.json" if s.is_test else None)


@app.exception_handler(AppError)
async def app_error(_: Request, e: AppError):
    return JSONResponse({"error": e.message, "code": e.code}, e.status)


@app.exception_handler(RequestValidationError)
async def bad_input(_: Request, e: RequestValidationError):
    fields = [str(x["loc"][-1]) for x in e.errors()]
    return JSONResponse({"error": "Ma'lumot to'g'ri kiritilmagan: " + ", ".join(fields), "code": "validation", "fields": fields}, 422)


@app.exception_handler(Exception)
async def crash(_: Request, e: Exception):
    log.exception("Kutilmagan xato", exc_info=e)
    return JSONResponse({"error": "Serverda xato. Birozdan keyin urinib ko'ring", "code": "server"}, 500)


@app.middleware("http")
async def headers(request: Request, call_next):
    r = await call_next(request)
    path = request.url.path
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "same-origin"
    if path.startswith("/api"):
        r.headers.setdefault("Cache-Control", "no-store")
    elif path.startswith("/uploads") or path.endswith(".woff2"):
        r.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        r.headers["Cache-Control"] = "no-cache"
    if not path.startswith("/api"):
        r.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; connect-src 'self'; object-src 'none'; base-uri 'self'; "
            "frame-ancestors https://web.telegram.org https://*.telegram.org")
    return r


for r in (auth, market, deals, me, webhooks, admin, images):
    app.include_router(r.router, prefix="/api")


@app.get("/api/health")
async def health():
    async with Session() as db:
        await db.execute(text("SELECT 1"))
    return {"ok": True}


FRONT = ROOT / "frontend"
s.upload_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=s.upload_dir))
app.mount("/shared", StaticFiles(directory=FRONT / "shared"))
app.mount("/admin", StaticFiles(directory=FRONT / "admin", html=True))
app.mount("/", StaticFiles(directory=FRONT / "miniapp", html=True))
