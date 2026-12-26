from fastapi.testclient import TestClient

from main import create_app
from utils.detection import SnakeDetectionService
from utils.history import DetectionHistoryStore


def test_dashboard_and_static_assets_served(tmp_path):
    app = create_app(
        detection_service=SnakeDetectionService(model=object()),
        history_store=DetectionHistoryStore(tmp_path / "ui_test.db"),
    )
    client = TestClient(app)

    home = client.get("/")
    assert home.status_code == 200
    assert "AI Snake Detection Monitor" in home.text
    assert "/static/script.js" in home.text

    css = client.get("/static/style.css")
    assert css.status_code == 200
    assert "--accent" in css.text

    js = client.get("/static/script.js")
    assert js.status_code == 200
    assert "/detect" in js.text
    assert "cameraInFlight" in js.text
    assert "els.webcamVideo.srcObject = null" in js.text
    assert "Array.isArray(data.detections)" in js.text
    assert "Failed to clear history" in js.text
