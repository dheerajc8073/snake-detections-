"""
🐍 Configuration Module for Snake Detection System

This module handles all configuration management using environment variables.
It provides a clean interface for accessing system settings.

Author: AI Snake Detection Team
Version: 1.0.0
"""

import logging
import math
import os
from pathlib import Path

from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

_logger = logging.getLogger(__name__)


def _get_bool(name: str, default: bool) -> bool:
    """Parse a boolean environment variable safely."""
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    """Parse an integer environment variable safely, falling back to default."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        _logger.warning("Invalid integer for %s=%r; using default %s", name, raw, default)
        return default


def _get_float(name: str, default: float) -> float:
    """Parse a finite float environment variable safely, falling back to default."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError:
        _logger.warning("Invalid float for %s=%r; using default %s", name, raw, default)
        return default
    if not math.isfinite(value):
        _logger.warning("Non-finite float for %s=%r; using default %s", name, raw, default)
        return default
    return value


# =========================================================
# PROJECT CONFIGURATION
# =========================================================

PROJECT_NAME = "AI Snake Detection System"
PROJECT_VERSION = "1.0.0"
PROJECT_DESCRIPTION = "Real-time snake detection using YOLOv8"

# =========================================================
# TELEGRAM CONFIGURATION
# =========================================================

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
"""Telegram Bot Token from @BotFather"""

TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
"""Your Telegram Chat ID"""

TELEGRAM_URL = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"
"""Telegram API Base URL"""

# =========================================================
# EMERGENCY CONFIGURATION
# =========================================================

EMERGENCY_CONTACT = os.getenv("EMERGENCY_CONTACT", "911")
"""Emergency Contact Number"""

LOCATION = os.getenv("LOCATION", "Unknown Location")
"""Location/Area Name"""

# =========================================================
# DETECTION CONFIGURATION
# =========================================================

CONF_THRESHOLD = _get_float("CONF_THRESHOLD", 0.80)
"""Confidence Threshold (0.0 - 1.0)
Higher values = more accurate but fewer detections
"""

ALERT_COOLDOWN = _get_int("ALERT_COOLDOWN", 120)
"""Alert Cooldown in Seconds
Prevents alert spam for same detection
"""

# =========================================================
# CAMERA CONFIGURATION
# =========================================================

CAMERA_WIDTH = _get_int("CAMERA_WIDTH", 1280)
"""Camera Frame Width in Pixels"""

CAMERA_HEIGHT = _get_int("CAMERA_HEIGHT", 720)
"""Camera Frame Height in Pixels"""

CAMERA_INDEX = _get_int("CAMERA_INDEX", 0)
"""Camera Index (0 = default webcam)"""

# =========================================================
# MODEL CONFIGURATION
# =========================================================

MODEL_PATH = os.getenv("MODEL_PATH", "./snake_model.pt")
"""Path to YOLOv8 Model File"""

# =========================================================
# OUTPUT & STORAGE CONFIGURATION
# =========================================================

DETECTIONS_FOLDER = os.getenv("DETECTIONS_FOLDER", "detections")
"""Folder to Save Detection Images"""

SAVE_DETECTIONS = _get_bool("SAVE_DETECTIONS", True)
"""Whether to Save Detection Images"""

LOGS_FOLDER = os.getenv("LOGS_FOLDER", "logs")
"""Folder for System Logs"""

HISTORY_DB_PATH = os.getenv("HISTORY_DB_PATH", "logs/detections.db")
"""Path to SQLite Detection History Database"""

# =========================================================
# ALERT CONFIGURATION
# =========================================================

ENABLE_VOICE_ALERT = _get_bool("ENABLE_VOICE_ALERT", True)
"""Enable Voice Alerts"""

ENABLE_SOUND_ALERT = _get_bool("ENABLE_SOUND_ALERT", True)
"""Enable Sound/Beep Alerts"""

ENABLE_TELEGRAM_ALERT = _get_bool("ENABLE_TELEGRAM_ALERT", True)
"""Enable Telegram Message Alerts"""

ENABLE_TELEGRAM_PHOTO = _get_bool("ENABLE_TELEGRAM_PHOTO", True)
"""Enable Telegram Photo Alerts"""

# =========================================================
# VOICE CONFIGURATION
# =========================================================

VOICE_SPEED = _get_int("VOICE_SPEED", 150)
"""Voice Speed (words per minute)"""

VOICE_VOLUME = _get_float("VOICE_VOLUME", 1.0)
"""Voice Volume (0.0 - 1.0)"""

# =========================================================
# DEBUG & LOGGING CONFIGURATION
# =========================================================

DEBUG = _get_bool("DEBUG", False)
"""Debug Mode (verbose output)"""

VERBOSE = _get_bool("VERBOSE", False)
"""Verbose Logging"""

# =========================================================
# API CONFIGURATION
# =========================================================

API_HOST = os.getenv("API_HOST", "0.0.0.0")
"""FastAPI Bind Host"""

API_PORT = _get_int("API_PORT", 8000)
"""FastAPI Bind Port"""

MAX_UPLOAD_MB = _get_int("MAX_UPLOAD_MB", 25)
"""Maximum Upload Size in Megabytes"""

# =========================================================
# UTILITY FUNCTIONS
# =========================================================


def create_directories():
    """Create necessary directories if they don't exist."""
    directories = [
        DETECTIONS_FOLDER,
        LOGS_FOLDER,
        "models",
    ]

    for directory in directories:
        Path(directory).mkdir(parents=True, exist_ok=True)


def validate_config():
    """Validate critical configuration settings."""
    errors = []

    telegram_needed = ENABLE_TELEGRAM_ALERT or ENABLE_TELEGRAM_PHOTO
    if telegram_needed:
        if not TELEGRAM_BOT_TOKEN or TELEGRAM_BOT_TOKEN == "your_bot_token_here":
            errors.append("❌ TELEGRAM_BOT_TOKEN not configured in .env file")

        if not TELEGRAM_CHAT_ID or TELEGRAM_CHAT_ID == "your_chat_id_here":
            errors.append("❌ TELEGRAM_CHAT_ID not configured in .env file")

    if not os.path.exists(MODEL_PATH):
        errors.append(f"❌ Model file not found: {MODEL_PATH}")

    if not (0.0 <= CONF_THRESHOLD <= 1.0):
        errors.append(
            f"❌ CONF_THRESHOLD must be between 0.0 and 1.0, got {CONF_THRESHOLD}"
        )

    if ALERT_COOLDOWN < 0:
        errors.append(
            f"❌ ALERT_COOLDOWN must be non-negative, got {ALERT_COOLDOWN}"
        )

    if CAMERA_WIDTH <= 0 or CAMERA_HEIGHT <= 0:
        errors.append(
            f"❌ CAMERA_WIDTH and CAMERA_HEIGHT must be positive, got {CAMERA_WIDTH}x{CAMERA_HEIGHT}"
        )

    if CAMERA_INDEX < 0:
        errors.append(
            f"❌ CAMERA_INDEX must be non-negative, got {CAMERA_INDEX}"
        )

    if VOICE_SPEED <= 0:
        errors.append(
            f"❌ VOICE_SPEED must be positive, got {VOICE_SPEED}"
        )

    if not (0.0 <= VOICE_VOLUME <= 1.0):
        errors.append(
            f"❌ VOICE_VOLUME must be between 0.0 and 1.0, got {VOICE_VOLUME}"
        )

    if not (1 <= API_PORT <= 65535):
        errors.append(f"❌ API_PORT must be between 1 and 65535, got {API_PORT}")

    if MAX_UPLOAD_MB <= 0:
        errors.append(f"❌ MAX_UPLOAD_MB must be positive, got {MAX_UPLOAD_MB}")

    return errors


def print_config():
    """Print current configuration (for debugging)."""
    print("\n" + "=" * 70)
    print("🐍 CURRENT CONFIGURATION")
    print("=" * 70)
    print(f"Project: {PROJECT_NAME} v{PROJECT_VERSION}")
    print("\n📷 Camera Configuration:")
    print(f"   Resolution: {CAMERA_WIDTH}x{CAMERA_HEIGHT}")
    print(f"   Camera Index: {CAMERA_INDEX}")
    print("\n🎯 Detection Configuration:")
    print(f"   Confidence Threshold: {CONF_THRESHOLD:.0%}")
    print(f"   Alert Cooldown: {ALERT_COOLDOWN}s")
    print("\n🚨 Alert Configuration:")
    print(f"   Voice Alert: {'Enabled' if ENABLE_VOICE_ALERT else 'Disabled'}")
    print(f"   Sound Alert: {'Enabled' if ENABLE_SOUND_ALERT else 'Disabled'}")
    print(f"   Telegram Alert: {'Enabled' if ENABLE_TELEGRAM_ALERT else 'Disabled'}")
    print(f"   Photo Upload: {'Enabled' if ENABLE_TELEGRAM_PHOTO else 'Disabled'}")
    print("\n📍 Location Details:")
    print(f"   Location: {LOCATION}")
    print(f"   Emergency Contact: {EMERGENCY_CONTACT}")
    print("\n💾 Storage Configuration:")
    print(f"   Detections Folder: {DETECTIONS_FOLDER}")
    print(f"   Logs Folder: {LOGS_FOLDER}")
    print(f"   Model Path: {MODEL_PATH}")
    print("\n🔧 System Configuration:")
    print(f"   Debug Mode: {'ON' if DEBUG else 'OFF'}")
    print(f"   Verbose Logging: {'ON' if VERBOSE else 'OFF'}")
    print("=" * 70 + "\n")


# =========================================================
# INITIALIZATION
# =========================================================

if __name__ == "__main__":
    create_directories()

    errors = validate_config()
    if errors:
        print("\n⚠️  CONFIGURATION VALIDATION ERRORS:\n")
        for error in errors:
            print(f"   {error}")
        print("\n   Please configure .env file properly.\n")
    else:
        print("\n✅ Configuration validation passed!\n")

    print_config()
