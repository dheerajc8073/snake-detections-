import logging
import os
import time
from datetime import datetime
from pathlib import Path

try:
    import winsound
except ImportError:  # Non-Windows platforms
    winsound = None

import requests

import config

logger = logging.getLogger("snake_detector")
last_alert = 0.0


def setup_logging():
    """Configure file and console logging using config settings."""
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


def classify_risk(confidence):
    """Return a human-readable risk label for a detection confidence."""
    if confidence > 0.90:
        return "HIGH RISK"
    if confidence > 0.80:
        return "MEDIUM RISK"
    return "LOW RISK"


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
        print("Telegram Message Error:", exc)
        logger.error("Telegram message error: %s", exc)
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
        print("Telegram Photo Error:", exc)
        logger.error("Telegram photo error: %s", exc)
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


def trigger_alert(frame, confidence, engine=None):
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

    analysis = f"""

🐍 SNAKE DETECTED

⚠️ Risk Level: {risk}

🎯 Confidence: {confidence:.0%}

📌 Safety Instructions:
• Stay away from snake
• Do not attempt handling
• Alert nearby people
• Contact wildlife rescue
• Maintain safe distance

"""

    print("\n" + "=" * 70)
    print("SNAKE ALERT")
    print("=" * 70)
    print(analysis)
    logger.warning("Snake detected | risk=%s confidence=%.2f", risk, confidence)

    telegram_sent = False
    if config.ENABLE_TELEGRAM_ALERT:
        telegram_message = (
            f"🚨 AI SNAKE ALERT 🚨\n\n"
            f"🎯 Detection Confidence: {confidence:.0%}\n\n"
            f"⚠️ Risk Level: {risk}\n\n"
            f"📍 Location: {config.LOCATION}\n\n"
            f"🕒 Time:\n"
            f"{datetime.now().strftime('%I:%M:%S %p')}\n\n"
            f"📌 Safety Instructions:\n"
            f"• Stay away from snake\n"
            f"• Do not attempt handling\n"
            f"• Alert nearby people\n"
            f"• Contact wildlife rescue\n\n"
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

    return True


def _draw_detections(frame, results):
    """Draw bounding boxes for all detections above threshold and return best confidence."""
    import cv2

    snake_detected = False
    best_conf = 0.0

    for result in results:
        for box in result.boxes:
            conf = float(box.conf[0])
            if conf < config.CONF_THRESHOLD:
                continue

            snake_detected = True
            best_conf = max(best_conf, conf)

            x1, y1, x2, y2 = map(int, box.xyxy[0])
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


def main():
    """Run the real-time camera snake detection loop."""
    import cv2
    import numpy as np
    import pyttsx3
    from ultralytics import YOLO

    setup_logging()
    config.create_directories()

    model = YOLO(config.MODEL_PATH)

    engine = None
    if config.ENABLE_VOICE_ALERT:
        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", config.VOICE_SPEED)
            engine.setProperty("volume", config.VOICE_VOLUME)
        except RuntimeError as exc:
            logger.warning("Could not initialize voice engine: %s", exc)
            engine = None

    cap = cv2.VideoCapture(config.CAMERA_INDEX)
    if not cap.isOpened():
        logger.error("Unable to open camera index %s", config.CAMERA_INDEX)
        raise RuntimeError(f"Unable to open camera index {config.CAMERA_INDEX}")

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

            frame = cv2.convertScaleAbs(frame, alpha=1.2, beta=15)
            frame = cv2.filter2D(frame, -1, kernel)

            results = model(frame, conf=config.CONF_THRESHOLD, verbose=False)
            snake_detected, best_conf = _draw_detections(frame, results)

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
                trigger_alert(frame, best_conf, engine=engine)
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

            cv2.imshow("🐍 AI Snake Emergency Detection System", frame)

            if (cv2.waitKey(1) & 0xFF) == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()
        print("\n✅ System Closed")
        logger.info("Snake detection system closed")


if __name__ == "__main__":
    main()
