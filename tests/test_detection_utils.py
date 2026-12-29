import io
import json
import sys
import types
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

import snake_detector
from utils.detection import (
    Detection,
    SnakeDetectionService,
    annotate_pil_image,
    parse_yolo_results,
)


def _make_jpeg_bytes(width: int = 120, height: int = 90) -> bytes:
    img = Image.new("RGB", (width, height), color=(30, 80, 40))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _fake_model(detections_spec):
    """Create a callable mock YOLO model returning boxes from detections_spec."""
    boxes = [
        types.SimpleNamespace(
            conf=[conf],
            cls=[cls_id],
            xyxy=[bbox],
        )
        for cls_id, conf, bbox in detections_spec
    ]
    result = types.SimpleNamespace(boxes=boxes, names={0: "snake"})
    model = MagicMock(return_value=[result])
    model.names = {0: "snake"}
    return model


def test_parse_yolo_results_filters_and_sorts():
    boxes = [
        types.SimpleNamespace(conf=[0.82], cls=[0], xyxy=[[10, 10, 40, 40]]),
        types.SimpleNamespace(conf=[0.45], cls=[0], xyxy=[[0, 0, 10, 10]]),
        types.SimpleNamespace(conf=[0.95], cls=[0], xyxy=[[20, 20, 60, 60]]),
    ]
    raw = [types.SimpleNamespace(boxes=boxes, names={0: "cobra"})]

    parsed = parse_yolo_results(raw, conf_threshold=0.80)
    assert len(parsed) == 2
    assert parsed[0].confidence == 0.95
    assert parsed[0].risk_level == "HIGH RISK"
    assert parsed[0].class_name == "cobra"
    assert parsed[1].confidence == 0.82
    assert parsed[1].risk_level == "MEDIUM RISK"


def test_detect_image_bytes_returns_annotated_image_and_metadata():
    model = _fake_model([(0, 0.93, [15, 20, 95, 75])])
    service = SnakeDetectionService(model=model, conf_threshold=0.80)

    result = service.detect_image_bytes(_make_jpeg_bytes(160, 120))
    assert result.snake_detected is True
    assert result.highest_confidence == 0.93
    assert result.risk_level == "HIGH RISK"
    assert result.image_width == 160
    assert result.image_height == 120
    assert len(result.detections) == 1
    assert result.annotated_image_bytes.startswith(b"\xff\xd8")

    payload = result.to_dict()
    assert payload["detections_count"] == 1
    assert len(payload["safety_instructions"]) > 0


def test_detect_image_bytes_rejects_empty_and_invalid_bytes():
    service = SnakeDetectionService(model=_fake_model([]))

    with pytest.raises(ValueError, match="empty"):
        service.detect_image_bytes(b"")

    with pytest.raises(ValueError, match="Invalid"):
        service.detect_image_bytes(b"not-an-image")


def test_detect_image_file_writes_output(tmp_path):
    in_file = tmp_path / "input.jpg"
    out_file = tmp_path / "out" / "annotated.jpg"
    in_file.write_bytes(_make_jpeg_bytes())

    model = _fake_model([(0, 0.88, [5, 5, 50, 50])])
    service = SnakeDetectionService(model=model, conf_threshold=0.70)

    result = service.detect_image_file(in_file, output_path=out_file)
    assert result.snake_detected is True
    assert out_file.is_file()
    assert out_file.read_bytes().startswith(b"\xff\xd8")


def test_annotate_pil_image_handles_top_edge_boxes():
    img = Image.new("RGB", (100, 100), color=(0, 0, 0))
    det = Detection(class_name="snake", confidence=0.91, risk_level="HIGH RISK", bbox=[2, 2, 50, 50])
    annotated = annotate_pil_image(img, [det])
    assert annotated.size == (100, 100)


def test_detect_video_file_processes_frames_with_mocked_cv2(tmp_path):
    vid = tmp_path / "sample.mp4"
    vid.write_bytes(b"dummy")

    fake_frames = [(True, "frame0"), (True, "frame1"), (True, "frame2"), (False, None)]
    fake_cap = MagicMock()
    fake_cap.isOpened.return_value = True
    fake_cap.read.side_effect = fake_frames
    fake_cap.get.side_effect = [30.0, 640, 480]

    fake_cv2 = types.SimpleNamespace(
        CAP_PROP_FPS=5,
        CAP_PROP_FRAME_WIDTH=3,
        CAP_PROP_FRAME_HEIGHT=4,
        FONT_HERSHEY_SIMPLEX=0,
        VideoCapture=MagicMock(return_value=fake_cap),
        VideoWriter_fourcc=MagicMock(return_value=0),
        VideoWriter=MagicMock(),
        rectangle=MagicMock(),
        putText=MagicMock(),
    )

    model = _fake_model([(0, 0.94, [10, 10, 80, 80])])
    service = SnakeDetectionService(model=model, conf_threshold=0.80)

    with patch.dict(sys.modules, {"cv2": fake_cv2}):
        result = service.detect_video_file(vid, frame_stride=2)

    assert result.frames_processed == 2
    assert result.detections_found == 2
    assert result.peak_confidence == 0.94
    assert result.risk_level == "HIGH RISK"
    fake_cap.release.assert_called_once()


def test_cli_image_source_and_validate_config(tmp_path, capsys):
    img_path = tmp_path / "test.jpg"
    img_path.write_bytes(_make_jpeg_bytes())

    with patch("snake_detector.SnakeDetectionService") as mock_service_cls:
        mock_instance = mock_service_cls.return_value
        mock_instance.detect_image_file.return_value.snake_detected = False
        mock_instance.detect_image_file.return_value.to_dict.return_value = {
            "snake_detected": False,
            "detections_count": 0,
        }
        code = snake_detector.main(["--source", str(img_path), "--conf", "0.75"])
        assert code == 0
        captured = capsys.readouterr()
        parsed = json.loads(captured.out)
        assert parsed["detections_count"] == 0

    assert snake_detector.main(["--conf", "1.5"]) == 1


def test_service_validates_conf_and_releases_video_capture_on_model_error(tmp_path):
    with pytest.raises(ValueError, match="conf_threshold"):
        SnakeDetectionService(model=_fake_model([]), conf_threshold=1.2)

    vid = tmp_path / "sample.mp4"
    vid.write_bytes(b"dummy")

    fake_cap = MagicMock()
    fake_cap.isOpened.return_value = True
    fake_cv2 = types.SimpleNamespace(
        CAP_PROP_FPS=5,
        CAP_PROP_FRAME_WIDTH=3,
        CAP_PROP_FRAME_HEIGHT=4,
        VideoCapture=MagicMock(return_value=fake_cap),
    )

    service = SnakeDetectionService(model=None, model_path=str(tmp_path / "missing.pt"))
    with pytest.raises(ValueError, match="conf_threshold"):
        service.detect_video_file(vid, conf_threshold=-0.1)

    with patch.dict(sys.modules, {"cv2": fake_cv2}), pytest.raises(FileNotFoundError):
        service.detect_video_file(vid)

    fake_cap.release.assert_called_once()


def test_validate_conf_rejects_bool_and_nan_and_skips_incomplete_boxes():
    with pytest.raises(ValueError, match="conf_threshold"):
        SnakeDetectionService(model=_fake_model([]), conf_threshold=True)

    with pytest.raises(ValueError, match="conf_threshold"):
        SnakeDetectionService(model=_fake_model([]), conf_threshold=float("nan"))

    boxes = [
        types.SimpleNamespace(conf=[], cls=[0], xyxy=[[0, 0, 10, 10]]),
        types.SimpleNamespace(conf=[0.9], cls=[], xyxy=[[5, 5, 25, 25]]),
    ]
    parsed = parse_yolo_results([types.SimpleNamespace(boxes=boxes, names={0: "cobra"})], 0.5)
    assert len(parsed) == 1
    assert parsed[0].class_name == "cobra"
    assert parse_yolo_results(None, 0.5) == []

    # Inverted coordinates must not raise in Pillow rectangle rendering
    img = Image.new("RGB", (60, 60), color=(0, 0, 0))
    annotated = annotate_pil_image(
        img,
        [Detection(class_name="viper", confidence=0.92, risk_level="HIGH RISK", bbox=[40, 50, 10, 20])],
    )
    assert annotated.size == (60, 60)


def test_parse_yolo_results_skips_non_finite_and_rejects_bool_stride(tmp_path):
    from utils.detection import classify_risk

    assert classify_risk(float("nan")) == "LOW RISK"

    boxes = [
        types.SimpleNamespace(conf=[float("nan")], cls=[0], xyxy=[[10, 10, 40, 40]]),
        types.SimpleNamespace(conf=[0.91], cls=[0], xyxy=[[10, float("inf"), 40, 40]]),
        types.SimpleNamespace(conf=[0.92], cls=[0], xyxy=[[15, 15, 45, 45]]),
    ]
    parsed = parse_yolo_results([types.SimpleNamespace(boxes=boxes, names={0: "cobra"})], 0.5)
    assert len(parsed) == 1
    assert parsed[0].confidence == 0.92

    vid = tmp_path / "vid.mp4"
    vid.write_bytes(b"dummy")
    service = SnakeDetectionService(model=_fake_model([]))
    with pytest.raises(ValueError, match="frame_stride"):
        service.detect_video_file(vid, frame_stride=True)


def test_parse_yolo_results_resolves_sequence_class_names():
    boxes = [
        types.SimpleNamespace(conf=[0.91], cls=[1], xyxy=[[10, 10, 40, 40]]),
        types.SimpleNamespace(conf=[0.85], cls=[5], xyxy=[[15, 15, 45, 45]]),
    ]
    parsed = parse_yolo_results(
        [types.SimpleNamespace(boxes=boxes, names=["cobra", "viper"])],
        0.5,
    )
    assert [d.class_name for d in parsed] == ["viper", "snake"]

    parsed_default = parse_yolo_results(
        [types.SimpleNamespace(boxes=boxes[:1], names=None)],
        0.5,
        default_names=("python", "krait"),
    )
    assert parsed_default[0].class_name == "krait"


def test_detect_video_file_handles_nan_metadata_and_none_frames(tmp_path):
    vid = tmp_path / "nan_meta.mp4"
    out = tmp_path / "out.mp4"
    vid.write_bytes(b"dummy")

    frames = iter([(True, None), (False, None)])
    writer_calls = []

    class _Writer:
        def write(self, _frame):
            writer_calls.append(True)

        def release(self):
            pass

    fake_cap = MagicMock()
    fake_cap.isOpened.return_value = True
    fake_cap.get.side_effect = lambda _prop: float("nan")
    fake_cap.read.side_effect = lambda: next(frames)

    video_writer_args = []
    fake_cv2 = types.SimpleNamespace(
        CAP_PROP_FPS=5,
        CAP_PROP_FRAME_WIDTH=3,
        CAP_PROP_FRAME_HEIGHT=4,
        VideoCapture=lambda _p: fake_cap,
        VideoWriter_fourcc=lambda *a: 0,
        VideoWriter=lambda path, fourcc, fps, size: video_writer_args.append((fps, size)) or _Writer(),
    )

    service = SnakeDetectionService(model=_fake_model([]))
    with patch.dict(sys.modules, {"cv2": fake_cv2}):
        res = service.detect_video_file(vid, output_path=out)

    assert res.frames_processed == 0
    assert video_writer_args == [(25.0, (640, 480))]
    assert writer_calls == []
    fake_cap.release.assert_called_once()


def test_detect_image_bytes_propagates_missing_model_and_rejects_decompression_bomb(tmp_path):
    service = SnakeDetectionService(model=None, model_path=str(tmp_path / "missing.pt"))
    payload = _make_jpeg_bytes()

    with pytest.raises(FileNotFoundError, match="Model file not found"):
        service.detect_image_bytes(payload)

    with (
        patch("utils.detection.Image.open", side_effect=Image.DecompressionBombError("too large")),
        pytest.raises(ValueError, match="Invalid or unsupported image file"),
    ):
        service.detect_image_bytes(payload)


def test_parse_yolo_results_supports_string_class_keys():
    from utils.detection import parse_yolo_results

    box = types.SimpleNamespace(conf=[0.91], cls=[0], xyxy=[[1, 2, 30, 40]])
    res = types.SimpleNamespace(boxes=[box], names={"0": "viper"})
    detections = parse_yolo_results([res], conf_threshold=0.5)
    assert len(detections) == 1
    assert detections[0].class_name == "viper"
    assert detections[0].risk_level == "HIGH RISK"


