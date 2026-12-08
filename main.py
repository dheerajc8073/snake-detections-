"""FastAPI application entrypoint for the AI Snake Detection System."""

from __future__ import annotations

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import config
from api.routes import router as api_router
from utils.detection import SnakeDetectionService
from utils.history import DetectionHistoryStore


def create_app(
    *,
    detection_service: SnakeDetectionService | None = None,
    history_store: DetectionHistoryStore | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app = FastAPI(
        title=config.PROJECT_NAME,
        version=config.PROJECT_VERSION,
        description=config.PROJECT_DESCRIPTION,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.detection_service = detection_service or SnakeDetectionService()
    app.state.history_store = history_store or DetectionHistoryStore()

    app.include_router(api_router)
    return app


app = create_app()


if __name__ == "__main__":
    config.create_directories()
    uvicorn.run("main:app", host=config.API_HOST, port=config.API_PORT)
