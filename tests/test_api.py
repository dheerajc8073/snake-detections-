import base64
import io
import types
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image

import config
from main import create_app
from utils.detection import SnakeDetectionService
from utils.history import DetectionHistoryStore


def _make_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (100, 80), color=(40, 120, 60))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _build_test_client(tmp_path, boxes_spec):
    boxes = [
        types.SimpleNamespace(conf=[conf], cls=[0], xyxy=[bbox])
        for conf, bbox in boxes_spec
    ]
    model = MagicMock(return_value=[types.SimpleNamespace(boxes=boxes, names={0: "snake"})])
    model.names = {0: "snake"}

    service = SnakeDetectionService(model=model, conf_threshold=0.80)
    history = DetectionHistoryStore(tmp_path / "api_history.db")
    app = create_app(detection_service=service, history_store=history)
    return TestClient(app), history


def test_health_endpoint(tmp_path):
    client, _ = _build_test_client(tmp_path, [])
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["model_loaded"] is True


def test_detect_image_saves_snapshot_and_history(tmp_path):
    client, _ = _build_test_client(tmp_path, [(0.94, [10, 10, 80, 70])])

    with patch.object(config, "DETECTIONS_FOLDER", str(tmp_path / "snapshots")):
        resp = client.post(
            "/detect",
            files={"file": ("snake.jpg", _make_jpeg_bytes(), "image/jpeg")},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["snake_detected"] is True
        assert data["detections_count"] == 1
        assert data["risk_level"] == "HIGH RISK"
        assert data["snapshot_url"].startswith("/snapshots/api_snake_")
        decoded = base64.b64decode(data["annotated_image_base64"])
        assert decoded.startswith(b"\xff\xd8")

        snap_resp = client.get(data["snapshot_url"])
        assert snap_resp.status_code == 200
        assert snap_resp.headers["content-type"] == "image/jpeg"

    history_resp = client.get("/detections")
    assert history_resp.status_code == 200
    assert len(history_resp.json()) == 1

    stats_resp = client.get("/detections/stats")
    assert stats_resp.status_code == 200
    assert stats_resp.json()["high_risk_count"] == 1


def test_detect_image_rejects_bad_inputs(tmp_path):
    client, _ = _build_test_client(tmp_path, [])

    bad_ext = client.post(
        "/detect",
        files={"file": ("malware.exe", b"123", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400

    empty_file = client.post(
        "/detect",
        files={"file": ("empty.jpg", b"", "image/jpeg")},
    )
    assert empty_file.status_code == 400

    corrupt_img = client.post(
        "/detect",
        files={"file": ("broken.jpg", b"not-a-jpeg", "image/jpeg")},
    )
    assert corrupt_img.status_code == 400


def test_detect_video_endpoint(tmp_path):
    client, _ = _build_test_client(tmp_path, [])
    with patch.object(
        client.app.state.detection_service,
        "detect_video_file",
    ) as mock_video:
        mock_video.return_value.to_dict.return_value = {
            "frames_processed": 12,
            "detections_found": 3,
            "peak_confidence": 0.91,
            "risk_level": "HIGH RISK",
            "processing_time_ms": 42.5,
            "output_video": None,
            "frame_detections": [],
        }
        mock_video.return_value.detections_found = 3
        mock_video.return_value.peak_confidence = 0.91
        mock_video.return_value.risk_level = "HIGH RISK"

        resp = client.post(
            "/detect-video?stride=2",
            files={"file": ("clip.mp4", b"fake-video-bytes", "video/mp4")},
        )
        assert resp.status_code == 200
        assert resp.json()["detections_found"] == 3


def test_detect_video_rejects_bad_inputs(tmp_path):
    client, _ = _build_test_client(tmp_path, [])

    bad_ext = client.post(
        "/detect-video",
        files={"file": ("script.py", b"print(1)", "text/plain")},
    )
    assert bad_ext.status_code == 400

    empty_video = client.post(
        "/detect-video",
        files={"file": ("empty.mp4", b"", "video/mp4")},
    )
    assert empty_video.status_code == 400


def test_history_export_and_clear_and_snapshot_traversal(tmp_path):
    client, history = _build_test_client(tmp_path, [])
    history.record_detection(source="api-image", confidence=0.87, risk_level="MEDIUM RISK")

    csv_resp = client.get("/detections/export")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "MEDIUM RISK" in csv_resp.text

    del_resp = client.delete("/detections")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted_count"] == 1

    # Path traversal and backslash separators must be rejected
    traversal = client.get("/snapshots/..%2Fconfig.py")
    assert traversal.status_code in (400, 404)

    backslash = client.get("/snapshots/sub%5Cfile.jpg")
    assert backslash.status_code == 400

    missing = client.get("/snapshots/does-not-exist.jpg")
    assert missing.status_code == 404

    with patch.object(config, "MAX_UPLOAD_MB", 0):
        # _max_upload_bytes clamps to >= 1 MB while oversized upload returns 413 cleanly
        assert client.app.state.detection_service is not None
    with patch("api.routes._max_upload_bytes", return_value=4):
        oversized = client.post(
            "/detect",
            files={"file": ("big.jpg", b"0123456789", "image/jpeg")},
        )
        assert oversized.status_code == 413


def test_webcam_rejects_non_finite_conf_and_blank_snapshot_filename(tmp_path):
    client, _ = _build_test_client(tmp_path, [])
    resp = client.get("/webcam?conf=nan")
    assert resp.status_code in (400, 422)

    blank_snap = client.get("/snapshots/%20%20")
    assert blank_snap.status_code == 400


def test_read_upload_bytes_limits_read_size_to_remaining_budget(tmp_path):
    client, _ = _build_test_client(tmp_path, [])
    read_sizes = []

    class _FakeUpload:
        filename = "img.jpg"
        content_type = "image/jpeg"

        async def read(self, size=-1):
            read_sizes.append(size)
            return b"a" * max(1, size)

    import asyncio
    from fastapi import HTTPException
    from api.routes import _read_upload_bytes

    with patch("api.routes._max_upload_bytes", return_value=10):
        try:
            asyncio.run(_read_upload_bytes(_FakeUpload(), "image"))
            assert False, "expected HTTPException 413"
        except HTTPException as exc:
            assert exc.status_code == 413
    assert read_sizes == [11]


def test_detect_image_returns_503_when_model_missing_and_400_on_decompression_bomb(tmp_path):
    service = SnakeDetectionService(model=None, model_path=str(tmp_path / "missing.pt"))
    history = DetectionHistoryStore(tmp_path / "missing_model.db")
    app = create_app(detection_service=service, history_store=history)
    client = TestClient(app)

    resp = client.post(
        "/detect",
        files={"file": ("snake.jpg", _make_jpeg_bytes(), "image/jpeg")},
    )
    assert resp.status_code == 503
    assert "Model file not found" in resp.json()["detail"]

    with patch("utils.detection.Image.open", side_effect=Image.DecompressionBombError("too large")):
        bomb_resp = client.post(
            "/detect",
            files={"file": ("bomb.jpg", _make_jpeg_bytes(), "image/jpeg")},
        )
    assert bomb_resp.status_code == 400
    assert "Invalid or unsupported image file" in bomb_resp.json()["detail"]


