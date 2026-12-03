"""Minimal ``agentctl`` command for submitting and running one task."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

from agentrt.database import TaskStore
from agentrt.models import AgentState, Task, TaskResult


def _default_worker_command() -> list[str]:
    return [sys.executable, "-m", "agentrt.worker"]


def _worker_environment() -> dict[str, str]:
    environment = os.environ.copy()
    source_root = str(Path(__file__).resolve().parents[1])
    existing = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        f"{source_root}{os.pathsep}{existing}" if existing else source_root
    )
    return environment


def _mark_failed(store: TaskStore, task: Task, error: str) -> Task:
    if task.state == AgentState.RUNNING:
        task.transition_to(AgentState.FAILED)
    store.save(task)
    store.set_result(task.task_id, None, error)
    return task


def _mark_cancelled(store: TaskStore, task: Task, error: str) -> Task:
    if task.state == AgentState.RUNNING:
        task.transition_to(AgentState.CANCELLED)
    store.save(task)
    store.set_result(task.task_id, None, error)
    return task


def _parse_worker_result(
    *,
    task_id: str,
    returncode: int,
    stdout: str,
    stderr: str,
) -> tuple[TaskResult | None, str | None]:
    if not stdout.strip():
        detail = stderr.strip()
        suffix = f": {detail}" if detail else ""
        return (
            None,
            f"worker exited with code {returncode} without a valid TASK_RESULT{suffix}",
        )
    try:
        data: Any = json.loads(stdout)
    except json.JSONDecodeError as exc:
        return (
            None,
            f"worker exited with invalid JSON: {exc.msg} (code {returncode})",
        )
    try:
        result = TaskResult.from_dict(data)
    except (TypeError, ValueError) as exc:
        return None, f"worker returned an invalid TASK_RESULT: {exc}"
    if result.task_id != task_id:
        return (
            None,
            "worker returned a TASK_RESULT for a different task: "
            f"{result.task_id}",
        )
    if result.worker_pid == os.getpid():
        return None, "worker PID must differ from the Runtime PID"
    if returncode != 0:
        error = result.error or f"worker exited with code {returncode}"
        return None, error
    return result, None


def run_task(
    store: TaskStore,
    task_id: str,
    *,
    worker_command: Sequence[str] | None = None,
    timeout_seconds: float = 30.0,
) -> Task:
    """Advance one task through READY, RUNNING, and a terminal state."""

    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    task = store.get(task_id)
    if task is None:
        raise KeyError(f"task not found: {task_id}")
    if task.state != AgentState.PENDING:
        raise ValueError(f"task {task_id} is not runnable from {task.state.value}")

    task.transition_to(AgentState.READY)
    store.save(task)
    task.transition_to(AgentState.RUNNING)
    store.save(task)

    command = list(worker_command or _default_worker_command())
    try:
        completed = subprocess.run(
            command,
            input=json.dumps(task.to_dict(), ensure_ascii=False),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            env=_worker_environment(),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _mark_failed(
            store,
            task,
            f"worker timed out after {timeout_seconds:g} seconds",
        )
    except KeyboardInterrupt:
        return _mark_cancelled(store, task, "task cancelled by user")
    except OSError as exc:
        return _mark_failed(store, task, f"worker could not start: {exc}")

    result, envelope_error = _parse_worker_result(
        task_id=task.task_id,
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )
    if envelope_error is not None or result is None:
        return _mark_failed(store, task, envelope_error or "worker failed")
    if result.status == AgentState.FAILED.value:
        return _mark_failed(store, task, result.error or "worker failed")

    persisted_result = dict(result.result or {})
    persisted_result["worker_pid"] = result.worker_pid
    task.transition_to(AgentState.SUCCEEDED)
    store.save(task)
    store.set_result(task.task_id, persisted_result)
    return task


def cancel_task(store: TaskStore, task_id: str) -> Task:
    task = store.get(task_id)
    if task is None:
        raise KeyError(f"task not found: {task_id}")
    if task.state not in {AgentState.PENDING, AgentState.READY}:
        raise ValueError(f"task {task_id} cannot be cancelled from {task.state.value}")
    task.transition_to(AgentState.CANCELLED)
    store.save(task)
    store.set_result(task.task_id, None, "task cancelled by user")
    return task


def _json_object(value: str) -> dict[str, Any]:
    try:
        parsed: Any = json.loads(value)
    except json.JSONDecodeError as exc:
        raise argparse.ArgumentTypeError(f"payload is invalid JSON: {exc.msg}") from exc
    if not isinstance(parsed, dict):
        raise argparse.ArgumentTypeError("payload must be a JSON object")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agentctl")
    parser.add_argument("--db", default="agentrt.db", help="SQLite task store path")
    subparsers = parser.add_subparsers(dest="command", required=True)

    submit = subparsers.add_parser("submit", help="submit one PENDING task")
    submit.add_argument("--app-id", required=True)
    submit.add_argument("--role", required=True)
    submit.add_argument("--payload", type=_json_object, default={})
    submit.add_argument("--task-id", default=None)

    run = subparsers.add_parser("run", help="run one submitted task")
    run.add_argument("task_id")
    run.add_argument("--timeout", type=float, default=30.0)

    cancel = subparsers.add_parser("cancel", help="cancel a pending task")
    cancel.add_argument("task_id")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        with TaskStore(args.db) as store:
            if args.command == "submit":
                task_values = {
                    "app_id": args.app_id,
                    "role": args.role,
                    "payload": args.payload,
                }
                if args.task_id is not None:
                    task_values["task_id"] = args.task_id
                task = Task(
                    **task_values,
                )
                store.create(task)
                print(json.dumps({"task": task.to_dict()}, ensure_ascii=False))
                return 0

            if args.command == "cancel":
                task = cancel_task(store, args.task_id)
            else:
                task = run_task(
                    store,
                    args.task_id,
                    timeout_seconds=args.timeout,
                )
            record = store.get_record(task.task_id)
    except (KeyError, ValueError) as exc:
        print(f"agentctl: {exc}", file=sys.stderr)
        return 1

    assert record is not None
    payload = {
        "task": task.to_dict(),
        "result": record.result,
        "error": record.error,
    }
    print(json.dumps(payload, ensure_ascii=False))
    if args.command == "cancel":
        return 0 if task.state == AgentState.CANCELLED else 1
    return 0 if task.state == AgentState.SUCCEEDED else 1


if __name__ == "__main__":
    raise SystemExit(main())
