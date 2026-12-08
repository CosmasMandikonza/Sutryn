from __future__ import annotations

"""
Sutryn FastAPI application entry point.

SIMULATION-ONLY SECURITY BOUNDARY:
  Media URLs (/media/…) have NO user authentication or authorization.
  This server is for local simulation development only.
  Real patient data must NEVER be uploaded or served without access controls.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api.cases import router as cases_router
from app.api.health import router as health_router
from app.api.memory import router as memory_router
from app.api.review import router as review_router
from app.api.session import router as session_router
from app.api.processing import router as processing_router
from app.api.upload import router as upload_router
from app.api.voice import router as voice_router
from app.config import get_settings
from app.db import create_db_and_tables
from app.services.storage import get_absolute_path


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: ensure DB tables and media directory exist
    create_db_and_tables()
    settings = get_settings()
    Path(settings.media_local_dir).mkdir(parents=True, exist_ok=True)
    yield
    # Shutdown: nothing to tear down in Milestone 1


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="Sutryn API",
        description="Surgical intelligence workspace backend",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Routers
    app.include_router(health_router)
    app.include_router(cases_router, prefix="/api")
    app.include_router(upload_router, prefix="/api")
    app.include_router(processing_router, prefix="/api")
    app.include_router(memory_router, prefix="/api")
    app.include_router(session_router, prefix="/api")
    app.include_router(review_router, prefix="/api")
    app.include_router(voice_router)  # WebSocket: /ws/cases/{case_id}/voice

    # Media streaming: serve stored video files and derived preprocessing artifacts
    # (extracted JPEG frames, PCM WAV audio) via range-request capable endpoint.
    # Starlette's FileResponse natively handles:
    #   - Accept-Ranges: bytes header
    #   - Byte-range requests (206 Partial Content with Content-Range)
    #   - ETag / Last-Modified caching headers
    #
    # SIMULATION-ONLY: No user authentication. Do not use with real patient data.
    @app.api_route("/media/{file_path:path}", methods=["GET", "HEAD"])
    async def serve_media(file_path: str):
        """
        Serve stored simulation media files and derived artifacts (frames/audio).

        Supports HTTP range requests (206 Partial Content) for video seeking.
        No authentication — simulation/development environment only.
        """
        abs_path = get_absolute_path(file_path)

        # Security: resolve path and ensure it stays inside media root
        from app.services.storage import _media_root as get_media_root
        media_root = get_media_root().resolve()
        try:
            resolved = abs_path.resolve()
            resolved.relative_to(media_root)
        except ValueError:
            raise HTTPException(
                status_code=403,
                detail={"code": "FORBIDDEN", "message": "Access denied"},
            )

        if not resolved.exists() or not resolved.is_file():
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Media file not found"},
            )

        # Determine content type from extension
        suffix = resolved.suffix.lower()
        mime_map = {
            ".mp4": "video/mp4",
            ".webm": "video/webm",
            ".mov": "video/quicktime",
            ".avi": "video/x-msvideo",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".wav": "audio/wav",
        }
        content_type = mime_map.get(suffix, "application/octet-stream")

        return FileResponse(
            str(resolved),
            media_type=content_type,
            headers={"Accept-Ranges": "bytes"},
        )

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    settings = get_settings()
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=True)
