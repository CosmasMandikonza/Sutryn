from __future__ import annotations

from fastapi import APIRouter

from app.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    settings = get_settings()
    return {
        "status": "ok",
        "service": "sutryn-backend",
        "integrations": {
            "gemini": "configured" if settings.gemini_api_key else "not_configured",
            "videodb": "configured" if settings.videodb_api_key else "not_configured",
        },
    }
