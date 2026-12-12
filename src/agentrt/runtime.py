"""Concurrent DAG runtime with retry, checkpoint recovery, and trace."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from agentrt.dag import Dag
from agentrt.database import TaskStore
from agentrt.isolation import CgroupError
from agentrt.models import AgentState, Task, TaskResult
from agentrt.monitor import TraceWriter
from agentrt.scheduler import choose_next


@dataclass(slots=True)
class WorkerHandle:
    task_id: str
    prefix_key: str | None
    process: subprocess.Popen[str]
    stdout_file: BinaryIO
    stderr_file: BinaryIO
    started_at: float


class Runtime:
    def __init__(
        self,
        store: TaskStore,
        *,
        max_running: int = 4,
        timeout_seconds: float = 30.0,
        max_retries: int = 1,
        trace_path: str | Path | None = None,
        poll_interval: float = 0.05,
        isolation: Any | None = None,
        scheduler_mode: str = "critical",
    ) -> None:
        if max_running <= 0:
            raise ValueError("max_running must be positive")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        if scheduler_mode not in {"critical", "fifo"}:
            raise ValueError("scheduler_mode must be 'critical' or 'fifo'")
        self.store = store
        self.max_running = max_running
        self.timeout_seconds = float(timeout_seconds)
        self.max_retries = max_retries
        self.scheduler_mode = scheduler_mode
        self.trace = TraceWriter(trace_path)
        self.poll_interval = poll_interval
        self.isolation = isolation
        self._running: dict[str, WorkerHandle] = {}
        self.completed_results: dict[str, dict[str, Any]] = {}
        self.max_observed_running = 0

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------
    def run_all(self) -> dict[str, Any]:
        self.completed_results = {}
        tasks = self.store.list_tasks()
        if not tasks:
            return {"succeeded": 0, "failed": 0, "blocked": 0, "cancelled": 0}
        Dag(tasks)  # validate before doing anything

        self.trace.emit("runtime_started", task_count=len(tasks))
        self._recover_stale_running(tasks)

        while True:
            tasks = self.store.list_tasks()
            self._refresh(tasks)
            tasks = self.store.list_tasks()
            self._dispatch(tasks)
            self._collect()
            if not self._running:
                tasks = self.store.list_tasks()
                self._refresh(tasks)
                tasks = self.store.list_tasks()
                waiting = [
                    task
                    for task in tasks
                    if task.state in {AgentState.PENDING, AgentState.READY, AgentState.BLOCKED}
                ]
                if not waiting:
                    break
                if not any(task.state == AgentState.READY for task in waiting):
                    break
            time.sleep(self.poll_interval)

        tasks = self.store.list_tasks()
        summary = {
            "succeeded": sum(t.state == AgentState.SUCCEEDED for t in tasks),
            "failed": sum(t.state == AgentState.FAILED for t in tasks),
            "blocked": sum(t.state == AgentState.BLOCKED for t in tasks),
            "cancelled": sum(t.state == AgentState.CANCELLED for t in tasks),
            "total": len(tasks),
            "max_observed_running": self.max_observed_running,
            "scheduler_mode": self.scheduler_mode,
        }
        self.trace.emit("runtime_finished", **summary)
        return summary

    # ------------------------------------------------------------------
    # Scheduling
    # ------------------------------------------------------------------
    def _refresh(self, tasks: list[Task]) -> None:
        dag = Dag(tasks)
        for task in tasks:
            if task.state == AgentState.PENDING:
                if any(
                    dag.tasks[dep].state
                    in {AgentState.FAILED, AgentState.CANCELLED, AgentState.BLOCKED}
                    for dep in task.deps
                ):
                    task.transition_to(AgentState.BLOCKED)
                    self.store.save(task)
                    self.trace.emit(
                        "task_blocked",
                        task_id=task.task_id,
                        deps=list(task.deps),
                    )
            if task.state in {AgentState.PENDING, AgentState.BLOCKED}:
                if all(
                    dag.tasks[dep].state == AgentState.SUCCEEDED for dep in task.deps
                ):
                    task.transition_to(AgentState.READY)
                    self.store.save(task)
                    self.trace.emit("task_ready", task_id=task.task_id)

    def _dispatch(self, tasks: list[Task]) -> None:
        while len(self._running) < self.max_running:
            ready = [task for task in tasks if task.state == AgentState.READY]
            if not ready:
                return
            ranks = Dag(tasks).critical_ranks()
            current_prefix = self._current_prefix()
            if self.scheduler_mode == "fifo":
                # store.list_tasks() is rowid order, i.e. submission order.
                task = ready[0]
            else:
                task = choose_next(ready, ranks, current_prefix=current_prefix)
            assert task is not None
            task.transition_to(AgentState.RUNNING)
            self.store.save(task)
            self.trace.emit(
                "worker_starting",
                task_id=task.task_id,
                prefix_key=task.prefix_key,
                critical_rank=ranks.get(task.task_id, 1),
            )
            try:
                process, stdout_file, stderr_file = self._spawn_worker(task, tasks)
            except CgroupError as exc:
                self._fail(
                    task.task_id,
                    f"cgroup isolation failed: {exc}",
                    retryable=False,
                )
                continue
            except OSError as exc:
                self._fail(
                    task.task_id,
                    f"worker could not start: {exc}",
                    retryable=False,
                )
                continue
            self._running[task.task_id] = WorkerHandle(
                task_id=task.task_id,
                prefix_key=task.prefix_key,
                process=process,
                stdout_file=stdout_file,
                stderr_file=stderr_file,
                started_at=time.monotonic(),
            )
            self.max_observed_running = max(
                self.max_observed_running, len(self._running)
            )
            self.trace.emit(
                "worker_started",
                task_id=task.task_id,
                pid=process.pid,
            )

    def _spawn_worker(
        self, task: Task, tasks: list[Task]
    ) -> tuple[subprocess.Popen[str], BinaryIO, BinaryIO]:
        payload = dict(task.payload)
        if task.retry_count > 0:
            # Fault injection is one-shot: a recovered task must be allowed to finish.
            payload.pop("kill_at_step", None)
            payload.pop("crash_after_effect_step", None)
        if task.deps:
            records = {dep: self.store.get_record(dep) for dep in task.deps}
            payload["_dependency_results"] = {
                dep: record.result
                for dep, record in records.items()
                if record is not None
            }
        input_task = task.to_dict()
        input_task["payload"] = payload

        environment = os.environ.copy()
        source_root = str(Path(__file__).resolve().parents[1])
        existing = environment.get("PYTHONPATH")
        environment["PYTHONPATH"] = (
            f"{source_root}{os.pathsep}{existing}" if existing else source_root
        )
        environment["PYTHONIOENCODING"] = "utf-8"
        environment["PYTHONUTF8"] = "1"
        environment["AGENTRT_DB"] = self.store.path
        if self.trace.path:
            environment["AGENTRT_TRACE"] = self.trace.path
        stdout_file = tempfile.TemporaryFile()
        stderr_file = tempfile.TemporaryFile()
        try:
            process = subprocess.Popen(
                [sys.executable, "-m", "agentrt.worker"],
                stdin=subprocess.PIPE,
                stdout=stdout_file,
                stderr=stderr_file,
                text=True,
                encoding="utf-8",
                env=environment,
            )
        except Exception:
            stdout_file.close()
            stderr_file.close()
            raise
        if self.isolation is not None:
            if not self.isolation.enabled:
                self._discard_process(process, stdout_file, stderr_file)
                detail = getattr(self.isolation, "setup_error", None)
                suffix = f": {detail}" if detail else ""
                raise CgroupError(f"cgroup isolation is not enabled{suffix}")
            try:
                self.isolation.attach(process.pid, task.task_id)
            except CgroupError:
                self._discard_process(process, stdout_file, stderr_file)
                raise
            self.trace.emit(
                "cgroup_attached",
                task_id=task.task_id,
                pid=process.pid,
                cgroup_path=str(self.isolation.cgroup_path(task.task_id)),
                memory_max=self.isolation.memory_max,
                pids_max=self.isolation.pids_max,
                cpu_weight=self.isolation.cpu_weight,
            )
        assert process.stdin is not None
        try:
            process.stdin.write(json.dumps(input_task, ensure_ascii=False))
            process.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        return process, stdout_file, stderr_file

    @staticmethod
    def _discard_process(
        process: subprocess.Popen[str],
        stdout_file: BinaryIO,
        stderr_file: BinaryIO,
    ) -> None:
        try:
            process.kill()
        except OSError:
            pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        for stream in (process.stdin, stdout_file, stderr_file):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass

    def _current_prefix(self) -> str | None:
        prefixes = {
            handle.prefix_key
            for handle in self._running.values()
            if handle.prefix_key
        }
        return next(iter(prefixes)) if len(prefixes) == 1 else None

    # ------------------------------------------------------------------
    # Completion
    # ------------------------------------------------------------------
    def _collect(self) -> None:
        finished: list[str] = []
        for task_id, handle in list(self._running.items()):
            process = handle.process
            elapsed = time.monotonic() - handle.started_at
            if process.poll() is None and elapsed > self.timeout_seconds:
                process.kill()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
                self._finish_handle(handle, timeout=True)
                finished.append(task_id)
                continue
            if process.poll() is not None:
                self._finish_handle(handle, timeout=False)
                finished.append(task_id)
        for task_id in finished:
            self._running.pop(task_id, None)

    def _finish_handle(self, handle: WorkerHandle, *, timeout: bool) -> None:
        process = handle.process
        stdout = ""
        stderr = ""
        oom_kills = 0
        try:
            handle.stdout_file.seek(0)
            stdout = handle.stdout_file.read().decode("utf-8", errors="replace")
            handle.stderr_file.seek(0)
            stderr = handle.stderr_file.read().decode("utf-8", errors="replace")
        except OSError:
            pass
        if self.isolation is not None:
            try:
                oom_kills = self.isolation.oom_kill_count(handle.task_id)
            except (AttributeError, OSError):
                oom_kills = 0
        for stream in (handle.stdout_file, handle.stderr_file):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass
        if self.isolation is not None:
            self.isolation.cleanup(handle.task_id)

        if timeout:
            self._fail(handle.task_id, f"worker timed out after {self.timeout_seconds:g}s", retryable=True)
            return

        if oom_kills > 0 or process.returncode == -9:
            self._fail(
                handle.task_id,
                (
                    "worker terminated by cgroup OOM "
                    f"(code {process.returncode}, oom_kill={oom_kills})"
                ),
                retryable=False,
            )
            return

        result, error = self._parse_result(handle.task_id, process.returncode or 0, stdout)
        if result is None:
            detail = stderr.strip()
            suffix = f": {detail}" if detail else ""
            self._fail(
                handle.task_id,
                f"worker exited without a valid TASK_RESULT (code {process.returncode}){suffix}",
                retryable=True,
            )
            return
        if result.status == AgentState.FAILED.value:
            self._fail(handle.task_id, result.error or "worker failed", retryable=False)
            return

        task = self.store.get(handle.task_id)
        if task is None:
            return
        if task.state != AgentState.RUNNING:
            self.trace.emit(
                "late_result_ignored",
                task_id=handle.task_id,
                state=task.state.value,
            )
            return
        task.transition_to(AgentState.SUCCEEDED)
        task.checkpoint_step = self.store.latest_checkpoint_step(task.task_id)
        self.store.save(task)
        persisted = dict(result.result or {})
        persisted["worker_pid"] = result.worker_pid
        self.store.set_result(task.task_id, persisted)
        self.completed_results[task.task_id] = persisted
        self.trace.emit(
            "task_succeeded",
            task_id=task.task_id,
            worker_pid=result.worker_pid,
            steps=persisted.get("steps_executed"),
        )

    @staticmethod
    def _parse_result(
        task_id: str, returncode: int, stdout: str
    ) -> tuple[TaskResult | None, str | None]:
        if not stdout.strip():
            return None, "worker produced no output"
        try:
            data: Any = json.loads(stdout)
        except json.JSONDecodeError as exc:
            return None, f"worker returned invalid JSON: {exc.msg}"
        try:
            result = TaskResult.from_dict(data)
        except (TypeError, ValueError) as exc:
            return None, f"worker returned an invalid TASK_RESULT: {exc}"
        if result.task_id != task_id:
            return None, f"worker returned a result for {result.task_id}"
        if returncode != 0 and result.status == AgentState.SUCCEEDED.value:
            return None, f"worker exited with code {returncode} after reporting success"
        return result, None

    def _fail(self, task_id: str, error: str, *, retryable: bool) -> None:
        task = self.store.get(task_id)
        if task is None or task.state != AgentState.RUNNING:
            return
        task.retry_count += 1
        task.transition_to(AgentState.FAILED)
        self.store.save(task)
        task.checkpoint_step = self.store.latest_checkpoint_step(task_id)
        if retryable and task.retry_count <= self.max_retries:
            task.transition_to(AgentState.RETRY_WAIT)
            self.store.save(task)
            task.transition_to(AgentState.READY)
            self.store.save(task)
            self.trace.emit(
                "retry_scheduled",
                task_id=task_id,
                retry_count=task.retry_count,
                checkpoint_step=task.checkpoint_step,
                error=error,
            )
            return
        self.store.set_result(task_id, None, error)
        self.trace.emit(
            "task_failed",
            task_id=task_id,
            error=error,
            retry_count=task.retry_count,
        )

    def _recover_stale_running(self, tasks: list[Task]) -> None:
        for task in tasks:
            if task.state != AgentState.RUNNING:
                continue
            task.retry_count += 1
            task.transition_to(AgentState.FAILED)
            self.store.save(task)
            task.checkpoint_step = self.store.latest_checkpoint_step(task.task_id)
            if task.retry_count <= self.max_retries:
                task.transition_to(AgentState.RETRY_WAIT)
                self.store.save(task)
                task.transition_to(AgentState.READY)
                self.store.save(task)
                self.trace.emit(
                    "stale_running_recovered",
                    task_id=task.task_id,
                    checkpoint_step=task.checkpoint_step,
                )
            else:
                self.store.set_result(task.task_id, None, "stale RUNNING task")
