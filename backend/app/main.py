from __future__ import annotations

"""
Sutryn FastAPI application entry point.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.cases import router as cases_router
from app.api.health import router as health_router
from app.api.upload import router as upload_router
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

    # Media streaming: serve stored video files via range-request capable endpoint
    @app.get("/media/{case_id}/{filename}")
    async def serve_media(case_id: str, filename: str):
        """
        Serve stored media files. Supports range requests via FileResponse
        (FastAPI / Starlette handles Content-Range automatically).
        """
        relative = f"{case_id}/{filename}"
        abs_path = get_absolute_path(relative)
        if not abs_path.exists() or not abs_path.is_file():
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Media file not found"})

        # Security: resolve path and ensure it stays inside media root
        from app.services.storage import _media_root as get_media_root
        media_root = get_media_root().resolve()
        try:
            resolved = abs_path.resolve()
            resolved.relative_to(media_root)
        except ValueError:
            raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Access denied"})

        return FileResponse(str(abs_path), media_type=None)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    settings = get_settings()
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=True)
