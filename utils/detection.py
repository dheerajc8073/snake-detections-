"""Reusable snake detection service for images, videos, and live frames."""

from __future__ import annotations

import io
import math
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, UnidentifiedImageError

import config

SAFETY_INSTRUCTIONS = [
    "Stay away from snake",
    "Do not attempt handling",
    "Alert nearby people",
    "Contact wildlife rescue",
    "Maintain safe distance",
]

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tiff"}
VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm"}


def classify_risk(confidence: float) -> str:
    """Return a human-readable risk label for a detection confidence."""
    if not math.isfinite(confidence):
        return "LOW RISK"
    if confidence > 0.90:
        return "HIGH RISK"
    if confidence > 0.80:
        return "MEDIUM RISK"
    return "LOW RISK"


@dataclass
class Detection:
    """Represents a single detected object bounding box."""

    class_name: str
    confidence: float
    risk_level: str
    bbox: list[int]

    def to_dict(self) -> dict[str, Any]:
        """Serialize detection to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass
class ImageDetectionResult:
    """Structured result returned after running detection on an image."""

    detections: list[Detection] = field(default_factory=list)
    snake_detected: bool = False
    highest_confidence: float = 0.0
    risk_level: str = "NONE"
    processing_time_ms: float = 0.0
    image_width: int = 0
    image_height: int = 0
    annotated_image_bytes: bytes = b""

    def to_dict(self) -> dict[str, Any]:
        """Serialize result metadata (excluding raw image bytes)."""
        return {
            "snake_detected": self.snake_detected,
            "detections_count": len(self.detections),
            "highest_confidence": round(self.highest_confidence, 4),
            "risk_level": self.risk_level,
            "processing_time_ms": round(self.processing_time_ms, 2),
            "image_width": self.image_width,
            "image_height": self.image_height,
            "detections": [det.to_dict() for det in self.detections],
            "safety_instructions": SAFETY_INSTRUCTIONS if self.snake_detected else [],
        }


@dataclass
class VideoDetectionResult:
    """Structured result returned after running detection on a video file."""

    frames_processed: int = 0
    detections_found: int = 0
    peak_confidence: float = 0.0
    risk_level: str = "NONE"
    processing_time_ms: float = 0.0
    output_video: str | None = None
    frame_detections: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize video detection summary."""
        return {
            "frames_processed": self.frames_processed,
            "detections_found": self.detections_found,
            "peak_confidence": round(self.peak_confidence, 4),
            "risk_level": self.risk_level,
            "processing_time_ms": round(self.processing_time_ms, 2),
            "output_video": self.output_video,
            "frame_detections": self.frame_detections,
        }


def _scalar(value: Any) -> float:
    """Extract a Python float from a tensor/scalar/sequence element."""
    if hasattr(value, "item"):
        return float(value.item())
    return float(value)


def _resolve_class_name(names: Any, cls_id: int) -> str:
    if isinstance(names, dict):
        if cls_id in names:
            return str(names[cls_id])
        str_key = str(cls_id)
        if str_key in names:
            return str(names[str_key])
        return "snake"
    if isinstance(names, (list, tuple)) and 0 <= cls_id < len(names):
        return str(names[cls_id])
    return "snake"


def parse_yolo_results(
    results: Any,
    conf_threshold: float,
    default_names: dict[int, str] | list[str] | tuple[str, ...] | None = None,
) -> list[Detection]:
    """Convert Ultralytics YOLO prediction results into Detection objects."""
    if not results:
        return []
    detections: list[Detection] = []
    for result in results:
        names = getattr(result, "names", None) or default_names or {}
        boxes = getattr(result, "boxes", None)
        if boxes is None:
            continue

        for box in boxes:
            conf_attr = getattr(box, "conf", None)
            xyxy_attr = getattr(box, "xyxy", None)
            if conf_attr is None or xyxy_attr is None or len(conf_attr) == 0 or len(xyxy_attr) == 0:
                continue

            conf = _scalar(conf_attr[0])
            if not math.isfinite(conf) or conf < conf_threshold:
                continue

            raw_coords = xyxy_attr[0]
            if len(raw_coords) < 4:
                continue
            scalar_coords = [_scalar(v) for v in raw_coords[:4]]
            if not all(math.isfinite(v) for v in scalar_coords):
                continue
            coords = [round(v) for v in scalar_coords]

            cls_attr = getattr(box, "cls", None)
            cls_id = int(_scalar(cls_attr[0])) if cls_attr is not None and len(cls_attr) > 0 else 0
            class_name = _resolve_class_name(names, cls_id)

            detections.append(
                Detection(
                    class_name=class_name,
                    confidence=round(conf, 4),
                    risk_level=classify_risk(conf),
                    bbox=coords,
                )
            )

    detections.sort(key=lambda det: det.confidence, reverse=True)
    return detections


def annotate_pil_image(image: Image.Image, detections: list[Detection]) -> Image.Image:
    """Return a copy of the PIL image with bounding boxes and labels drawn."""
    annotated = image.convert("RGB").copy()
    draw = ImageDraw.Draw(annotated)

    for det in detections:
        if len(det.bbox) < 4:
            continue
        raw_x1, raw_y1, raw_x2, raw_y2 = det.bbox[:4]
        x1, x2 = sorted((raw_x1, raw_x2))
        y1, y2 = sorted((raw_y1, raw_y2))
        color = (239, 68, 68) if det.confidence > 0.90 else (245, 158, 11)
        draw.rectangle([x1, y1, x2, y2], outline=color, width=3)

        label = f"{det.class_name.upper()} ({det.confidence:.0%})"
        text_y = max(y1 - 16, 4)
        text_x = max(x1, 4)
        label_box = [text_x, text_y, text_x + len(label) * 7 + 8, text_y + 14]
        draw.rectangle(label_box, fill=color)
        draw.text((text_x + 4, text_y + 2), label, fill=(255, 255, 255))

    return annotated


def _validate_conf_threshold(threshold: float) -> float:
    if isinstance(threshold, bool) or not math.isfinite(threshold) or not (0.0 <= threshold <= 1.0):
        raise ValueError(f"conf_threshold must be between 0.0 and 1.0, got {threshold}")
    return float(threshold)


class SnakeDetectionService:
    """High-level detection service supporting images, videos, and live frames."""

    def __init__(
        self,
        model: Any = None,
        model_path: str | None = None,
        conf_threshold: float | None = None,
    ) -> None:
        self._model = model
        self.model_path = model_path or config.MODEL_PATH
        resolved_conf = config.CONF_THRESHOLD if conf_threshold is None else conf_threshold
        self.conf_threshold = _validate_conf_threshold(resolved_conf)

    @property
    def is_model_loaded(self) -> bool:
        """Return whether a YOLO model instance is currently loaded."""
        return self._model is not None

    def get_model(self) -> Any:
        """Lazily load and return the YOLO model instance."""
        if self._model is not None:
            return self._model

        if not Path(self.model_path).exists():
            raise FileNotFoundError(f"Model file not found: {self.model_path}")

        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError(
                "ultralytics is required to load YOLO models. "
                "Install dependencies with: pip install -r requirements.txt"
            ) from exc

        self._model = YOLO(self.model_path)
        return self._model

    def detect_pil_image(
        self,
        image: Image.Image,
        conf_threshold: float | None = None,
        image_format: str = "JPEG",
    ) -> ImageDetectionResult:
        """Run snake detection on a PIL Image and return structured results."""
        threshold = _validate_conf_threshold(
            self.conf_threshold if conf_threshold is None else conf_threshold
        )

        start = time.perf_counter()
        rgb_image = image.convert("RGB")
        model = self.get_model()
        raw_results = model(rgb_image, conf=threshold, verbose=False)
        model_names = getattr(model, "names", None)
        detections = parse_yolo_results(raw_results, threshold, model_names)

        annotated = annotate_pil_image(rgb_image, detections)
        buffer = io.BytesIO()
        annotated.save(buffer, format=image_format)

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        highest_conf = max((d.confidence for d in detections), default=0.0)
        risk_level = classify_risk(highest_conf) if detections else "NONE"

        return ImageDetectionResult(
            detections=detections,
            snake_detected=bool(detections),
            highest_confidence=highest_conf,
            risk_level=risk_level,
            processing_time_ms=elapsed_ms,
            image_width=rgb_image.width,
            image_height=rgb_image.height,
            annotated_image_bytes=buffer.getvalue(),
        )

    def detect_image_bytes(
        self,
        image_bytes: bytes,
        conf_threshold: float | None = None,
    ) -> ImageDetectionResult:
        """Decode image bytes and run snake detection."""
        if not image_bytes:
            raise ValueError("Image payload is empty")

        try:
            with Image.open(io.BytesIO(image_bytes)) as img:
                img.load()
                rgb_image = img.convert("RGB")
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValueError("Invalid or unsupported image file") from exc

        return self.detect_pil_image(rgb_image, conf_threshold=conf_threshold)

    def detect_image_file(
        self,
        image_path: str | Path,
        output_path: str | Path | None = None,
        conf_threshold: float | None = None,
    ) -> ImageDetectionResult:
        """Run detection on an image file on disk and optionally write annotated output."""
        path = Path(image_path)
        if not path.is_file():
            raise FileNotFoundError(f"Image file not found: {path}")

        result = self.detect_image_bytes(path.read_bytes(), conf_threshold=conf_threshold)
        if output_path is not None:
            out = Path(output_path)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(result.annotated_image_bytes)
        return result

    def detect_video_file(
        self,
        video_path: str | Path,
        output_path: str | Path | None = None,
        conf_threshold: float | None = None,
        frame_stride: int = 1,
    ) -> VideoDetectionResult:
        """Run snake detection across frames of a video file."""
        if isinstance(frame_stride, bool) or frame_stride < 1:
            raise ValueError(f"frame_stride must be >= 1, got {frame_stride}")

        threshold = _validate_conf_threshold(
            self.conf_threshold if conf_threshold is None else conf_threshold
        )
        path = Path(video_path)
        if not path.is_file():
            raise FileNotFoundError(f"Video file not found: {path}")

        try:
            import cv2
        except ImportError as exc:
            raise RuntimeError(
                "opencv-python is required for video detection. "
                "Install dependencies with: pip install -r requirements.txt"
            ) from exc

        cap = cv2.VideoCapture(str(path))
        if not cap.isOpened():
            cap.release()
            raise ValueError(f"Unable to open video file: {path}")

        writer = None
        frame_index = 0
        frames_processed = 0
        detections_found = 0
        peak_confidence = 0.0
        frame_detections: list[dict[str, Any]] = []

        try:
            if output_path is not None:
                out_path = Path(output_path)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                raw_fps = cap.get(cv2.CAP_PROP_FPS)
                fps = float(raw_fps) if isinstance(raw_fps, (int, float)) and math.isfinite(raw_fps) and raw_fps > 0 else 25.0
                raw_w = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
                width = int(raw_w) if isinstance(raw_w, (int, float)) and math.isfinite(raw_w) and raw_w > 0 else 640
                raw_h = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
                height = int(raw_h) if isinstance(raw_h, (int, float)) and math.isfinite(raw_h) and raw_h > 0 else 480
                fourcc = cv2.VideoWriter_fourcc(*"mp4v")
                writer = cv2.VideoWriter(str(out_path), fourcc, fps, (width, height))

            model = self.get_model()
            model_names = getattr(model, "names", None)
            start = time.perf_counter()

            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                if frame is None:
                    frame_index += 1
                    continue

                if frame_index % frame_stride == 0:
                    frames_processed += 1
                    raw_results = model(frame, conf=threshold, verbose=False)
                    detections = parse_yolo_results(raw_results, threshold, model_names)
                    if detections:
                        detections_found += len(detections)
                        frame_best = max(d.confidence for d in detections)
                        peak_confidence = max(peak_confidence, frame_best)
                        frame_detections.append(
                            {
                                "frame_index": frame_index,
                                "detections": [d.to_dict() for d in detections],
                            }
                        )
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

                if writer is not None:
                    writer.write(frame)

                frame_index += 1
        finally:
            cap.release()
            if writer is not None:
                writer.release()

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        risk_level = classify_risk(peak_confidence) if detections_found else "NONE"

        return VideoDetectionResult(
            frames_processed=frames_processed,
            detections_found=detections_found,
            peak_confidence=peak_confidence,
            risk_level=risk_level,
            processing_time_ms=elapsed_ms,
            output_video=str(output_path) if output_path is not None else None,
            frame_detections=frame_detections,
        )
