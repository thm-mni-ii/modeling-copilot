"""Modeling Copilot API application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from modeling_api.core.auth import get_user
from modeling_api.core.config import settings
from modeling_api.core.errors import ErrorResponse, register_error_handlers
from modeling_api.db.client import client, create_indexes, db
from modeling_api.db.migrations import require_current
from modeling_api.services import database_generations as database_generation_service
from modeling_api.services.collab_kit import archive, sweep
from modeling_api.routes import (
    analytics,
    learning_paths,
    surveys,
    auth,
    database_generations,
    evaluations,
    feedback,
    group_work,
    languages,
    models,
    server_time,
    share,
    task_collections,
    tasks,
    submissions,
    synonym_glossary,
    tours,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    await create_indexes()
    await require_current()
    # Shares that were open before a restart still need someone to look after them; the task ends by itself if there are none.
    sweep.ensure_running()
    # Archives nightly what was left without a room after shares, if the collab settings say so.
    archive.ensure_running()
    # Dagu forgets runs after some days; their results are kept here even if nobody opens them again.
    database_generation_service.ensure_collecting()
    yield
    await database_generation_service.stop_collecting()
    await sweep.stop()
    await archive.stop()
    await client.close()


app = FastAPI(
    title="Modeling Copilot API",
    description=(
        "Versioned storage for modeling languages, tasks, models, task edits, "
        "sample solutions, and feedback. All domain endpoints require JWT authentication."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
    redoc_url=None,
)

register_error_handlers(app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()
    ],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Location"],
)

# Public token routes without the /v1 authentication dependency.
app.include_router(auth.router)

# All domain routes use the /v1 prefix and require JWT authentication.
api = APIRouter(
    prefix="/v1",
    dependencies=[Depends(get_user)],
    responses={
        code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 503)
    },
)
api.include_router(languages.router)
api.include_router(tasks.router)
api.include_router(task_collections.router)
api.include_router(learning_paths.router)
api.include_router(analytics.router)
api.include_router(tours.router)
api.include_router(surveys.router)
api.include_router(models.router)
api.include_router(feedback.router)
api.include_router(evaluations.router)
api.include_router(database_generations.router)
api.include_router(server_time.router)
api.include_router(share.router)
api.include_router(group_work.router)
api.include_router(submissions.router)
api.include_router(synonym_glossary.router)
app.include_router(api)


@app.get("/health/live", include_in_schema=False)
async def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", include_in_schema=False)
async def ready() -> dict[str, str]:
    await db.command("ping")
    return {"status": "ok"}
