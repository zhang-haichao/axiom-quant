from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Callable

from .storage import JobStore


class SchedulerService:
    def __init__(self, store: JobStore, submit: Callable[[dict], str], poll_seconds: int = 20) -> None:
        self.store = store
        self.submit = submit
        self.poll_seconds = poll_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="axiom-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _loop(self) -> None:
        while not self._stop.wait(self.poll_seconds):
            for schedule in self.store.due_schedules(datetime.now()):
                payload = __import__("json").loads(schedule["payload"])
                self.submit(payload)
                self.store.bump_schedule(schedule["id"], int(schedule["interval_minutes"]))

