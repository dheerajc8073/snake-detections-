from unittest.mock import patch

from fastapi.testclient import TestClient

import main as app_main
from utils.detection import SnakeDetectionService
from utils.history import DetectionHistoryStore


def test_create_app_without_frontend_dir_omits_root_dashboard(tmp_path):
    missing_dir = tmp_path / "missing_frontend"
    service = SnakeDetectionService(model=object())
    history = DetectionHistoryStore(tmp_path / "no_ui.db")

    with patch.object(app_main, "FRONTEND_DIR", missing_dir):
        app = app_main.create_app(detection_service=service, history_store=history)

    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 404
    assert client.get("/static/script.js").status_code == 404
