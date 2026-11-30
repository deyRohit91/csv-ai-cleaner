from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.dependencies import get_meta_repo
from app.core.logging import setup_logging
from app.exceptions.handlers import register_exception_handlers


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    interrupted = get_meta_repo().fail_interrupted_runs()
    if interrupted:
        logger.warning(f"Marked {interrupted} interrupted cleaning run(s) as failed")
    for layer in ("bronze", "silver", "gold"):
        (settings.data_dir / layer).mkdir(parents=True, exist_ok=True)
    logger.info(f"{settings.app_name} started")
    yield


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    app.include_router(api_router, prefix="/api/v1")
    return app


app = create_app()