import argparse
import json
import logging
import math
import os
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import winsound
except ImportError:  # Non-Windows platforms
    winsound = None

import requests

import config
from utils.detection import (
    IMAGE_EXTENSIONS,
    SAFETY_INSTRUCTIONS,
    VIDEO_EXTENSIONS,
    SnakeDetectionService,
    classify_risk,
)
from utils.history import DetectionHistoryStore

logger = logging.getLogger("snake_detector")
last_alert = 0.0


def setup_logging():
    """Configure file logging using config settings."""
    level = logging.DEBUG if config.DEBUG or config.VERBOSE else logging.INFO
    logger.setLevel(level)

    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )

    try:
        Path(config.LOGS_FOLDER).mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(
            Path(config.LOGS_FOLDER) / "system.log",
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except OSError as exc:
        print(f"⚠️ Could not initialize file logging: {exc}")

    return logger


def _redact_telegram_token(exc):
    """Return an exception string with any configured Telegram bot token redacted."""
    message = str(exc)
    token = config.TELEGRAM_BOT_TOKEN
    if token:
        message = message.replace(token, "<REDACTED>")
    return message


def send_telegram_message(message):
    """Send a text alert to the configured Telegram chat."""
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
        print("⚠️ Telegram credentials not configured; skipping text alert")
        return False

    try:
        response = requests.post(
            f"{config.TELEGRAM_URL}/sendMessage",
            data={
                "chat_id": config.TELEGRAM_CHAT_ID,
                "text": message,
            },
            timeout=10,
        )
        response.raise_for_status()
        print("✅ Telegram Message Sent")
        logger.info("Telegram text alert sent")
        return True
    except requests.RequestException as exc:
        safe_err = _redact_telegram_token(exc)
        print("Telegram Message Error:", safe_err)
        logger.error("Telegram message error: %s", safe_err)
        return False


def send_telegram_photo(filepath, caption):
    """Send a detection snapshot to the configured Telegram chat."""
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
        print("⚠️ Telegram credentials not configured; skipping photo alert")
        return False

    try:
        with open(filepath, "rb") as photo:
            response = requests.post(
                f"{config.TELEGRAM_URL}/sendPhoto",
                data={
                    "chat_id": config.TELEGRAM_CHAT_ID,
                    "caption": caption,
                },
                files={"photo": photo},
                timeout=10,
            )
            response.raise_for_status()
        print("✅ Telegram Photo Sent")
        logger.info("Telegram photo alert sent: %s", filepath)
        return True
    except (OSError, requests.RequestException) as exc:
        safe_err = _redact_telegram_token(exc)
        print("Telegram Photo Error:", safe_err)
        logger.error("Telegram photo error: %s", safe_err)
        return False


def save_detection_frame(frame):
    """Save a detection snapshot to DETECTIONS_FOLDER with a unique timestamp."""
    import cv2

    os.makedirs(config.DETECTIONS_FOLDER, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    filename = os.path.join(config.DETECTIONS_FOLDER, f"snake_{ts}.jpg")
    if not cv2.imwrite(filename, frame):
        logger.error("Failed to write detection snapshot to %s", filename)
        return None
    print("\n📸 Image Saved:", filename)
    logger.info("Detection image saved: %s", filename)
    return filename


def trigger_alert(frame, confidence, engine=None, history_store=None):
    """Trigger local and Telegram alerts respecting the configured cooldown."""
    global last_alert

    now = time.time()
    if last_alert > 0 and now - last_alert < config.ALERT_COOLDOWN:
        return False

    last_alert = now

    filename = None
    if config.SAVE_DETECTIONS:
        filename = save_detection_frame(frame)

    if config.ENABLE_SOUND_ALERT and winsound is not None:
        try:
            winsound.Beep(1500, 1200)
        except RuntimeError as exc:
            logger.warning("Sound alert failed: %s", exc)

    if config.ENABLE_VOICE_ALERT and engine is not None:
        try:
            engine.say("Warning! Snake detected nearby")
            engine.runAndWait()
        except RuntimeError as exc:
            logger.warning("Voice alert failed: %s", exc)

    risk = classify_risk(confidence)
    instructions_block = "\n".join(f"• {item}" for item in SAFETY_INSTRUCTIONS)

    analysis = f"""

🐍 SNAKE DETECTED

⚠️ Risk Level: {risk}

🎯 Confidence: {confidence:.0%}

📌 Safety Instructions:
{instructions_block}

"""

    print("\n" + "=" * 70)
    print("SNAKE ALERT")
    print("=" * 70)
    print(analysis)
    logger.warning("Snake detected | risk=%s confidence=%.2f", risk, confidence)

    telegram_sent = False
    if config.ENABLE_TELEGRAM_ALERT:
        telegram_instructions = "\n".join(
            f"• {item}" for item in SAFETY_INSTRUCTIONS[:4]
        )
        telegram_message = (
            f"🚨 AI SNAKE ALERT 🚨\n\n"
            f"🎯 Detection Confidence: {confidence:.0%}\n\n"
            f"⚠️ Risk Level: {risk}\n\n"
            f"📍 Location: {config.LOCATION}\n\n"
            f"🕒 Time:\n"
            f"{datetime.now().strftime('%I:%M:%S %p')}\n\n"
            f"📌 Safety Instructions:\n"
            f"{telegram_instructions}\n\n"
            f"📞 Emergency Contact:\n"
            f"{config.EMERGENCY_CONTACT}"
        )
        telegram_sent = send_telegram_message(telegram_message) or telegram_sent

    if config.ENABLE_TELEGRAM_PHOTO and filename is not None:
        telegram_sent = (
            send_telegram_photo(filename, "🚨 Snake Detection Image") or telegram_sent
        )

    if telegram_sent:
        print("\n✅ Telegram Alert Sent")

    if history_store is not None:
        history_store.record_detection(
            source="webcam",
            confidence=confidence,
            risk_level=risk,
            detections_count=1,
            snapshot_path=filename,
            alert_sent=telegram_sent,
        )

    return True


def _draw_detections(frame, results, conf_threshold=None):
    """Draw bounding boxes for all detections above threshold and return best confidence."""
    import cv2

    if not results:
        return False, 0.0

    threshold = config.CONF_THRESHOLD if conf_threshold is None else conf_threshold
    snake_detected = False
    best_conf = 0.0

    for result in results:
        boxes = getattr(result, "boxes", None)
        if boxes is None:
            continue
        for box in boxes:
            conf_attr = getattr(box, "conf", None)
            xyxy_attr = getattr(box, "xyxy", None)
            if (
                conf_attr is None
                or xyxy_attr is None
                or len(conf_attr) == 0
                or len(xyxy_attr) == 0
            ):
                continue

            conf = float(conf_attr[0])
            if not math.isfinite(conf) or conf < threshold:
                continue

            raw_coords = xyxy_attr[0]
            if len(raw_coords) < 4:
                continue
            scalar_coords = [float(v) for v in raw_coords[:4]]
            if not all(math.isfinite(v) for v in scalar_coords):
                continue

            snake_detected = True
            best_conf = max(best_conf, conf)

            x1, y1, x2, y2 = map(int, scalar_coords)
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 3)
            label_y = max(y1 - 10, 20)
            cv2.putText(
                frame,
                f"SNAKE ({conf:.0%})",
                (x1, label_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (0, 0, 255),
                2,
            )

    return snake_detected, best_conf


def build_arg_parser():
    """Build the CLI argument parser for snake_detector.py."""
    parser = argparse.ArgumentParser(
        description="AI Snake Detection System (webcam, image, or video)"
    )
    parser.add_argument(
        "--source",
        default=str(config.CAMERA_INDEX),
        help="Camera index (e.g. 0) or path to an image/video file.",
    )
    parser.add_argument(
        "--conf",
        type=float,
        default=None,
        help="Override confidence threshold (0.0 - 1.0).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional output path when running on an image or video file.",
    )
    parser.add_argument(
        "--stride",
        type=int,
        default=1,
        help="Process every Nth frame when analyzing a video file.",
    )
    parser.add_argument(
        "--no-display",
        action="store_true",
        help="Run webcam monitoring without opening an OpenCV GUI window.",
    )
    parser.add_argument(
        "--validate-config",
        action="store_true",
        help="Validate environment/config settings and exit.",
    )
    return parser


def _run_camera_loop(camera_index, conf_threshold, no_display=False):
    """Run real-time detection on a camera stream."""
    import cv2
    import numpy as np
    import pyttsx3
    from ultralytics import YOLO

    model = YOLO(config.MODEL_PATH)
    history_store = DetectionHistoryStore()

    engine = None
    if config.ENABLE_VOICE_ALERT:
        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", config.VOICE_SPEED)
            engine.setProperty("volume", config.VOICE_VOLUME)
        except RuntimeError as exc:
            logger.warning("Could not initialize voice engine: %s", exc)
            engine = None

    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        cap.release()
        logger.error("Unable to open camera index %s", camera_index)
        raise RuntimeError(f"Unable to open camera index {camera_index}")

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.CAMERA_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.CAMERA_HEIGHT)

    print("\n" + "=" * 70)
    print("🐍 AI SNAKE EMERGENCY SYSTEM STARTED")
    print("=" * 70)
    print("✅ Snake Detection Enabled")
    print(
        f"{'✅' if config.ENABLE_TELEGRAM_ALERT else '⏭️'} Telegram Alerts "
        f"{'Enabled' if config.ENABLE_TELEGRAM_ALERT else 'Disabled'}"
    )
    print(
        f"{'✅' if config.ENABLE_VOICE_ALERT else '⏭️'} Voice Warning "
        f"{'Enabled' if config.ENABLE_VOICE_ALERT else 'Disabled'}"
    )
    print(
        f"{'✅' if config.ENABLE_SOUND_ALERT else '⏭️'} Alarm "
        f"{'Enabled' if config.ENABLE_SOUND_ALERT else 'Disabled'}\n"
    )

    kernel = np.array(
        [
            [0, -1, 0],
            [-1, 5, -1],
            [0, -1, 0],
        ]
    )

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("❌ Camera Error")
                logger.error("Camera frame read failed")
                break
            if frame is None:
                continue

            frame = cv2.convertScaleAbs(frame, alpha=1.2, beta=15)
            frame = cv2.filter2D(frame, -1, kernel)

            results = model(frame, conf=conf_threshold, verbose=False)
            snake_detected, best_conf = _draw_detections(
                frame, results, conf_threshold=conf_threshold
            )

            frame_width = frame.shape[1]
            cv2.rectangle(frame, (0, 0), (frame_width, 60), (0, 0, 0), -1)

            if snake_detected:
                cv2.putText(
                    frame,
                    "🚨 SNAKE DETECTED",
                    (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    1,
                    (0, 0, 255),
                    2,
                )
                trigger_alert(frame, best_conf, engine=engine, history_store=history_store)
            else:
                cv2.putText(
                    frame,
                    "🟢 Monitoring... No Snake Detected",
                    (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.9,
                    (0, 255, 0),
                    2,
                )

            if not no_display:
                cv2.imshow("🐍 AI Snake Emergency Detection System", frame)
                if (cv2.waitKey(1) & 0xFF) == ord("q"):
                    break
    finally:
        cap.release()
        if not no_display:
            cv2.destroyAllWindows()
        print("\n✅ System Closed")
        logger.info("Snake detection system closed")


def main(argv=None):
    """CLI entrypoint for webcam, image, or video snake detection."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    setup_logging()
    config.create_directories()

    if args.validate_config:
        errors = config.validate_config()
        if errors:
            for err in errors:
                print(err)
            return 1
        print("✅ Configuration validation passed!")
        return 0

    conf_threshold = (
        config.CONF_THRESHOLD if args.conf is None else args.conf
    )
    if not (0.0 <= conf_threshold <= 1.0):
        print(f"❌ --conf must be between 0.0 and 1.0, got {conf_threshold}")
        return 1
    if args.stride < 1:
        print(f"❌ --stride must be at least 1, got {args.stride}")
        return 1

    source = str(args.source).strip()
    if source.isascii() and source.isdigit():
        _run_camera_loop(
            camera_index=int(source),
            conf_threshold=conf_threshold,
            no_display=args.no_display,
        )
        return 0

    source_path = Path(source)
    if not source_path.exists():
        print(f"❌ Source file not found: {source_path}")
        return 1
    suffix = source_path.suffix.lower()
    service = SnakeDetectionService(conf_threshold=conf_threshold)

    if suffix in IMAGE_EXTENSIONS:
        try:
            result = service.detect_image_file(
                source_path,
                output_path=args.output,
                conf_threshold=conf_threshold,
            )
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            print(f"❌ Image detection failed: {exc}")
            return 1
        if result.snake_detected:
            DetectionHistoryStore().record_detection(
                source="image",
                confidence=result.highest_confidence,
                risk_level=result.risk_level,
                detections_count=len(result.detections),
                snapshot_path=args.output,
                alert_sent=False,
            )
        print(json.dumps(result.to_dict(), indent=2))
        return 0

    if suffix in VIDEO_EXTENSIONS:
        try:
            result = service.detect_video_file(
                source_path,
                output_path=args.output,
                conf_threshold=conf_threshold,
                frame_stride=args.stride,
            )
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            print(f"❌ Video detection failed: {exc}")
            return 1
        if result.detections_found > 0:
            DetectionHistoryStore().record_detection(
                source="video",
                confidence=result.peak_confidence,
                risk_level=result.risk_level,
                detections_count=result.detections_found,
                snapshot_path=result.output_video,
                alert_sent=False,
            )
        print(json.dumps(result.to_dict(), indent=2))
        return 0

    print(f"❌ Unsupported source: {source}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
