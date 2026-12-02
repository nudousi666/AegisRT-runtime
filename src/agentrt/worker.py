"""Independent Worker process for one Task and one deterministic MockLLM call."""

from __future__ import annotations

import json
import os
import sys
from typing import Any

from agentrt.llm import MockLLM
from agentrt.models import Task, TaskResult, utc_now


def execute_task(task: Task) -> TaskResult:
    started_at = utc_now()
    try:
        prompt = task.payload.get("prompt", "")
        if not isinstance(prompt, str):
            raise TypeError("payload.prompt must be a string")
        text = MockLLM().generate(prompt)
        return TaskResult.success(
            task_id=task.task_id,
            worker_pid=os.getpid(),
            result={"text": text},
            started_at=started_at,
        )
    except Exception as exc:
        return TaskResult.failure(
            task_id=task.task_id,
            worker_pid=os.getpid(),
            error=f"{type(exc).__name__}: {exc}",
            started_at=started_at,
        )


def _load_task(raw_input: str) -> Task:
    try:
        data: Any = json.loads(raw_input)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid task JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ValueError("invalid task JSON: top-level value must be an object")
    return Task.from_dict(data)


def main() -> int:
    try:
        task = _load_task(sys.stdin.read())
    except Exception as exc:
        print(f"worker input error: {exc}", file=sys.stderr)
        return 2

    result = execute_task(task)
    print(json.dumps(result.to_dict(), ensure_ascii=False), flush=True)
    return 0 if result.status == "SUCCEEDED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
