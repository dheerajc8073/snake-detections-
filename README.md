# 🐍 AI-Powered Snake Detection System

![YOLOv8](https://img.shields.io/badge/YOLOv8-002F6C?style=flat-square&logo=ultralytics&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)

> **Real-time Snake Detection, Emergency Alerts & Wildlife Safety Monitoring**

An intelligent snake detection system powered by **YOLOv8** for real-time identification through images, videos, and live webcam streams. Includes a **FastAPI REST API**, an **interactive web dashboard**, **SQLite detection history & CSV export**, and configurable **Telegram, voice, and sound alerts**.

---

## ✨ Features

- 🎯 **Real-Time Detection** - Instantly identify snakes in live webcam feeds (`snake_detector.py` & `/webcam`)
- 🖼️ **Multi-Source Support** - Scan images, video files, and live camera streams via Web UI, REST API, or CLI
- 🌐 **Interactive Web Dashboard** - Dark wildlife monitoring UI served at `http://localhost:8000`
- 🚨 **Multi-Channel Alerts** - Configurable Telegram text + snapshot alerts, voice warnings (`pyttsx3`), and alarm beeps
- 📊 **Analytics & Audit History** - Persistent SQLite detection history (`logs/detections.db`) with risk filtering and CSV export
- ⚙️ **Environment-Driven Config** - Safe `.env` configuration with `validate_config()` checks

---

## 🛠️ Tech Stack

| Component | Technology |
|-----------|-----------|
| **Detection Engine** | YOLOv8 (Ultralytics) & OpenCV / Pillow |
| **Backend API** | FastAPI + Uvicorn |
| **Frontend UI** | Vanilla HTML5, CSS3, JavaScript |
| **Persistence** | SQLite (`utils/history.py`) |
| **Alerts** | Telegram Bot API, `pyttsx3`, `winsound` |

---

## 🚀 Quick Start

### Prerequisites
- Python 3.11+
- pip
- Git

### Installation

```bash
# Clone the repository
git clone https://github.com/dheerajc8073/snake-detections-.git
cd snake-detections-

# Install dependencies
pip install -r requirements.txt

# Configure environment variables
cp .env.example .env
```

### Usage

**1. Web Dashboard & FastAPI Server:**
```bash
python main.py
# Open http://localhost:8000 in your browser
# Interactive API docs: http://localhost:8000/docs
```

**2. CLI Detector (Webcam, Image, or Video):**
```bash
# Validate configuration
python snake_detector.py --validate-config

# Live webcam monitoring
python snake_detector.py --source 0

# Detect on a single image
python snake_detector.py --source sample.jpg --output annotated.jpg --conf 0.80

# Detect on a video file (every 5th frame)
python snake_detector.py --source clip.mp4 --output out.mp4 --stride 5
```

**3. Via REST API:**
```bash
# Check service health
curl http://localhost:8000/health

# Upload an image for detection
curl -X POST "http://localhost:8000/detect" \
  -F "file=@snake.jpg"

# Upload a video for detection
curl -X POST "http://localhost:8000/detect-video?stride=5" \
  -F "file=@clip.mp4"

# Export detection history as CSV
curl http://localhost:8000/detections/export -o snake_detections.csv
```

---

## 📁 Project Structure

```
snake-detections-/
├── .github/workflows/ci.yml   # GitHub Actions CI (ruff + pytest)
├── api/
│   ├── __init__.py
│   ├── models.py              # Pydantic request/response schemas
│   └── routes.py              # FastAPI endpoints
├── frontend/
│   ├── index.html             # Web monitoring dashboard
│   ├── style.css
│   └── script.js
├── utils/
│   ├── __init__.py
│   ├── detection.py           # Reusable image/video detection service
│   └── history.py             # SQLite detection history & CSV export
├── tests/                     # Unit & API integration test suite
├── config.py                  # Environment configuration & validation
├── main.py                    # FastAPI & web dashboard entrypoint
├── snake_detector.py          # CLI & real-time webcam emergency loop
├── snake_model.pt             # Trained YOLOv8 snake detection weights
├── pyproject.toml             # Ruff & Pytest configuration
├── requirements.txt           # Full runtime dependencies
├── requirements-dev.txt       # Lightweight API & CI test dependencies
└── .env.example               # Environment variables template
```

---

## 🎯 API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Interactive web monitoring dashboard |
| `GET` | `/health` | System & model readiness check |
| `POST` | `/detect` | Image snake detection (`multipart/form-data`) |
| `POST` | `/detect-video` | Video snake detection with frame stride |
| `GET` | `/webcam` | MJPEG live camera stream (`multipart/x-mixed-replace`) |
| `GET` | `/detections` | List detection history (supports `risk_level` & `source` filters) |
| `GET` | `/detections/stats` | Aggregate counts, peak/average confidence |
| `GET` | `/detections/export` | Download history as CSV |
| `DELETE` | `/detections` | Clear detection history |
| `GET` | `/snapshots/{filename}` | Serve saved detection snapshot |

---

## 🧪 Testing & Linting

```bash
# Install lightweight test dependencies (for environments without GPU/CUDA)
pip install -r requirements-dev.txt

# Run linter
ruff check .

# Run test suite
pytest -v
```

---

## 🤝 Contributing

Contributions are welcome! Please follow these steps:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Run `ruff check .` and `pytest -v`
4. Commit changes (`git commit -m 'feat: add amazing feature'`)
5. Push to branch (`git push origin feature/amazing-feature`)
6. Open a Pull Request

---

## 📧 Contact & Support

- **Author:** [dheerajc8073](https://github.com/dheerajc8073)
- **Issues:** [Report a bug](https://github.com/dheerajc8073/snake-detections-/issues)

**Happy Snake Detecting! 🐍✨**
