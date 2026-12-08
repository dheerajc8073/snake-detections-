"""Pydantic schemas for the FastAPI snake detection API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class DetectionBox(BaseModel):
    """Single detected object bounding box."""

    class_name: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    risk_level: str
    bbox: list[int]


class ImageDetectionResponse(BaseModel):
    """Response returned by POST /detect."""

    snake_detected: bool
    detections_count: int
    highest_confidence: float
    risk_level: str
    processing_time_ms: float
    image_width: int
    image_height: int
    detections: list[DetectionBox]
    safety_instructions: list[str]
    snapshot_url: str | None = None
    annotated_image_base64: str


class VideoDetectionResponse(BaseModel):
    """Response returned by POST /detect-video."""

    frames_processed: int
    detections_found: int
    peak_confidence: float
    risk_level: str
    processing_time_ms: float
    output_video: str | None = None
    frame_detections: list[dict[str, Any]]


class HealthResponse(BaseModel):
    """Response returned by GET /health."""

    status: str
    project: str
    version: str
    model_path: str
    model_exists: bool
    model_loaded: bool
    conf_threshold: float


class DetectionHistoryItem(BaseModel):
    """Single detection event stored in history."""

    id: int
    created_at: str
    source: str
    confidence: float
    risk_level: str
    detections_count: int
    location: str
    snapshot_path: str | None = None
    alert_sent: bool


class DetectionStatsResponse(BaseModel):
    """Aggregate detection statistics."""

    total_detections: int
    high_risk_count: int
    medium_risk_count: int
    low_risk_count: int
    average_confidence: float
    peak_confidence: float
    alerts_sent_count: int
    latest_detection_at: str | None = None


class ClearHistoryResponse(BaseModel):
    """Response returned by DELETE /detections."""

    deleted_count: int
