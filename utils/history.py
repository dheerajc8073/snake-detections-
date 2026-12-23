"""SQLite-backed detection history store, analytics summary, and CSV export."""

from __future__ import annotations

import contextlib
import csv
import io
import math
import sqlite3
import threading
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import config


@dataclass
class DetectionRecord:
    """Single persisted snake detection event."""

    id: int
    created_at: str
    source: str
    confidence: float
    risk_level: str
    detections_count: int
    location: str
    snapshot_path: str | None
    alert_sent: bool

    def to_dict(self) -> dict[str, Any]:
        """Serialize detection record to a dictionary."""
        return asdict(self)


class DetectionHistoryStore:
    """Manage persistent snake detection events in SQLite."""

    _EXPORT_BATCH_SIZE = 5000

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path or config.HISTORY_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    @contextlib.contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS detections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    source TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    risk_level TEXT NOT NULL,
                    detections_count INTEGER NOT NULL DEFAULT 1,
                    location TEXT NOT NULL,
                    snapshot_path TEXT,
                    alert_sent INTEGER NOT NULL DEFAULT 0
                )
                """
            )

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> DetectionRecord:
        return DetectionRecord(
            id=int(row["id"]),
            created_at=str(row["created_at"]),
            source=str(row["source"]),
            confidence=float(row["confidence"]),
            risk_level=str(row["risk_level"]),
            detections_count=int(row["detections_count"]),
            location=str(row["location"]),
            snapshot_path=row["snapshot_path"],
            alert_sent=bool(row["alert_sent"]),
        )

    def record_detection(
        self,
        *,
        source: str,
        confidence: float,
        risk_level: str,
        detections_count: int = 1,
        location: str | None = None,
        snapshot_path: str | None = None,
        alert_sent: bool = False,
        created_at: str | None = None,
    ) -> DetectionRecord:
        """Persist a new detection event and return the created record."""
        if not isinstance(source, str) or not source.strip():
            raise ValueError("source must be a non-empty string")
        if not isinstance(risk_level, str) or not risk_level.strip():
            raise ValueError("risk_level must be a non-empty string")
        if isinstance(confidence, bool) or not math.isfinite(float(confidence)):
            raise ValueError(f"confidence must be a finite number, got {confidence!r}")
        if isinstance(detections_count, bool):
            raise ValueError("detections_count must be an integer, not bool")
        if created_at is not None and (not isinstance(created_at, str) or not created_at.strip()):
            raise ValueError("created_at must be a non-empty string")
        clean_source = source.strip()
        clean_risk = risk_level.strip().upper()
        clamped_conf = round(max(0.0, min(1.0, float(confidence))), 4)
        clamped_count = max(0, int(detections_count))
        timestamp = created_at.strip() if created_at is not None else datetime.now(UTC).isoformat()
        resolved_location = config.LOCATION if location is None else location

        with self._lock, self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO detections (
                    created_at,
                    source,
                    confidence,
                    risk_level,
                    detections_count,
                    location,
                    snapshot_path,
                    alert_sent
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp,
                    clean_source,
                    clamped_conf,
                    clean_risk,
                    clamped_count,
                    resolved_location,
                    snapshot_path,
                    1 if alert_sent else 0,
                ),
            )
            record_id = int(cursor.lastrowid)

        return DetectionRecord(
            id=record_id,
            created_at=timestamp,
            source=clean_source,
            confidence=clamped_conf,
            risk_level=clean_risk,
            detections_count=clamped_count,
            location=resolved_location,
            snapshot_path=snapshot_path,
            alert_sent=bool(alert_sent),
        )

    @staticmethod
    def _build_filter_clause(
        *,
        risk_level: str | None = None,
        source: str | None = None,
        max_id: int | None = None,
    ) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if isinstance(risk_level, str) and risk_level.strip():
            clauses.append("risk_level = ?")
            params.append(risk_level.strip().upper())

        if isinstance(source, str) and source.strip():
            clauses.append("source = ?")
            params.append(source.strip())

        if max_id is not None:
            clauses.append("id < ?")
            params.append(max_id)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where_sql, params

    def list_detections(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        risk_level: str | None = None,
        source: str | None = None,
    ) -> list[DetectionRecord]:
        """Return detection records ordered newest-first with optional filters."""
        if isinstance(limit, bool) or limit < 1:
            raise ValueError(f"limit must be >= 1, got {limit}")
        if isinstance(offset, bool) or offset < 0:
            raise ValueError(f"offset must be >= 0, got {offset}")

        where_sql, params = self._build_filter_clause(
            risk_level=risk_level,
            source=source,
        )
        query = (
            f"SELECT * FROM detections {where_sql} "
            "ORDER BY id DESC LIMIT ? OFFSET ?"
        )
        params.extend([limit, offset])

        with self._lock, self._connection() as conn:
            rows = conn.execute(query, params).fetchall()

        return [self._row_to_record(row) for row in rows]

    def get_stats(self) -> dict[str, Any]:
        """Compute summary statistics across all recorded detections."""
        with self._lock, self._connection() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_detections,
                    SUM(CASE WHEN risk_level = 'HIGH RISK' THEN 1 ELSE 0 END) AS high_risk_count,
                    SUM(CASE WHEN risk_level = 'MEDIUM RISK' THEN 1 ELSE 0 END) AS medium_risk_count,
                    SUM(CASE WHEN risk_level = 'LOW RISK' THEN 1 ELSE 0 END) AS low_risk_count,
                    AVG(confidence) AS average_confidence,
                    MAX(confidence) AS peak_confidence,
                    SUM(CASE WHEN alert_sent = 1 THEN 1 ELSE 0 END) AS alerts_sent_count,
                    MAX(created_at) AS latest_detection_at
                FROM detections
                """
            ).fetchone()

        total = int(row["total_detections"] or 0)
        return {
            "total_detections": total,
            "high_risk_count": int(row["high_risk_count"] or 0),
            "medium_risk_count": int(row["medium_risk_count"] or 0),
            "low_risk_count": int(row["low_risk_count"] or 0),
            "average_confidence": round(float(row["average_confidence"] or 0.0), 4),
            "peak_confidence": round(float(row["peak_confidence"] or 0.0), 4),
            "alerts_sent_count": int(row["alerts_sent_count"] or 0),
            "latest_detection_at": row["latest_detection_at"],
        }

    def clear_history(self) -> int:
        """Delete all recorded detections and return the number of deleted rows."""
        with self._lock, self._connection() as conn:
            cursor = conn.execute("DELETE FROM detections")
            return int(cursor.rowcount)

    @staticmethod
    def _escape_csv_cell(value: Any) -> Any:
        if isinstance(value, str) and (
            value[:1] in {"=", "+", "-", "@", "\t", "\r", "\n"}
            or value.lstrip(" \t\r\n")[:1] in {"=", "+", "-", "@"}
        ):
            return "'" + value
        return value

    def export_csv(
        self,
        *,
        risk_level: str | None = None,
        source: str | None = None,
    ) -> str:
        """Export recorded detection records as a CSV string."""
        fieldnames = [
            "id",
            "created_at",
            "source",
            "confidence",
            "risk_level",
            "detections_count",
            "location",
            "snapshot_path",
            "alert_sent",
        ]
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=fieldnames)
        writer.writeheader()
        last_id: int | None = None
        batch_size = max(1, int(self._EXPORT_BATCH_SIZE))
        with self._lock, self._connection() as conn:
            while True:
                where_sql, params = self._build_filter_clause(
                    risk_level=risk_level,
                    source=source,
                    max_id=last_id,
                )
                query = (
                    f"SELECT * FROM detections {where_sql} "
                    "ORDER BY id DESC LIMIT ?"
                )
                params.append(batch_size)
                rows = conn.execute(query, params).fetchall()
                if not rows:
                    break
                for row in rows:
                    record = self._row_to_record(row)
                    escaped = {k: self._escape_csv_cell(v) for k, v in record.to_dict().items()}
                    writer.writerow(escaped)
                if len(rows) < batch_size:
                    break
                last_id = int(rows[-1]["id"])
        return buffer.getvalue()
