"""SQLite persistence for tasks, IPC, checkpoints, effects, and context blocks."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from agentrt.models import Task, utc_now


class DuplicateTaskError(ValueError):
    """Raised when a submission reuses an existing task ID."""


@dataclass(frozen=True, slots=True)
class TaskRecord:
    task: Task
    result: dict[str, Any] | None
    error: str | None
    updated_at: str


@dataclass(frozen=True, slots=True)
class MailboxMessage:
    message_id: int
    task_id: str
    sender: str
    kind: str
    payload: dict[str, Any]
    acked: bool
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.message_id,
            "task_id": self.task_id,
            "sender": self.sender,
            "kind": self.kind,
            "payload": self.payload,
            "acked": self.acked,
            "created_at": self.created_at,
        }


class TaskStore:
    """One SQLite database shared by the control plane and Worker processes."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).expanduser().resolve().parent.mkdir(
                parents=True, exist_ok=True
            )
        self._connection = sqlite3.connect(self.path, timeout=10.0)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA busy_timeout = 10000")
        if self.path != ":memory:":
            self._connection.execute("PRAGMA journal_mode = WAL")
            self._connection.execute("PRAGMA synchronous = NORMAL")
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        self._connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                task_id TEXT PRIMARY KEY,
                task_json TEXT NOT NULL,
                result_json TEXT,
                error TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS mailbox (
                message_id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                sender TEXT NOT NULL,
                kind TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                dedupe_key TEXT UNIQUE,
                acked INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_mailbox_unacked
                ON mailbox(task_id, acked, message_id);

            CREATE TABLE IF NOT EXISTS checkpoints (
                task_id TEXT NOT NULL,
                step INTEGER NOT NULL,
                output_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (task_id, step)
            );

            CREATE TABLE IF NOT EXISTS effects (
                effect_key TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                step INTEGER NOT NULL,
                tool TEXT NOT NULL,
                args_hash TEXT NOT NULL,
                result_json TEXT NOT NULL,
                committed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS context_blocks (
                block_id TEXT PRIMARY KEY,
                codec TEXT NOT NULL,
                raw_size INTEGER NOT NULL,
                stored_size INTEGER NOT NULL,
                content BLOB NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS context_refs (
                context_id TEXT NOT NULL,
                position INTEGER NOT NULL,
                block_id TEXT NOT NULL,
                PRIMARY KEY (context_id, position),
                FOREIGN KEY (block_id) REFERENCES context_blocks(block_id)
            );
            """
        )
        self._connection.commit()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> TaskStore:
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------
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
            raise DuplicateTaskError(f"task already exists: {task.task_id}") from exc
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

    def list_tasks(self) -> list[Task]:
        rows = self._connection.execute(
            "SELECT task_json FROM tasks ORDER BY rowid"
        ).fetchall()
        return [Task.from_dict(json.loads(row["task_json"])) for row in rows]

    def list_records(self) -> list[TaskRecord]:
        rows = self._connection.execute(
            "SELECT task_json, result_json, error, updated_at "
            "FROM tasks ORDER BY rowid"
        ).fetchall()
        return [self._record_from_row(row) for row in rows]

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
        return self._record_from_row(row) if row is not None else None

    @staticmethod
    def _record_from_row(row: sqlite3.Row) -> TaskRecord:
        return TaskRecord(
            task=Task.from_dict(json.loads(row["task_json"])),
            result=json.loads(row["result_json"]) if row["result_json"] else None,
            error=row["error"],
            updated_at=row["updated_at"],
        )

    # ------------------------------------------------------------------
    # Checkpoints and effect journal
    # ------------------------------------------------------------------
    def save_checkpoint(self, task_id: str, step: int, output: dict[str, Any]) -> None:
        self._connection.execute(
            """
            INSERT INTO checkpoints (task_id, step, output_json, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(task_id, step) DO UPDATE SET
                output_json = excluded.output_json,
                created_at = excluded.created_at
            """,
            (
                task_id,
                step,
                json.dumps(output, ensure_ascii=False, separators=(",", ":")),
                utc_now(),
            ),
        )
        self._connection.commit()

    def latest_checkpoint_step(self, task_id: str) -> int:
        row = self._connection.execute(
            "SELECT MAX(step) AS step FROM checkpoints WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        return int(row["step"] or 0)

    def get_checkpoint(self, task_id: str, step: int) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT output_json FROM checkpoints WHERE task_id = ? AND step = ?",
            (task_id, step),
        ).fetchone()
        return json.loads(row["output_json"]) if row else None

    def list_checkpoints(self, task_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT step, output_json, created_at FROM checkpoints "
            "WHERE task_id = ? ORDER BY step",
            (task_id,),
        ).fetchall()
        return [
            {
                "step": row["step"],
                "output": json.loads(row["output_json"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def record_effect(
        self,
        effect_key: str,
        task_id: str,
        step: int,
        tool: str,
        args_hash: str,
        result: dict[str, Any],
    ) -> None:
        self._connection.execute(
            """
            INSERT OR IGNORE INTO effects
                (effect_key, task_id, step, tool, args_hash, result_json, committed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                effect_key,
                task_id,
                step,
                tool,
                args_hash,
                json.dumps(result, ensure_ascii=False, separators=(",", ":")),
                utc_now(),
            ),
        )
        self._connection.commit()

    def get_effect(self, effect_key: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT result_json, task_id, step, tool, committed_at "
            "FROM effects WHERE effect_key = ?",
            (effect_key,),
        ).fetchone()
        if row is None:
            return None
        return {
            "result": json.loads(row["result_json"]),
            "task_id": row["task_id"],
            "step": row["step"],
            "tool": row["tool"],
            "committed_at": row["committed_at"],
        }

    def effect_count(self, task_id: str | None = None) -> int:
        if task_id is None:
            row = self._connection.execute("SELECT COUNT(*) AS n FROM effects").fetchone()
        else:
            row = self._connection.execute(
                "SELECT COUNT(*) AS n FROM effects WHERE task_id = ?", (task_id,)
            ).fetchone()
        return int(row["n"])

    # ------------------------------------------------------------------
    # Mailbox IPC
    # ------------------------------------------------------------------
    def send_message(
        self,
        task_id: str,
        sender: str,
        kind: str,
        payload: dict[str, Any],
        *,
        dedupe_key: str | None = None,
    ) -> int:
        if dedupe_key:
            existing = self._connection.execute(
                "SELECT message_id FROM mailbox WHERE dedupe_key = ?",
                (dedupe_key,),
            ).fetchone()
            if existing is not None:
                return int(existing["message_id"])
        cursor = self._connection.execute(
            """
            INSERT INTO mailbox
                (task_id, sender, kind, payload_json, dedupe_key, acked, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (
                task_id,
                sender,
                kind,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                dedupe_key,
                utc_now(),
            ),
        )
        self._connection.commit()
        return int(cursor.lastrowid)

    def receive_messages(
        self, task_id: str, *, limit: int = 50
    ) -> list[MailboxMessage]:
        if limit <= 0:
            raise ValueError("limit must be positive")
        rows = self._connection.execute(
            """
            SELECT message_id, task_id, sender, kind, payload_json, acked, created_at
            FROM mailbox
            WHERE task_id = ? AND acked = 0
            ORDER BY message_id
            LIMIT ?
            """,
            (task_id, limit),
        ).fetchall()
        return [
            MailboxMessage(
                message_id=row["message_id"],
                task_id=row["task_id"],
                sender=row["sender"],
                kind=row["kind"],
                payload=json.loads(row["payload_json"]),
                acked=bool(row["acked"]),
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def ack_message(self, message_id: int) -> None:
        cursor = self._connection.execute(
            "UPDATE mailbox SET acked = 1 WHERE message_id = ?",
            (message_id,),
        )
        if cursor.rowcount == 0:
            self._connection.rollback()
            raise KeyError(f"message not found: {message_id}")
        self._connection.commit()

    def mailbox_size(self, task_id: str) -> int:
        row = self._connection.execute(
            "SELECT COUNT(*) AS n FROM mailbox WHERE task_id = ? AND acked = 0",
            (task_id,),
        ).fetchone()
        return int(row["n"])

    # ------------------------------------------------------------------
    # Context blocks
    # ------------------------------------------------------------------
    def put_block(
        self,
        block_id: str,
        *,
        codec: str,
        raw_size: int,
        stored_size: int,
        content: bytes,
    ) -> None:
        self._connection.execute(
            """
            INSERT OR IGNORE INTO context_blocks
                (block_id, codec, raw_size, stored_size, content, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (block_id, codec, raw_size, stored_size, content, utc_now()),
        )
        self._connection.commit()

    def get_block(self, block_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT block_id, codec, raw_size, stored_size, content, created_at "
            "FROM context_blocks WHERE block_id = ?",
            (block_id,),
        ).fetchone()
        if row is None:
            return None
        return {
            "block_id": row["block_id"],
            "codec": row["codec"],
            "raw_size": row["raw_size"],
            "stored_size": row["stored_size"],
            "content": bytes(row["content"]),
            "created_at": row["created_at"],
        }

    def add_context_refs(self, context_id: str, block_ids: Iterable[str]) -> None:
        rows = [
            (context_id, position, block_id)
            for position, block_id in enumerate(block_ids)
        ]
        self._connection.executemany(
            """
            INSERT OR REPLACE INTO context_refs (context_id, position, block_id)
            VALUES (?, ?, ?)
            """,
            rows,
        )
        self._connection.commit()

    def list_context_blocks(self, context_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT b.block_id, b.codec, b.raw_size, b.stored_size, b.content
            FROM context_refs r
            JOIN context_blocks b ON b.block_id = r.block_id
            WHERE r.context_id = ?
            ORDER BY r.position
            """,
            (context_id,),
        ).fetchall()
        return [
            {
                "block_id": row["block_id"],
                "codec": row["codec"],
                "raw_size": row["raw_size"],
                "stored_size": row["stored_size"],
                "content": bytes(row["content"]),
            }
            for row in rows
        ]

    def context_stats(self) -> dict[str, Any]:
        row = self._connection.execute(
            """
            SELECT
                COALESCE(SUM(b.raw_size), 0) AS logical_bytes,
                COUNT(DISTINCT b.block_id) AS block_count,
                COUNT(*) AS ref_count
            FROM context_refs r
            JOIN context_blocks b ON b.block_id = r.block_id
            """
        ).fetchone()
        physical_row = self._connection.execute(
            "SELECT COALESCE(SUM(stored_size), 0) AS physical_bytes "
            "FROM context_blocks"
        ).fetchone()
        logical = int(row["logical_bytes"])
        physical = int(physical_row["physical_bytes"])
        return {
            "logical_bytes": logical,
            "physical_bytes": physical,
            "block_count": int(row["block_count"]),
            "ref_count": int(row["ref_count"]),
            "dedup_ratio": (logical / physical) if physical else 0.0,
            "compression_ratio": (logical / physical) if physical else 0.0,
        }
