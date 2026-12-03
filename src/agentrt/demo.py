"""Deterministic code-review demo that exercises the DAG and aggregation."""

from __future__ import annotations

import uuid
from typing import Any

from agentrt.context import ContextStore
from agentrt.database import TaskStore
from agentrt.models import Task
from agentrt.runtime import Runtime

REVIEW_AREAS = ("auth", "api", "storage", "tests")


def build_demo_tasks(
    store: TaskStore, *, prefix: str | None = None
) -> tuple[list[Task], str]:
    prefix = prefix or f"demo-{uuid.uuid4().hex[:8]}"
    context = ContextStore(store)
    base_context_id = context.create(
        [
            "repository: aegis-demo\n"
            "files: auth.py, api.py, storage.py, tests/test_api.py\n"
            "goal: find deterministic review findings and patch them"
        ]
    )
    reviewer_contexts = {
        area: context.fork(base_context_id, [f"focus: {area}"])
        for area in REVIEW_AREAS
    }
    fixer_context_id = context.fork(base_context_id, ["focus: patch"])
    context_id = base_context_id
    planner_id = f"{prefix}-planner"
    reviewer_ids = [f"{prefix}-reviewer-{area}" for area in REVIEW_AREAS]
    fixer_id = f"{prefix}-fixer"
    tester_id = f"{prefix}-tester"
    reporter_id = f"{prefix}-reporter"

    tasks = [
        Task(
            task_id=planner_id,
            app_id="code-review-demo",
            role="Planner",
            payload={
                "steps": [
                    {
                        "kind": "llm",
                        "prompt": "plan code review",
                        "delay_seconds": 0,
                    }
                ]
            },
        )
    ]
    for area, reviewer_id in zip(REVIEW_AREAS, reviewer_ids):
        tasks.append(
            Task(
                task_id=reviewer_id,
                app_id="code-review-demo",
                role=f"Reviewer-{area}",
                payload={
                    "steps": [
                        {
                            "kind": "llm",
                            "prompt": f"review {area}",
                            "delay_seconds": 0,
                        }
                    ]
                },
                deps=(planner_id,),
                prefix_key="review",
                context_id=reviewer_contexts[area],
            )
        )
    tasks.append(
        Task(
            task_id=fixer_id,
            app_id="code-review-demo",
            role="Fixer",
            payload={"steps": [{"kind": "aggregate"}]},
            deps=tuple(reviewer_ids),
            prefix_key="review",
            context_id=fixer_context_id,
        )
    )
    tasks.append(
        Task(
            task_id=tester_id,
            app_id="code-review-demo",
            role="Tester",
            payload={
                "steps": [
                    {
                        "kind": "llm",
                        "prompt": "run tests after patch",
                        "delay_seconds": 0,
                    }
                ]
            },
            deps=(fixer_id,),
            prefix_key="review",
        )
    )
    tasks.append(
        Task(
            task_id=reporter_id,
            app_id="code-review-demo",
            role="Reporter",
            payload={"steps": [{"kind": "aggregate"}]},
            deps=(fixer_id, tester_id),
            prefix_key="review",
        )
    )
    return tasks, context_id


def run_demo(
    store: TaskStore,
    *,
    max_running: int = 4,
    trace_path: str | None = "demo-trace.jsonl",
) -> dict[str, Any]:
    tasks, context_id = build_demo_tasks(store)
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
    records = {
        task.task_id: store.get_record(task.task_id)
        for task in store.list_tasks()
        if task.task_id.startswith(tasks[0].task_id.rsplit("-", 1)[0])
    }
    return {
        "summary": summary,
        "context_id": context_id,
        "context_stats": context.stats(),
        "tasks": [
            {
                "task_id": record.task.task_id,
                "role": record.task.role,
                "state": record.task.state.value,
                "result": record.result,
                "error": record.error,
            }
            for record in records.values()
            if record is not None
        ],
        "trace": trace_path,
    }
