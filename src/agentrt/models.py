"""Core data models and lifecycle rules for the v0.1 single-task runtime."""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass, field, fields
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AgentState(StrEnum):
    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    WAITING_IO = "WAITING_IO"
    RETRY_WAIT = "RETRY_WAIT"
    CANCELLED = "CANCELLED"
    BLOCKED = "BLOCKED"


ALLOWED_TRANSITIONS: dict[AgentState, frozenset[AgentState]] = {
    AgentState.PENDING: frozenset(
        {AgentState.READY, AgentState.BLOCKED, AgentState.CANCELLED}
    ),
    AgentState.READY: frozenset({AgentState.RUNNING, AgentState.CANCELLED}),
    AgentState.RUNNING: frozenset(
        {
            AgentState.WAITING_IO,
            AgentState.SUCCEEDED,
            AgentState.FAILED,
            AgentState.CANCELLED,
        }
    ),
    AgentState.WAITING_IO: frozenset(
        {AgentState.RUNNING, AgentState.FAILED, AgentState.CANCELLED}
    ),
    AgentState.FAILED: frozenset({AgentState.RETRY_WAIT, AgentState.CANCELLED}),
    AgentState.RETRY_WAIT: frozenset({AgentState.READY, AgentState.CANCELLED}),
    AgentState.BLOCKED: frozenset({AgentState.READY, AgentState.CANCELLED}),
    AgentState.SUCCEEDED: frozenset(),
    AgentState.CANCELLED: frozenset(),
}


class InvalidTransition(ValueError):
    """Raised when a caller requests a lifecycle transition not in the whitelist."""


def _require_non_empty_string(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _coerce_state(value: AgentState | str) -> AgentState:
    try:
        return AgentState(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid agent state: {value!r}") from exc


def ensure_transition(current: AgentState, target: AgentState | str) -> AgentState:
    target_state = _coerce_state(target)
    if target_state not in ALLOWED_TRANSITIONS[current]:
        raise InvalidTransition(
            f"illegal transition: {current.value} -> {target_state.value}"
        )
    return target_state


def _validate_json_object(name: str, value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be JSON serializable") from exc


def _reject_unknown_fields(model_name: str, data: dict[str, Any], model: type) -> None:
    known = {item.name for item in fields(model)}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ValueError(f"{model_name} contains unknown fields: {', '.join(unknown)}")


@dataclass(slots=True)
class Task:
    app_id: str
    role: str
    payload: dict[str, Any]
    task_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    state: AgentState = AgentState.PENDING
    deps: tuple[str, ...] = ()
    priority: int = 0
    prefix_key: str | None = None
    context_id: str | None = None
    estimated_time: float = 0.0
    retry_count: int = 0
    checkpoint_step: int = 0
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        _require_non_empty_string("task_id", self.task_id)
        _require_non_empty_string("app_id", self.app_id)
        _require_non_empty_string("role", self.role)
        _validate_json_object("payload", self.payload)
        self.state = _coerce_state(self.state)
        self.deps = tuple(self.deps)
        if any(not isinstance(dep, str) or not dep.strip() for dep in self.deps):
            raise ValueError("deps must contain non-empty task IDs")
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise ValueError("priority must be an integer")
        if self.prefix_key is not None:
            _require_non_empty_string("prefix_key", self.prefix_key)
        if self.context_id is not None:
            _require_non_empty_string("context_id", self.context_id)
        if (
            isinstance(self.estimated_time, bool)
            or not isinstance(self.estimated_time, (int, float))
            or not math.isfinite(self.estimated_time)
            or self.estimated_time < 0
        ):
            raise ValueError("estimated_time must be a finite non-negative number")
        self.estimated_time = float(self.estimated_time)
        if (
            isinstance(self.retry_count, bool)
            or not isinstance(self.retry_count, int)
            or self.retry_count < 0
        ):
            raise ValueError("retry_count must be a non-negative integer")
        if (
            isinstance(self.checkpoint_step, bool)
            or not isinstance(self.checkpoint_step, int)
            or self.checkpoint_step < 0
        ):
            raise ValueError("checkpoint_step must be a non-negative integer")
        _require_non_empty_string("created_at", self.created_at)

    def transition_to(self, target: AgentState | str) -> None:
        self.state = ensure_transition(self.state, target)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "app_id": self.app_id,
            "role": self.role,
            "payload": self.payload,
            "state": self.state.value,
            "deps": list(self.deps),
            "priority": self.priority,
            "prefix_key": self.prefix_key,
            "context_id": self.context_id,
            "estimated_time": self.estimated_time,
            "retry_count": self.retry_count,
            "checkpoint_step": self.checkpoint_step,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Task:
        if not isinstance(data, dict):
            raise ValueError("Task data must be a JSON object")
        _reject_unknown_fields("Task", data, cls)
        try:
            return cls(**data)
        except TypeError as exc:
            raise ValueError(f"invalid Task data: {exc}") from exc


@dataclass(slots=True)
class AgentControlBlock:
    task_id: str
    app_id: str
    role: str
    state: AgentState
    pid: int | None = None
    cgroup_path: str | None = None
    context_refs: tuple[str, ...] = ()
    mailbox_id: str = ""
    priority: int = 0
    resource_request: dict[str, Any] = field(default_factory=dict)
    retry_count: int = 0
    checkpoint_id: str | None = None

    def __post_init__(self) -> None:
        _require_non_empty_string("task_id", self.task_id)
        _require_non_empty_string("app_id", self.app_id)
        _require_non_empty_string("role", self.role)
        self.state = _coerce_state(self.state)
        if self.pid is not None:
            self._validate_pid(self.pid)
        if self.cgroup_path is not None:
            _require_non_empty_string("cgroup_path", self.cgroup_path)
        self.context_refs = tuple(self.context_refs)
        if any(
            not isinstance(context_ref, str) or not context_ref.strip()
            for context_ref in self.context_refs
        ):
            raise ValueError("context_refs must contain non-empty strings")
        if not self.mailbox_id:
            self.mailbox_id = self.task_id
        _require_non_empty_string("mailbox_id", self.mailbox_id)
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise ValueError("priority must be an integer")
        _validate_json_object("resource_request", self.resource_request)
        if (
            isinstance(self.retry_count, bool)
            or not isinstance(self.retry_count, int)
            or self.retry_count < 0
        ):
            raise ValueError("retry_count must be a non-negative integer")
        if self.checkpoint_id is not None:
            _require_non_empty_string("checkpoint_id", self.checkpoint_id)

    @staticmethod
    def _validate_pid(pid: int) -> None:
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            raise ValueError("pid must be a positive integer")

    @classmethod
    def from_task(cls, task: Task) -> AgentControlBlock:
        context_refs = (task.context_id,) if task.context_id else ()
        return cls(
            task_id=task.task_id,
            app_id=task.app_id,
            role=task.role,
            state=task.state,
            context_refs=context_refs,
            mailbox_id=task.task_id,
            priority=task.priority,
            retry_count=task.retry_count,
        )

    def attach_worker(self, pid: int, cgroup_path: str | None = None) -> None:
        self._validate_pid(pid)
        if cgroup_path is not None:
            _require_non_empty_string("cgroup_path", cgroup_path)
        self.pid = pid
        self.cgroup_path = cgroup_path

    def transition_to(self, target: AgentState | str) -> None:
        self.state = ensure_transition(self.state, target)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "app_id": self.app_id,
            "role": self.role,
            "state": self.state.value,
            "pid": self.pid,
            "cgroup_path": self.cgroup_path,
            "context_refs": list(self.context_refs),
            "mailbox_id": self.mailbox_id,
            "priority": self.priority,
            "resource_request": self.resource_request,
            "retry_count": self.retry_count,
            "checkpoint_id": self.checkpoint_id,
        }


@dataclass(slots=True)
class TaskResult:
    message_type: str
    task_id: str
    status: str
    worker_pid: int
    result: dict[str, Any] | None
    error: str | None
    started_at: str
    finished_at: str

    def __post_init__(self) -> None:
        if self.message_type != "TASK_RESULT":
            raise ValueError("message_type must be 'TASK_RESULT'")
        _require_non_empty_string("task_id", self.task_id)
        if self.status not in {AgentState.SUCCEEDED.value, AgentState.FAILED.value}:
            raise ValueError("status must be SUCCEEDED or FAILED")
        AgentControlBlock._validate_pid(self.worker_pid)
        if self.status == AgentState.SUCCEEDED.value:
            _validate_json_object("result", self.result)
            if self.error is not None:
                raise ValueError("a successful result cannot contain an error")
        else:
            _require_non_empty_string("error", self.error)
            if self.result is not None:
                raise ValueError("a failed result cannot contain a result object")
        _require_non_empty_string("started_at", self.started_at)
        _require_non_empty_string("finished_at", self.finished_at)

    @classmethod
    def success(
        cls,
        *,
        task_id: str,
        worker_pid: int,
        result: dict[str, Any],
        started_at: str | None = None,
        finished_at: str | None = None,
    ) -> TaskResult:
        return cls(
            message_type="TASK_RESULT",
            task_id=task_id,
            status=AgentState.SUCCEEDED.value,
            worker_pid=worker_pid,
            result=result,
            error=None,
            started_at=started_at or utc_now(),
            finished_at=finished_at or utc_now(),
        )

    @classmethod
    def failure(
        cls,
        *,
        task_id: str,
        worker_pid: int,
        error: str,
        started_at: str | None = None,
        finished_at: str | None = None,
    ) -> TaskResult:
        return cls(
            message_type="TASK_RESULT",
            task_id=task_id,
            status=AgentState.FAILED.value,
            worker_pid=worker_pid,
            result=None,
            error=error,
            started_at=started_at or utc_now(),
            finished_at=finished_at or utc_now(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "message_type": self.message_type,
            "task_id": self.task_id,
            "status": self.status,
            "worker_pid": self.worker_pid,
            "result": self.result,
            "error": self.error,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskResult:
        if not isinstance(data, dict):
            raise ValueError("TaskResult data must be a JSON object")
        _reject_unknown_fields("TaskResult", data, cls)
        try:
            return cls(**data)
        except TypeError as exc:
            raise ValueError(f"invalid TaskResult data: {exc}") from exc
