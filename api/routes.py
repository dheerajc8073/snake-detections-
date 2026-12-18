"""FastAPI route handlers for detection, streaming, snapshots, and history."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import math
import os
import tempfile
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse

import config
from api.models import (
    ClearHistoryResponse,
    DetectionBox,
    DetectionHistoryItem,
    DetectionStatsResponse,
    HealthResponse,
    ImageDetectionResponse,
    VideoDetectionResponse,
)
from utils.detection import (
    IMAGE_EXTENSIONS,
    SAFETY_INSTRUCTIONS,
    VIDEO_EXTENSIONS,
    SnakeDetectionService,
    parse_yolo_results,
)
from utils.history import DetectionHistoryStore

router = APIRouter()


def _get_service(request: Request) -> SnakeDetectionService:
    return request.app.state.detection_service


def _get_history(request: Request) -> DetectionHistoryStore:
    return request.app.state.history_store


def _max_upload_bytes() -> int:
    return max(1, config.MAX_UPLOAD_MB) * 1024 * 1024


async def _read_upload_bytes(file: UploadFile, kind_label: str) -> bytes:
    """Read uploaded bytes in chunks and reject empty or oversized payloads early."""
    max_bytes = _max_upload_bytes()
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(min(1024 * 1024, max_bytes - total + 1))
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds maximum size of {config.MAX_UPLOAD_MB} MB",
            )
        chunks.append(chunk)
    payload = b"".join(chunks)
    if not payload:
        raise HTTPException(status_code=400, detail=f"Uploaded {kind_label} is empty")
    return payload


@router.get("/health", response_model=HealthResponse, tags=["System"])
def health_check(request: Request) -> HealthResponse:
    """Return service health, model readiness, and active threshold."""
    service = _get_service(request)
    return HealthResponse(
        status="ok",
        project=config.PROJECT_NAME,
        version=config.PROJECT_VERSION,
        model_path=service.model_path,
        model_exists=Path(service.model_path).exists(),
        model_loaded=service.is_model_loaded,
        conf_threshold=service.conf_threshold,
    )


@router.post("/detect", response_model=ImageDetectionResponse, tags=["Detection"])
async def detect_image(
    request: Request,
    file: Annotated[UploadFile, File(...)],
    conf: float | None = Query(default=None, ge=0.0, le=1.0),
    save_snapshot: bool = Query(default=True),
    record_history: bool = Query(default=True),
) -> ImageDetectionResponse:
    """Run snake detection on an uploaded image file."""
    filename = file.filename or "upload.jpg"
    suffix = Path(filename).suffix.lower()
    if suffix and suffix not in IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported image extension '{suffix}'. Allowed: {sorted(IMAGE_EXTENSIONS)}",
        )

    payload = await _read_upload_bytes(file, "image")

    service = _get_service(request)
    try:
        result = await asyncio.to_thread(
            service.detect_image_bytes, payload, conf_threshold=conf
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    snapshot_url: str | None = None
    snapshot_disk_path: str | None = None
    if result.snake_detected and save_snapshot and config.SAVE_DETECTIONS:
        detections_dir = Path(config.DETECTIONS_FOLDER)
        detections_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        snapshot_name = f"api_snake_{ts}.jpg"
        target_path = detections_dir / snapshot_name
        target_path.write_bytes(result.annotated_image_bytes)
        snapshot_disk_path = str(target_path)
        snapshot_url = f"/snapshots/{snapshot_name}"

    if result.snake_detected and record_history:
        _get_history(request).record_detection(
            source="api-image",
            confidence=result.highest_confidence,
            risk_level=result.risk_level,
            detections_count=len(result.detections),
            snapshot_path=snapshot_disk_path,
            alert_sent=False,
        )

    encoded_img = base64.b64encode(result.annotated_image_bytes).decode("ascii")
    return ImageDetectionResponse(
        snake_detected=result.snake_detected,
        detections_count=len(result.detections),
        highest_confidence=round(result.highest_confidence, 4),
        risk_level=result.risk_level,
        processing_time_ms=round(result.processing_time_ms, 2),
        image_width=result.image_width,
        image_height=result.image_height,
        detections=[DetectionBox(**det.to_dict()) for det in result.detections],
        safety_instructions=SAFETY_INSTRUCTIONS if result.snake_detected else [],
        snapshot_url=snapshot_url,
        annotated_image_base64=encoded_img,
    )


@router.post("/detect-video", response_model=VideoDetectionResponse, tags=["Detection"])
async def detect_video(
    request: Request,
    file: Annotated[UploadFile, File(...)],
    conf: float | None = Query(default=None, ge=0.0, le=1.0),
    stride: int = Query(default=1, ge=1, le=60),
    record_history: bool = Query(default=True),
) -> VideoDetectionResponse:
    """Run snake detection across frames of an uploaded video file."""
    filename = file.filename or "upload.mp4"
    suffix = Path(filename).suffix.lower() or ".mp4"
    if suffix not in VIDEO_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported video extension '{suffix}'. Allowed: {sorted(VIDEO_EXTENSIONS)}",
        )

    payload = await _read_upload_bytes(file, "video")

    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(payload)
            tmp_path = tmp.name

        service = _get_service(request)
        result = await asyncio.to_thread(
            service.detect_video_file,
            tmp_path,
            conf_threshold=conf,
            frame_stride=stride,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (FileNotFoundError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        if tmp_path and os.path.exists(tmp_path):
            with contextlib.suppress(OSError):
                os.remove(tmp_path)

    if result.detections_found > 0 and record_history:
        _get_history(request).record_detection(
            source="api-video",
            confidence=result.peak_confidence,
            risk_level=result.risk_level,
            detections_count=result.detections_found,
            snapshot_path=None,
            alert_sent=False,
        )

    return VideoDetectionResponse(**result.to_dict())


@router.get("/webcam", tags=["Streaming"])
def stream_webcam(
    request: Request,
    conf: float | None = Query(default=None, ge=0.0, le=1.0),
) -> StreamingResponse:
    """Stream live webcam frames with YOLOv8 snake detection as MJPEG."""
    if conf is not None and not math.isfinite(conf):
        raise HTTPException(status_code=400, detail="conf must be a finite number between 0.0 and 1.0")
    try:
        import cv2
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail="opencv-python is required for live webcam streaming",
        ) from exc

    cap = cv2.VideoCapture(config.CAMERA_INDEX)
    if not cap.isOpened():
        cap.release()
        raise HTTPException(
            status_code=503,
            detail=f"Unable to open camera index {config.CAMERA_INDEX}",
        )

    service = _get_service(request)
    try:
        model = service.get_model()
    except (FileNotFoundError, RuntimeError) as exc:
        cap.release()
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    threshold = service.conf_threshold if conf is None else conf
    model_names = getattr(model, "names", None)

    def frame_generator() -> Iterator[bytes]:
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                results = model(frame, conf=threshold, verbose=False)
                detections = parse_yolo_results(results, threshold, model_names)
                for det in detections:
                    x1, y1, x2, y2 = det.bbox
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 3)
                    cv2.putText(
                        frame,
                        f"{det.class_name.upper()} ({det.confidence:.0%})",
                        (x1, max(y1 - 10, 20)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.8,
                        (0, 0, 255),
                        2,
                    )

                encoded_ok, buffer = cv2.imencode(".jpg", frame)
                if not encoded_ok:
                    continue
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n"
                    + buffer.tobytes()
                    + b"\r\n"
                )
        finally:
            cap.release()

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@router.get("/detections", response_model=list[DetectionHistoryItem], tags=["History"])
def list_detection_history(
    request: Request,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    risk_level: str | None = Query(default=None),
    source: str | None = Query(default=None),
) -> list[DetectionHistoryItem]:
    """List recorded snake detection events."""
    records = _get_history(request).list_detections(
        limit=limit,
        offset=offset,
        risk_level=risk_level,
        source=source,
    )
    return [DetectionHistoryItem(**record.to_dict()) for record in records]


@router.get("/detections/stats", response_model=DetectionStatsResponse, tags=["History"])
def detection_stats(request: Request) -> DetectionStatsResponse:
    """Return aggregate statistics across recorded detections."""
    return DetectionStatsResponse(**_get_history(request).get_stats())


@router.get("/detections/export", tags=["History"])
def export_detection_history(
    request: Request,
    risk_level: str | None = Query(default=None),
    source: str | None = Query(default=None),
) -> Response:
    """Download recorded detection history as CSV."""
    csv_payload = _get_history(request).export_csv(
        risk_level=risk_level,
        source=source,
    )
    return Response(
        content=csv_payload,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="snake_detections.csv"'},
    )


@router.delete("/detections", response_model=ClearHistoryResponse, tags=["History"])
def clear_detection_history(request: Request) -> ClearHistoryResponse:
    """Clear all recorded detection history entries."""
    deleted = _get_history(request).clear_history()
    return ClearHistoryResponse(deleted_count=deleted)


@router.get("/snapshots/{filename}", tags=["Snapshots"])
def get_snapshot(filename: str) -> FileResponse:
    """Serve a saved detection snapshot safely."""
    if (
        not filename.strip()
        or filename in {".", ".."}
        or Path(filename).name != filename
        or "/" in filename
        or "\\" in filename
        or "\x00" in filename
    ):
        raise HTTPException(status_code=400, detail="Invalid snapshot filename")

    base_dir = Path(config.DETECTIONS_FOLDER).resolve()
    target = (base_dir / filename).resolve()
    if target.parent != base_dir:
        raise HTTPException(status_code=400, detail="Invalid snapshot path")

    if not target.is_file():
        raise HTTPException(status_code=404, detail="Snapshot not found")

    return FileResponse(target, media_type="image/jpeg")
