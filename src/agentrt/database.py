"""Minimal SQLite persistence for the v0.1 single-task runtime."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentrt.models import Task, utc_now


class DuplicateTaskError(ValueError):
    """Raised when a submission reuses an existing task ID."""


@dataclass(frozen=True, slots=True)
class TaskRecord:
    task: Task
    result: dict[str, Any] | None
    error: str | None
    updated_at: str


class TaskStore:
    """Persist one Task snapshot and its final v0.1 result."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).expanduser().resolve().parent.mkdir(
                parents=True, exist_ok=True
            )
        self._connection = sqlite3.connect(self.path)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                task_id TEXT PRIMARY KEY,
                task_json TEXT NOT NULL,
                result_json TEXT,
                error TEXT,
                updated_at TEXT NOT NULL
            )
            """
        )
        self._connection.commit()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> TaskStore:
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.close()

    def create(self, task: Task) -> None:
        task_json = json.dumps(task.to_dict(), ensure_ascii=False, separators=(",", ":"))
        try:
            self._connection.execute(
                """
                INSERT INTO tasks (task_id, task_json, updated_at)
                VALUES (?, ?, ?)
                """,
                (task.task_id, task_json, utc_now()),
            )
        except sqlite3.IntegrityError as exc:
            self._connection.rollback()
            raise DuplicateTaskError(
                f"task already exists: {task.task_id}"
            ) from exc
        self._connection.commit()

    def save(self, task: Task) -> None:
        task_json = json.dumps(task.to_dict(), ensure_ascii=False, separators=(",", ":"))
        self._connection.execute(
            """
            INSERT INTO tasks (task_id, task_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(task_id) DO UPDATE SET
                task_json = excluded.task_json,
                updated_at = excluded.updated_at
            """,
            (task.task_id, task_json, utc_now()),
        )
        self._connection.commit()

    def get(self, task_id: str) -> Task | None:
        record = self.get_record(task_id)
        return record.task if record else None

    def set_result(
        self,
        task_id: str,
        result: dict[str, Any] | None,
        error: str | None = None,
    ) -> None:
        cursor = self._connection.execute(
            """
            UPDATE tasks
            SET result_json = ?, error = ?, updated_at = ?
            WHERE task_id = ?
            """,
            (
                json.dumps(result, ensure_ascii=False, separators=(",", ":"))
                if result is not None
                else None,
                error,
                utc_now(),
                task_id,
            ),
        )
        if cursor.rowcount == 0:
            self._connection.rollback()
            raise KeyError(f"task not found: {task_id}")
        self._connection.commit()

    def get_record(self, task_id: str) -> TaskRecord | None:
        row = self._connection.execute(
            """
            SELECT task_json, result_json, error, updated_at
            FROM tasks
            WHERE task_id = ?
            """,
            (task_id,),
        ).fetchone()
        if row is None:
            return None
        return TaskRecord(
            task=Task.from_dict(json.loads(row["task_json"])),
            result=json.loads(row["result_json"]) if row["result_json"] else None,
            error=row["error"],
            updated_at=row["updated_at"],
        )
