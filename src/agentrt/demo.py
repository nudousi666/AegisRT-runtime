"""Deterministic code-review demo with a real patch and test execution."""

from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from pathlib import Path
from typing import Any

from agentrt.context import ContextStore
from agentrt.database import TaskStore
from agentrt.demo_tools import create_demo_repository
from agentrt.models import Task
from agentrt.runtime import Runtime

REVIEW_AREAS = ("auth", "api", "storage", "tests")


def build_demo_tasks(
    store: TaskStore,
    *,
    workspace: Path,
    prefix: str = "demo",
    crash_reviewer: str | None = None,
) -> tuple[list[Task], str]:
    if crash_reviewer is not None and crash_reviewer not in REVIEW_AREAS:
        raise ValueError(f"crash_reviewer must be one of {', '.join(REVIEW_AREAS)}")
    context = ContextStore(store)
    base_context_id = context.create(
        [
            "repository: aegis-demo\n"
            "files: auth.py, api.py, storage.py, tests/test_fixture.py\n"
            "goal: find deterministic review findings and patch them"
        ]
    )
    reviewer_contexts = {
        area: context.fork(base_context_id, [f"focus: {area}"])
        for area in REVIEW_AREAS
    }

    planner_id = f"{prefix}-planner"
    reviewer_ids = {
        area: f"{prefix}-reviewer-{area}" for area in REVIEW_AREAS
    }
    fixer_id = f"{prefix}-fixer"
    tester_id = f"{prefix}-tester"
    reporter_id = f"{prefix}-reporter"

    tasks = [
        Task(
            task_id=planner_id,
            app_id="code-review-demo",
            role="Planner",
            payload={
                "workspace": str(workspace),
                "steps": [
                    {
                        "kind": "demo_plan",
                        "areas": list(REVIEW_AREAS),
                    }
                ],
            },
        )
    ]
    for area in REVIEW_AREAS:
        payload: dict[str, Any] = {
            "workspace": str(workspace),
            "steps": [
                {
                    "kind": "demo_review",
                    "area": area,
                    "delay_seconds": 0.1,
                }
            ],
        }
        if crash_reviewer == area:
            payload["kill_at_step"] = 1
        tasks.append(
            Task(
                task_id=reviewer_ids[area],
                app_id="code-review-demo",
                role=f"Reviewer-{area}",
                payload=payload,
                deps=(planner_id,),
                prefix_key="review",
                context_id=reviewer_contexts[area],
            )
        )
    tasks.extend(
        [
            Task(
                task_id=fixer_id,
                app_id="code-review-demo",
                role="Fixer",
                payload={
                    "workspace": str(workspace),
                    "steps": [{"kind": "demo_fix"}],
                },
                deps=tuple(reviewer_ids.values()),
                prefix_key="review",
                context_id=context.fork(base_context_id, ["focus: patch"]),
            ),
            Task(
                task_id=tester_id,
                app_id="code-review-demo",
                role="Tester",
                payload={
                    "workspace": str(workspace),
                    "steps": [{"kind": "demo_test"}],
                },
                deps=(fixer_id,),
                prefix_key="review",
            ),
            Task(
                task_id=reporter_id,
                app_id="code-review-demo",
                role="Reporter",
                payload={
                    "workspace": str(workspace),
                    "steps": [{"kind": "demo_report"}],
                },
                deps=(planner_id, fixer_id, tester_id),
                prefix_key="review",
            ),
        ]
    )
    return tasks, base_context_id


def _stable_task_output(result: dict[str, Any] | None) -> Any:
    if result is None:
        return None
    output = result.get("output")
    if output is not None:
        return output
    return {
        key: value
        for key, value in result.items()
        if key not in {"worker_pid"}
    }


def run_demo(
    store: TaskStore,
    *,
    max_running: int = 4,
    trace_path: str | Path | None = "demo-trace.jsonl",
    prefix: str = "demo",
    crash_reviewer: str | None = None,
    workspace_dir: str | Path | None = None,
) -> dict[str, Any]:
    database_path = Path(store.path)
    workspace_parent = (
        Path(workspace_dir)
        if workspace_dir is not None
        else (
            database_path.parent
            if store.path != ":memory:"
            else Path.cwd()
        )
        / ".demo-workspaces"
    )
    workspace = workspace_parent / f"run-{uuid.uuid4().hex}"
    create_demo_repository(workspace)
    try:
        tasks, context_id = build_demo_tasks(
            store,
            workspace=workspace,
            prefix=prefix,
            crash_reviewer=crash_reviewer,
        )
        for task in tasks:
            store.create(task)
        runtime = Runtime(
            store,
            max_running=max_running,
            timeout_seconds=30.0,
            max_retries=1,
            trace_path=trace_path,
        )
        summary = runtime.run_all()
        context = ContextStore(store)
        context_stats = context.stats()
        task_ids = {task.task_id for task in tasks}
        records = [store.get_record(task_id) for task_id in sorted(task_ids)]
        task_outputs = [
            {
                "task_id": record.task.task_id,
                "role": record.task.role,
                "state": record.task.state.value,
                "retry_count": record.task.retry_count,
                "result": runtime.completed_results.get(
                    record.task.task_id,
                    record.result,
                ),
                "error": record.error,
            }
            for record in records
            if record is not None
        ]
        reporter_id = f"{prefix}-reporter"
        reporter_result = runtime.completed_results.get(reporter_id)
        if reporter_result is None:
            reporter_record = store.get_record(reporter_id)
            reporter_result = reporter_record.result if reporter_record else None
        if reporter_result is None:
            states = {
                item["role"]: (
                    item["state"]
                    if not item["error"]
                    else f"{item['state']}: {item['error']}"
                )
                for item in task_outputs
            }
            raise RuntimeError(
                "demo reporter result is missing; "
                f"summary={summary}; states={states}"
            )
        report = reporter_result.get("output")
        if not isinstance(report, dict):
            raise RuntimeError("demo reporter output is not a JSON object")

        digest_payload = {
            "summary": {
                "succeeded": summary["succeeded"],
                "failed": summary["failed"],
                "blocked": summary["blocked"],
                "cancelled": summary["cancelled"],
                "total": summary["total"],
                "max_observed_running": summary["max_observed_running"],
            },
            "tasks": [
                {
                    "role": item["role"],
                    "state": item["state"],
                    "output": _stable_task_output(item["result"]),
                }
                for item in task_outputs
            ],
            "context": {
                "dedup_ratio": round(float(context_stats["dedup_ratio"]), 4),
                "block_count": context_stats["block_count"],
                "ref_count": context_stats["ref_count"],
            },
            "report": report,
        }
        summary_digest = hashlib.sha256(
            json.dumps(
                digest_payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        return {
            "summary": summary,
            "summary_digest": summary_digest,
            "context_id": context_id,
            "context_stats": context_stats,
            "report": report,
            "tasks": task_outputs,
            "trace": str(trace_path) if trace_path is not None else None,
            "crash_reviewer": crash_reviewer,
        }
    finally:
        shutil.rmtree(workspace, ignore_errors=True)
        try:
            workspace_parent.rmdir()
        except OSError:
            pass
