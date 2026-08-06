from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


class JobStore:
    def __init__(self, path: str | Path = "data/platform.db") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init()

    def _connect(self):
        connection = sqlite3.connect(self.path, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        return connection

    def _init(self) -> None:
        with self._connect() as conn:
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, status TEXT NOT NULL, payload TEXT NOT NULL,
                result TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS schedules (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, interval_minutes INTEGER NOT NULL,
                payload TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
                next_run TEXT NOT NULL, created_at TEXT NOT NULL
            );
            """)

    def create_job(self, payload: dict[str, Any]) -> str:
        job_id = uuid.uuid4().hex[:12]
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            conn.execute("INSERT INTO jobs VALUES (?, ?, ?, NULL, NULL, ?, ?)", (job_id, "queued", json.dumps(payload), now, now))
        return job_id

    def update_job(self, job_id: str, status: str, result: dict[str, Any] | None = None, error: str | None = None) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE jobs SET status=?, result=?, error=?, updated_at=? WHERE id=?", (status, json.dumps(result, ensure_ascii=False) if result is not None else None, error, now, job_id))

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["payload"] = json.loads(result["payload"])
        result["result"] = json.loads(result["result"]) if result["result"] else None
        return result

    def list_jobs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self.get_job(row["id"]) for row in rows]

    def create_schedule(self, name: str, interval_minutes: int, payload: dict[str, Any]) -> str:
        schedule_id = uuid.uuid4().hex[:12]
        now = datetime.now()
        with self._lock, self._connect() as conn:
            conn.execute("INSERT INTO schedules VALUES (?, ?, ?, ?, 1, ?, ?)", (schedule_id, name, interval_minutes, json.dumps(payload), (now + timedelta(minutes=interval_minutes)).isoformat(timespec="seconds"), now.isoformat(timespec="seconds")))
        return schedule_id

    def list_schedules(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM schedules ORDER BY created_at DESC").fetchall()
        return [dict(row) for row in rows]

    def due_schedules(self, now: datetime | None = None) -> list[dict[str, Any]]:
        now = now or datetime.now()
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM schedules WHERE enabled=1 AND next_run<=?", (now.isoformat(timespec="seconds"),)).fetchall()
        return [dict(row) for row in rows]

    def bump_schedule(self, schedule_id: str, interval_minutes: int) -> None:
        next_run = (datetime.now() + timedelta(minutes=interval_minutes)).isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE schedules SET next_run=? WHERE id=?", (next_run, schedule_id))
