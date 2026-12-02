"""Kisaan Bharosa: agricultural input authentication portal.

Run it with:  uvicorn main:app --reload
"""

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import settings
from app.database import Base, SessionLocal, engine, ensure_schema_columns
from app.routers import (
    analytics_router,
    auth_router,
    directory_router,
    report_router,
    scan_router,
)
from app.seed import seed_reference_data
from app.services.auth_service import ensure_bootstrap_inspector

logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    stream=sys.stdout,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
logger = logging.getLogger("kisaan_bharosa")

BASE_DIR = Path(__file__).resolve().parent


def prepare_database() -> None:
    Base.metadata.create_all(bind=engine)
    ensure_schema_columns()
    db = SessionLocal()
    try:
        ensure_bootstrap_inspector(db)
        seed_reference_data(db)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    prepare_database()
    logger.info(
        "%s started (env=%s, engine=%s)",
        settings.APP_NAME,
        settings.ENVIRONMENT,
        "configured" if settings.ai_configured else "not configured",
    )
    yield


app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "Photograph-based verification of seeds, fertiliser and crop health, with a "
        "public price and certification directory."
    ),
    version="1.1.0",
    lifespan=lifespan,
)

origins = settings.cors_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    # A wildcard origin and credentials cannot be combined; the portal authenticates with
    # a bearer token, so credentials are only needed for an explicit origin list.
    allow_credentials="*" not in origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # Log the trace, return none of it: an inspector's stack trace is not the client's
    # business, and a database DSN can appear in one.
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected internal error occurred. Please try again."},
    )


@app.exception_handler(SQLAlchemyError)
async def database_exception_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.exception("Database error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=503,
        content={"detail": "The database is temporarily unavailable. Please try again."},
    )


# The upload directory is created before the mount, otherwise StaticFiles refuses to
# start when UPLOAD_DIR points somewhere that does not exist yet.
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Uploads are mounted ahead of /static so that a relocated UPLOAD_DIR still answers the
# /static/uploads/<name> URLs the scan API returns.
app.mount(
    "/static/uploads",
    StaticFiles(directory=str(settings.UPLOAD_DIR)),
    name="uploads",
)
app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "static")),
    name="static",
)

app.include_router(auth_router.router)
app.include_router(scan_router.router)
app.include_router(report_router.router)
app.include_router(directory_router.router)
app.include_router(analytics_router.router)


@app.get("/", response_class=HTMLResponse)
async def serve_portal():
    index_file = BASE_DIR / "templates" / "index.html"
    if index_file.exists():
        return HTMLResponse(content=index_file.read_text(encoding="utf-8"))
    return HTMLResponse(
        "<h1>Kisaan Bharosa API</h1><p>Interactive docs at <a href='/docs'>/docs</a>.</p>"
    )


@app.get("/health")
def health_check():
    """Liveness, plus a real round-trip to the database.

    Deliberately answers 200 even when the database is unreachable, with the state in the
    body. A container healthcheck that fails on a momentarily locked SQLite file would
    restart a process that is perfectly alive; a load balancer should read the field.
    """
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        database_ok = True
    except SQLAlchemyError:
        logger.exception("Health check: database unreachable")
        database_ok = False

    return JSONResponse(
        status_code=200,
        content={
            "status": "healthy" if database_ok else "degraded",
            "service": settings.APP_NAME,
            "environment": settings.ENVIRONMENT,
            "database": "connected" if database_ok else "unreachable",
            "analysis_engine": "ready" if settings.ai_configured else "no_api_key",
        },
    )
