"""Append-only JSONL trace used by the Runtime and Worker."""

from __future__ import annotations

import json
import os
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
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())


def read_trace(path: str | Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records
