"""Append-only JSONL trace used by the Runtime and Worker."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from agentrt.models import utc_now


class TraceWriter:
    def __init__(self, path: str | Path | None) -> None:
        self.path = str(path) if path else None
        if self.path:
            Path(self.path).expanduser().resolve().parent.mkdir(
                parents=True, exist_ok=True
            )

    def emit(self, event: str, **fields: Any) -> None:
        if not self.path:
            return
        record = {"ts": utc_now(), "event": event, **fields}
        with open(self.path, "a", encoding="utf-8") as handle:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                locked = False
                deadline = time.monotonic() + 10
                while not locked:
                    try:
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                        locked = True
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise TimeoutError(
                                f"timed out locking trace file: {self.path}"
                            )
                        time.sleep(0.01)
                try:
                    handle.seek(0, os.SEEK_END)
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                finally:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                try:
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                finally:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def read_trace(path: str | Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records
