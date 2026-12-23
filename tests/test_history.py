import csv
import io
from unittest.mock import patch

import pytest

import config
import snake_detector
from utils.history import DetectionHistoryStore


def test_record_list_and_filter_detections(tmp_path):
    store = DetectionHistoryStore(tmp_path / "detections.db")
    r1 = store.record_detection(
        source="webcam",
        confidence=0.95,
        risk_level="HIGH RISK",
        detections_count=2,
        location="North Gate",
        snapshot_path="detections/s1.jpg",
        alert_sent=True,
    )
    r2 = store.record_detection(
        source="image",
        confidence=0.84,
        risk_level="MEDIUM RISK",
        detections_count=1,
        location="Garden",
        snapshot_path=None,
        alert_sent=False,
    )

    all_records = store.list_detections()
    assert [r.id for r in all_records] == [r2.id, r1.id]

    high_only = store.list_detections(risk_level="high risk")
    assert len(high_only) == 1
    assert high_only[0].id == r1.id

    image_only = store.list_detections(source="image")
    assert len(image_only) == 1
    assert image_only[0].id == r2.id


def test_stats_and_csv_export_and_clear(tmp_path):
    store = DetectionHistoryStore(tmp_path / "detections.db")
    empty_stats = store.get_stats()
    assert empty_stats["total_detections"] == 0
    assert empty_stats["average_confidence"] == 0.0

    store.record_detection(
        source="webcam",
        confidence=0.92,
        risk_level="HIGH RISK",
        alert_sent=True,
    )
    store.record_detection(
        source="image",
        confidence=0.76,
        risk_level="LOW RISK",
        alert_sent=False,
    )

    stats = store.get_stats()
    assert stats["total_detections"] == 2
    assert stats["high_risk_count"] == 1
    assert stats["medium_risk_count"] == 0
    assert stats["low_risk_count"] == 1
    assert stats["alerts_sent_count"] == 1
    assert stats["peak_confidence"] == 0.92
    assert stats["average_confidence"] == 0.84
    assert stats["latest_detection_at"] is not None

    csv_text = store.export_csv()
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 2
    assert rows[0]["source"] == "image"

    deleted = store.clear_history()
    assert deleted == 2
    assert store.get_stats()["total_detections"] == 0


def test_list_detections_validates_pagination(tmp_path):
    store = DetectionHistoryStore(tmp_path / "detections.db")
    with pytest.raises(ValueError, match="limit"):
        store.list_detections(limit=0)
    with pytest.raises(ValueError, match="offset"):
        store.list_detections(offset=-1)


def test_trigger_alert_records_to_history_store(tmp_path):
    snake_detector.last_alert = 0
    store = DetectionHistoryStore(tmp_path / "alert.db")

    with (
        patch.object(config, "SAVE_DETECTIONS", False),
        patch.object(config, "ENABLE_SOUND_ALERT", False),
        patch.object(config, "ENABLE_VOICE_ALERT", False),
        patch.object(config, "ENABLE_TELEGRAM_ALERT", False),
        patch.object(config, "ENABLE_TELEGRAM_PHOTO", False),
    ):
        assert snake_detector.trigger_alert(
            frame=object(),
            confidence=0.94,
            history_store=store,
        )

    records = store.list_detections()
    assert len(records) == 1
    assert records[0].risk_level == "HIGH RISK"
    assert records[0].source == "webcam"


def test_csv_export_escapes_formula_prefixes_and_concurrent_writes(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    store = DetectionHistoryStore(tmp_path / "concurrent.db")
    store.record_detection(
        source="api-image",
        confidence=0.91,
        risk_level="HIGH RISK",
        location="=CMD('calc')",
        snapshot_path="+evil",
    )

    csv_text = store.export_csv()
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert rows[0]["location"] == "'=CMD('calc')"
    assert rows[0]["snapshot_path"] == "'+evil"

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(
            pool.map(
                lambda i: store.record_detection(
                    source="webcam",
                    confidence=0.85,
                    risk_level="MEDIUM RISK",
                    location=f"Zone-{i}",
                ),
                range(8),
            )
        )

    assert store.get_stats()["total_detections"] == 9

    # Leading-space formula injection and filtered CSV export
    store.record_detection(
        source="video",
        confidence=0.95,
        risk_level="HIGH RISK",
        location="  =SUM(A1)",
    )
    filtered_csv = store.export_csv(risk_level="HIGH RISK", source="video")
    filtered_rows = list(csv.DictReader(io.StringIO(filtered_csv)))
    assert len(filtered_rows) == 1
    assert filtered_rows[0]["location"] == "'  =SUM(A1)"
    assert len(store.list_detections(risk_level="   ", source="")) == 10


def test_record_detection_validates_and_clamps_confidence_and_count(tmp_path):
    store = DetectionHistoryStore(tmp_path / "bounds.db")
    with pytest.raises(ValueError, match="finite"):
        store.record_detection(source="webcam", confidence=float("nan"), risk_level="LOW RISK")
    with pytest.raises(ValueError, match="not bool"):
        store.record_detection(source="webcam", confidence=0.5, risk_level="LOW RISK", detections_count=True)

    rec = store.record_detection(
        source="image",
        confidence=1.4,
        risk_level="HIGH RISK",
        detections_count=-3,
    )
    assert rec.confidence == 1.0
    assert rec.detections_count == 0


def test_history_rejects_blank_source_risk_and_boolean_pagination(tmp_path):
    store = DetectionHistoryStore(tmp_path / "strict.db")
    with pytest.raises(ValueError, match="source"):
        store.record_detection(source="   ", confidence=0.8, risk_level="LOW RISK")
    with pytest.raises(ValueError, match="risk_level"):
        store.record_detection(source="webcam", confidence=0.8, risk_level="  ")

    rec = store.record_detection(source=" webcam ", confidence=0.85, risk_level=" medium risk ")
    assert rec.source == "webcam"
    assert rec.risk_level == "MEDIUM RISK"

    with pytest.raises(ValueError, match="limit"):
        store.list_detections(limit=True)
    with pytest.raises(ValueError, match="offset"):
        store.list_detections(offset=False)


def test_export_csv_multi_batch_keyset_and_created_at_validation(tmp_path):
    store = DetectionHistoryStore(tmp_path / "batch_export.db")

    with pytest.raises(ValueError, match="created_at"):
        store.record_detection(
            source="webcam",
            confidence=0.9,
            risk_level="HIGH RISK",
            created_at="   ",
        )

    created_ids = [
        store.record_detection(
            source="api-image" if i % 2 == 0 else "webcam",
            confidence=0.81 + i * 0.02,
            risk_level="HIGH RISK" if i >= 3 else "MEDIUM RISK",
            created_at=f" 2026-01-0{i + 1}T00:00:00+00:00 ",
        ).id
        for i in range(5)
    ]

    with patch.object(store, "_EXPORT_BATCH_SIZE", 2):
        full_csv = store.export_csv()
        full_rows = list(csv.DictReader(io.StringIO(full_csv)))
        assert [int(r["id"]) for r in full_rows] == list(reversed(created_ids))
        assert full_rows[0]["created_at"] == "2026-01-05T00:00:00+00:00"

        filtered_csv = store.export_csv(source="api-image")
        filtered_rows = list(csv.DictReader(io.StringIO(filtered_csv)))
        assert [int(r["id"]) for r in filtered_rows] == [created_ids[4], created_ids[2], created_ids[0]]


def test_store_closes_sqlite_connections_after_operations_and_errors(tmp_path):
    import sqlite3

    db_path = tmp_path / "closed_conns.db"
    opened_connections = []
    orig_connect = DetectionHistoryStore._connect

    def tracked_connect(self):
        conn = orig_connect(self)
        opened_connections.append(conn)
        return conn

    with patch.object(DetectionHistoryStore, "_connect", tracked_connect):
        store = DetectionHistoryStore(db_path)
        store.record_detection(source="webcam", confidence=0.91, risk_level="HIGH RISK")
        store.list_detections()
        store.get_stats()
        store.export_csv()
        store.clear_history()

        with pytest.raises(RuntimeError, match="boom"), store._connection():
            raise RuntimeError("boom")

    assert len(opened_connections) == 7
    for conn in opened_connections:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            conn.execute("SELECT 1")

    db_path.unlink()



