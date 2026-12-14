from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .auth_routes import router as auth_router
from .config import FRONTEND_ORIGINS
from .db import close_pool, init_pool
from .planner_routes import router as planner_router
from .planner_routes import travel_router

logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_pool()
    try:
        yield
    finally:
        close_pool()


app = FastAPI(title="TripMate Auth API", version="1.0.0", lifespan=lifespan)

allowed_origins = [origin.strip() for origin in FRONTEND_ORIGINS.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(planner_router)
app.include_router(travel_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
