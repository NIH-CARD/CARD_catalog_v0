"""Read-only HTTP API for the CARD Catalog.

Run locally from api/::

    pip install -r requirements.txt
    python build_db.py
    uvicorn main:app --reload --port 8000

Interactive docs: http://localhost:8000/docs
"""
from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from query import Catalog
from routes import LICENSE_URL, router

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "catalog.duckdb"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Open the catalog for the life of the server. CATALOG_DB overrides its path."""
    db_path = Path(os.environ.get("CATALOG_DB", DEFAULT_DB_PATH))
    app.state.catalog = Catalog(db_path)
    logger.info(f"Serving {db_path}")
    yield
    app.state.catalog.close()


app = FastAPI(
    title="CARD Catalog API",
    version="1.0.0",
    description="Read-only access to the CARD Catalog: resources, publications, code and what the papers cite.",
    license_info={"name": "CC BY-NC 4.0", "url": LICENSE_URL},
    lifespan=lifespan,
)

# Public, read-only and cookie-free, so any site may call it.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    expose_headers=["X-Total-Count", "Link"],
)
app.include_router(router)


@app.get("/api/health")
def health() -> dict[str, str]:
    """Report that the server is up."""
    return {"status": "ok"}
