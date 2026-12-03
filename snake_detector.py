import os
import time
from datetime import datetime

try:
    import winsound
except ImportError:  # Non-Windows platforms
    winsound = None

import config

last_alert = 0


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
        import requests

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
        return True
    except Exception as e:
        print("Telegram Message Error:", e)
        return False


def send_telegram_photo(filepath, caption):
    """Send a detection snapshot to the configured Telegram chat."""
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
        print("⚠️ Telegram credentials not configured; skipping photo alert")
        return False

    try:
        import requests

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
        return True
    except Exception as e:
        print("Telegram Photo Error:", e)
        return False


def trigger_alert(frame, confidence, engine=None):
    """Trigger local and Telegram alerts respecting the configured cooldown."""
    global last_alert

    now = time.time()
    if now - last_alert < config.ALERT_COOLDOWN:
        return False

    last_alert = now

    filename = None
    if config.SAVE_DETECTIONS:
        import cv2

        os.makedirs(config.DETECTIONS_FOLDER, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = os.path.join(config.DETECTIONS_FOLDER, f"snake_{ts}.jpg")
        cv2.imwrite(filename, frame)
        print("\n📸 Image Saved:", filename)

    if config.ENABLE_SOUND_ALERT and winsound is not None:
        winsound.Beep(1500, 1200)

    if config.ENABLE_VOICE_ALERT and engine is not None:
        engine.say("Warning! Snake detected nearby")
        engine.runAndWait()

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

    send_telegram_message(telegram_message)

    if filename is not None:
        send_telegram_photo(filename, "🚨 Snake Detection Image")

    print("\n✅ Telegram Alert Sent")
    return True


def main():
    """Run the real-time camera snake detection loop."""
    import cv2
    import numpy as np
    import pyttsx3
    from ultralytics import YOLO

    model = YOLO(config.MODEL_PATH)

    if config.SAVE_DETECTIONS:
        os.makedirs(config.DETECTIONS_FOLDER, exist_ok=True)

    engine = None
    if config.ENABLE_VOICE_ALERT:
        engine = pyttsx3.init()
        engine.setProperty("rate", 150)
        engine.setProperty("volume", 1.0)

    cap = cv2.VideoCapture(config.CAMERA_INDEX)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.CAMERA_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.CAMERA_HEIGHT)

    print("\n" + "=" * 70)
    print("🐍 AI SNAKE EMERGENCY SYSTEM STARTED")
    print("=" * 70)
    print("✅ Snake Detection Enabled")
    print("✅ Telegram Alerts Enabled")
    print("✅ Voice Warning Enabled")
    print("✅ Alarm Enabled\n")

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("❌ Camera Error")
                break

            frame = cv2.convertScaleAbs(frame, alpha=1.2, beta=15)
            kernel = np.array([
                [0, -1, 0],
                [-1, 5, -1],
                [0, -1, 0],
            ])
            frame = cv2.filter2D(frame, -1, kernel)

            results = model(frame, conf=config.CONF_THRESHOLD, verbose=False)

            snake_detected = False
            best_conf = 0.0

            for r in results:
                for box in r.boxes:
                    conf = float(box.conf[0])
                    if conf < config.CONF_THRESHOLD:
                        continue

                    if conf > best_conf:
                        best_conf = conf
                        snake_detected = True
                        x1, y1, x2, y2 = map(int, box.xyxy[0])

                        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 3)
                        cv2.putText(
                            frame,
                            f"SNAKE ({conf:.0%})",
                            (x1, y1 - 10),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.9,
                            (0, 0, 255),
                            2,
                        )

            cv2.rectangle(frame, (0, 0), (config.CAMERA_WIDTH, 60), (0, 0, 0), -1)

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


if __name__ == "__main__":
    main()
