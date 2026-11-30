from fastapi import APIRouter

from app.core.config import settings
from app.schemas.ai import AIStatus

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status", response_model=AIStatus)
def ai_status():
    return AIStatus(
        enabled=settings.ai_enabled,
        model=settings.groq_model,
        samples_enabled=settings.ai_send_samples,
    )