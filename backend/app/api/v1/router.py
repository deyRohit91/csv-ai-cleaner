from fastapi import APIRouter

from app.api.v1 import (
    ai_controller,
    analytics_controller,
    chat_controller,
    columns_controller,
    datasets_controller,
    findings_controller,
    health_controller,
    plans_controller,
    rows_controller,
    runs_controller,
    text_controller,
)

api_router = APIRouter()
api_router.include_router(health_controller.router)
api_router.include_router(ai_controller.router)
api_router.include_router(analytics_controller.router)
api_router.include_router(datasets_controller.router)
api_router.include_router(findings_controller.router)
api_router.include_router(plans_controller.router)
api_router.include_router(runs_controller.router)
api_router.include_router(rows_controller.router)
api_router.include_router(text_controller.router)
api_router.include_router(columns_controller.router)
api_router.include_router(chat_controller.router)