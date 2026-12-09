"""Independent Worker process with step checkpoints and an effect journal."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from typing import Any, Callable

from agentrt.database import TaskStore
from agentrt.demo_tools import (
    apply_demo_fix,
    build_demo_report,
    plan_demo,
    review_demo,
    run_demo_tests,
)
from agentrt.llm import MockLLM
from agentrt.models import Task, TaskResult, utc_now
from agentrt.monitor import TraceWriter

Tool = Callable[..., Any]

TOOLS: dict[str, Tool] = {
    "upper": lambda text: str(text).upper(),
    "append": lambda text, suffix: f"{text}{suffix}",
    "sum": lambda values: sum(values),
    "allocate": lambda megabytes: len(bytearray(int(megabytes) * 1024 * 1024)),
}


def _args_hash(args: dict[str, Any]) -> str:
    raw = json.dumps(args, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def effect_key(task_id: str, step: int, tool: str, args: dict[str, Any]) -> str:
    raw = f"{task_id}:{step}:{tool}:{_args_hash(args)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _step_output(step: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    kind = step.get("kind", "llm")
    workspace = payload.get("workspace")
    if kind == "demo_plan":
        if not isinstance(workspace, str):
            raise ValueError("demo_plan requires payload.workspace")
        areas = step.get("areas")
        if not isinstance(areas, list) or not all(isinstance(area, str) for area in areas):
            raise ValueError("demo_plan requires a list of review areas")
        return plan_demo(workspace, areas)
    if kind == "demo_review":
        if not isinstance(workspace, str):
            raise ValueError("demo_review requires payload.workspace")
        area = step.get("area")
        if not isinstance(area, str):
            raise ValueError("demo_review requires step.area")
        return review_demo(
            workspace,
            area,
            delay_seconds=float(step.get("delay_seconds", 0.1)),
        )
    if kind == "demo_fix":
        if not isinstance(workspace, str):
            raise ValueError("demo_fix requires payload.workspace")
        dependency_results = payload.get("_dependency_results", {})
        if not isinstance(dependency_results, dict):
            raise ValueError("_dependency_results must be a JSON object")
        return apply_demo_fix(workspace, dependency_results)
    if kind == "demo_test":
        if not isinstance(workspace, str):
            raise ValueError("demo_test requires payload.workspace")
        return run_demo_tests(workspace)
    if kind == "demo_report":
        dependency_results = payload.get("_dependency_results", {})
        if not isinstance(dependency_results, dict):
            raise ValueError("_dependency_results must be a JSON object")
        return build_demo_report(dependency_results)
    if kind == "llm":
        prompt = step.get("prompt", "")
        if not isinstance(prompt, str):
            raise TypeError("step.prompt must be a string")
        delay = step.get("delay_seconds", 0.0)
        try:
            delay_value = float(delay)
        except (TypeError, ValueError) as exc:
            raise ValueError("step.delay_seconds must be a number") from exc
        text = MockLLM(delay_seconds=delay_value).generate(prompt)
        return {"text": text}
    if kind == "aggregate":
        dependency_results = payload.get("_dependency_results", {})
        if not isinstance(dependency_results, dict):
            raise ValueError("_dependency_results must be a JSON object")
        parts: list[str] = []
        for dep_id in sorted(dependency_results):
            result = dependency_results[dep_id]
            if isinstance(result, dict) and isinstance(result.get("text"), str):
                parts.append(result["text"])
        return {"text": " | ".join(parts)}
    if kind == "tool":
        tool_name = step.get("tool")
        if not isinstance(tool_name, str) or tool_name not in TOOLS:
            raise ValueError(f"unknown tool: {tool_name!r}")
        args = step.get("args", {})
        if not isinstance(args, dict):
            raise ValueError("step.args must be a JSON object")
        return {"result": TOOLS[tool_name](**args)}
    raise ValueError(f"unknown step kind: {kind!r}")


def load_steps(task: Task) -> list[dict[str, Any]]:
    raw_steps = task.payload.get("steps")
    if raw_steps is None:
        prompt = task.payload.get("prompt", "")
        if not isinstance(prompt, str):
            raise TypeError("payload.prompt must be a string")
        return [{"kind": "llm", "prompt": prompt}]
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ValueError("payload.steps must be a non-empty list")
    steps: list[dict[str, Any]] = []
    for index, step in enumerate(raw_steps, 1):
        if not isinstance(step, dict):
            raise ValueError(f"step {index} must be a JSON object")
        steps.append(step)
    return steps


def execute_task(task: Task) -> TaskResult:
    """One-shot compatibility path used by the v0.1 tests and CLI."""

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


def execute_checkpointed(
    task: Task,
    *,
    db_path: str,
    trace_path: str | None = None,
) -> TaskResult:
    started_at = utc_now()
    trace = TraceWriter(trace_path)
    store = TaskStore(db_path)
    replayed_effects = 0
    resumed_from = 0
    steps: list[dict[str, Any]] = []
    try:
        steps = load_steps(task)
        resumed_from = max(
            int(task.checkpoint_step),
            store.latest_checkpoint_step(task.task_id),
        )
        kill_at_step = int(task.payload.get("kill_at_step", 0) or 0)
        fail_at_step = int(task.payload.get("fail_at_step", 0) or 0)
        crash_after_effect_step = int(
            task.payload.get("crash_after_effect_step", 0) or 0
        )

        inbox = [message.to_dict() for message in store.receive_messages(task.task_id)]
        if inbox:
            trace.emit(
                "mailbox_received",
                task_id=task.task_id,
                count=len(inbox),
                message_ids=[message["message_id"] for message in inbox],
            )

        last_output: dict[str, Any] = {}
        for index in range(resumed_from, len(steps)):
            one_based = index + 1
            if kill_at_step == one_based:
                trace.emit(
                    "worker_crash_injected",
                    task_id=task.task_id,
                    step=one_based,
                    pid=os.getpid(),
                )
                os._exit(137)
            if fail_at_step == one_based:
                raise RuntimeError(f"injected failure at step {one_based}")

            step = steps[index]
            trace.emit(
                "step_started",
                task_id=task.task_id,
                step=one_based,
                kind=step.get("kind", "llm"),
            )
            if step.get("kind") == "tool":
                tool_name = str(step.get("tool", ""))
                args = step.get("args", {})
                if not isinstance(args, dict):
                    raise ValueError("step.args must be a JSON object")
                key = effect_key(task.task_id, one_based, tool_name, args)
                existing = store.get_effect(key)
                if existing is not None:
                    last_output = dict(existing["result"])
                    replayed_effects += 1
                    trace.emit(
                        "effect_replayed",
                        task_id=task.task_id,
                        step=one_based,
                        tool=tool_name,
                        effect_key=key,
                    )
                else:
                    last_output = _step_output(step, task.payload)
                    store.record_effect(
                        key,
                        task.task_id,
                        one_based,
                        tool_name,
                        _args_hash(args),
                        last_output,
                    )
                    trace.emit(
                        "effect_committed",
                        task_id=task.task_id,
                        step=one_based,
                        tool=tool_name,
                        effect_key=key,
                    )
                    if crash_after_effect_step == one_based:
                        trace.emit(
                            "worker_effect_crash_injected",
                            task_id=task.task_id,
                            step=one_based,
                            effect_key=key,
                            pid=os.getpid(),
                        )
                        os._exit(139)
            else:
                last_output = _step_output(step, task.payload)

            store.save_checkpoint(task.task_id, one_based, last_output)
            trace.emit(
                "step_committed",
                task_id=task.task_id,
                step=one_based,
                checkpoint_step=one_based,
            )

        for message in inbox:
            store.ack_message(int(message["message_id"]))
        if inbox:
            trace.emit(
                "mailbox_acked",
                task_id=task.task_id,
                count=len(inbox),
            )

        text = last_output.get("text")
        if not isinstance(text, str):
            text = json.dumps(last_output, ensure_ascii=False, sort_keys=True)
        result: dict[str, Any] = dict(last_output)
        result.update({
            "text": text,
            "steps_executed": max(0, len(steps) - resumed_from),
            "resumed_from": resumed_from,
            "replayed_effects": replayed_effects,
            "checkpoint_step": len(steps),
            "output": last_output,
        })
        trace.emit(
            "worker_finished",
            task_id=task.task_id,
            status="SUCCEEDED",
            steps_executed=result["steps_executed"],
            resumed_from=resumed_from,
            replayed_effects=replayed_effects,
        )
        return TaskResult.success(
            task_id=task.task_id,
            worker_pid=os.getpid(),
            result=result,
            started_at=started_at,
        )
    except Exception as exc:
        trace.emit(
            "worker_finished",
            task_id=task.task_id,
            status="FAILED",
            error=f"{type(exc).__name__}: {exc}",
        )
        return TaskResult.failure(
            task_id=task.task_id,
            worker_pid=os.getpid(),
            error=f"{type(exc).__name__}: {exc}",
            started_at=started_at,
        )
    finally:
        store.close()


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

    db_path = os.environ.get("AGENTRT_DB")
    if db_path:
        result = execute_checkpointed(
            task,
            db_path=db_path,
            trace_path=os.environ.get("AGENTRT_TRACE") or None,
        )
    else:
        result = execute_task(task)
    print(json.dumps(result.to_dict(), ensure_ascii=False), flush=True)
    return 0 if result.status == "SUCCEEDED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
