"""
Application entrypoint.

Creates the FastAPI app, applies middleware, and wires routers. Startup and
shutdown work lives in `lifespan` (FastAPI's replacement for the deprecated
`@app.on_event` hooks).
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import core.models  # noqa: F401  (registers tables on Base before create_all)
from core.config import settings
from core.database import create_tables
from routes.documents import router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- startup ---
    logger.info("Starting KnowledgeHub AI backend...")
    create_tables()  # no-op for tables that already exist
    logger.info("Database initialized successfully.")
    yield
    # --- shutdown (nothing to clean up yet) ---
    logger.info("Shutting down KnowledgeHub AI backend.")


app = FastAPI(title=settings.app_name, debug=settings.debug, lifespan=lifespan)

app.include_router(router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def home():
    return {"message": "Welcome to KnowledgeHub Backend!"}


@app.get("/health")
def health_check() -> dict[str, str]:
    """Liveness check confirming the app and its configuration loaded."""
    return {"status": "ok", "app_name": settings.app_name}