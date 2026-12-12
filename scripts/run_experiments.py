# -*- coding: utf-8 -*-
"""Run the five reproducible AegisRT experiments and write raw + CSV evidence."""

from __future__ import annotations

import csv
import json
import os
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agentrt.context import ContextStore  # noqa: E402
from agentrt.database import TaskStore  # noqa: E402
from agentrt.isolation import CgroupIsolation  # noqa: E402
from agentrt.models import Task  # noqa: E402
from agentrt.runtime import Runtime  # noqa: E402

OUT = Path(
    os.environ.get(
        "AEGIS_EXPERIMENT_OUT",
        str(ROOT / "experiments" / "evidence" / "2026-12-03" / "continued"),
    )
)
RAW = OUT / "raw"
ROWS: list[dict[str, object]] = []


def record(experiment: str, variant: str, metric: str, value: object, unit: str = "", note: str = "") -> None:
    ROWS.append(
        {
            "experiment": experiment,
            "variant": variant,
            "metric": metric,
            "value": value,
            "unit": unit,
            "note": note,
        }
    )


def reset(path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        try:
            path.with_name(path.name + suffix).unlink()
        except FileNotFoundError:
            pass


def make_task(task_id: str, *, delay: float = 0.2, deps=(), steps=None) -> Task:
    payload = {"prompt": task_id, "delay_seconds": delay}
    if steps is not None:
        payload = {"steps": steps}
    return Task(
        task_id=task_id,
        app_id="experiment",
        role="Mock",
        payload=payload,
        deps=deps,
    )


def exp1_makespan() -> None:
    for variant, limit in (("serial", 1), ("concurrent", 4)):
        db = RAW / f"exp1-{variant}.db"
        reset(db)
        with TaskStore(db) as store:
            for index in range(6):
                store.create(make_task(f"{variant}-{index}", delay=0.2))
            started = time.perf_counter()
            summary = Runtime(
                store, max_running=limit, timeout_seconds=30, max_retries=0
            ).run_all()
            elapsed = time.perf_counter() - started
        record("exp1_makespan", variant, "makespan", round(elapsed, 4), "s", f"succeeded={summary['succeeded']}")
        record("exp1_makespan", variant, "max_observed_running", summary["max_observed_running"], "tasks")


def exp2_scheduler() -> None:
    for variant in ("fifo", "critical"):
        db = RAW / f"exp2-{variant}.db"
        trace = RAW / f"exp2-{variant}.jsonl"
        reset(db)
        reset(trace)
        created_at: dict[str, str] = {}
        with TaskStore(db) as store:
            # Submitted first so FIFO starts the short tasks first.
            for task_id in ("short-1", "short-2", "short-3"):
                task = make_task(task_id, delay=0.15)
                created_at[task_id] = task.created_at
                store.create(task)
            chain_a = make_task("chain-a", delay=0.15)
            created_at["chain-a"] = chain_a.created_at
            store.create(chain_a)
            chain_b = make_task("chain-b", delay=0.15, deps=("chain-a",))
            created_at["chain-b"] = chain_b.created_at
            store.create(chain_b)
            chain_c = make_task("chain-c", delay=0.15, deps=("chain-b",))
            created_at["chain-c"] = chain_c.created_at
            store.create(chain_c)
            started = time.perf_counter()
            summary = Runtime(
                store,
                max_running=1,
                timeout_seconds=30,
                max_retries=0,
                trace_path=trace,
                scheduler_mode=variant,
            ).run_all()
            elapsed = time.perf_counter() - started
        first = ""
        wait_seconds: list[float] = []
        try:
            with trace.open(encoding="utf-8") as handle:
                for line in handle:
                    event = json.loads(line)
                    if event["event"] == "worker_started":
                        first = event["task_id"]
                        started = datetime.fromisoformat(event["ts"])
                        submitted = datetime.fromisoformat(
                            created_at[event["task_id"]]
                        )
                        wait_seconds.append((started - submitted).total_seconds())
        except FileNotFoundError:
            pass
        record("exp2_scheduler", variant, "makespan", round(elapsed, 4), "s", f"succeeded={summary['succeeded']}")
        record("exp2_scheduler", variant, "first_started", first, "task_id")
        if wait_seconds:
            ordered = sorted(wait_seconds)
            p95_index = min(len(ordered) - 1, max(0, int(0.95 * len(ordered) + 0.999) - 1))
            record(
                "exp2_scheduler",
                variant,
                "mean_wait",
                round(statistics.mean(wait_seconds), 4),
                "s",
            )
            record(
                "exp2_scheduler",
                variant,
                "p95_wait",
                round(ordered[p95_index], 4),
                "s",
            )


def exp3_context() -> None:
    db = RAW / "exp3-context.db"
    reset(db)
    with TaskStore(db) as store:
        context = ContextStore(store)
        base = context.create(["shared repository context " * 160])
        for index in range(16):
            context.fork(base, [f"agent-{index} private note"])
        stats = context.stats()
    record("exp3_context", "16_agents", "logical_bytes", stats["logical_bytes"], "bytes")
    record("exp3_context", "16_agents", "physical_bytes", stats["physical_bytes"], "bytes")
    record("exp3_context", "16_agents", "dedup_ratio", round(stats["dedup_ratio"], 4), "ratio")
    record("exp3_context", "16_agents", "block_count", stats["block_count"], "blocks")
    record("exp3_context", "16_agents", "ref_count", stats["ref_count"], "refs")


def exp4_checkpoint() -> None:
    db = RAW / "exp4-checkpoint.db"
    reset(db)
    steps = [
        {"kind": "llm", "prompt": "one", "delay_seconds": 0},
        {"kind": "tool", "tool": "append", "args": {"text": "x", "suffix": "y"}},
        {"kind": "llm", "prompt": "three", "delay_seconds": 0},
        {"kind": "tool", "tool": "upper", "args": {"text": "done"}},
    ]
    with TaskStore(db) as store:
        store.create(Task(
            task_id="checkpoint",
            app_id="experiment",
            role="Mock",
            payload={"steps": steps, "kill_at_step": 3},
        ))
        summary = Runtime(
            store, max_running=1, timeout_seconds=30, max_retries=1
        ).run_all()
        record_obj = store.get_record("checkpoint")
    record("exp4_checkpoint", "kill_step_3", "succeeded", summary["succeeded"], "tasks")
    record("exp4_checkpoint", "kill_step_3", "retry_count", record_obj.task.retry_count, "retries")
    record("exp4_checkpoint", "kill_step_3", "resumed_from", record_obj.result["resumed_from"], "step")
    record("exp4_checkpoint", "kill_step_3", "steps_executed", record_obj.result["steps_executed"], "steps")
    record("exp4_checkpoint", "kill_step_3", "checkpoint_step", record_obj.task.checkpoint_step, "steps")


def exp5_cgroup() -> None:
    run_id = f"aegisrt-exp5-{os.getpid()}-{int(time.time())}"
    isolation = CgroupIsolation(
        base=f"/sys/fs/cgroup/{run_id}",
        memory_max="64M",
        pids_max="16",
        cpu_weight="100",
    )
    if not isolation.enabled:
        record(
            "exp5_cgroup",
            "oom",
            "status",
            "unavailable",
            "text",
            isolation.setup_error or "cgroup v2 unavailable",
        )
        return
    db = RAW / "exp5-cgroup.db"
    trace = RAW / "exp5-cgroup-trace.jsonl"
    reset(db)
    reset(trace)
    with TaskStore(db) as store:
        store.create(Task(
            task_id="oom",
            app_id="experiment",
            role="Mock",
            payload={"steps": [{"kind": "tool", "tool": "allocate", "args": {"megabytes": 512}}]},
        ))
        store.create(make_task("healthy", delay=0.2))
        summary = Runtime(
            store,
            max_running=2,
            timeout_seconds=30,
            max_retries=0,
            isolation=isolation,
            trace_path=trace,
        ).run_all()
        oom_record = store.get_record("oom")
        healthy_record = store.get_record("healthy")
    residual_dirs = (
        [path.name for path in isolation.base.iterdir() if path.is_dir()]
        if isolation.base.exists()
        else []
    )
    isolation.cleanup_base()
    record("exp5_cgroup", "oom", "status", "completed", "text")
    record("exp5_cgroup", "oom", "failed", summary["failed"], "tasks")
    record("exp5_cgroup", "oom", "oom_state", oom_record.task.state.value, "state")
    record("exp5_cgroup", "oom", "error", oom_record.error or "", "text")
    record("exp5_cgroup", "oom", "oom_kills", isolation.oom_kills.get("oom", 0), "events")
    record("exp5_cgroup", "healthy", "succeeded", summary["succeeded"], "tasks")
    record(
        "exp5_cgroup",
        "healthy",
        "healthy_state",
        healthy_record.task.state.value,
        "state",
    )
    record("exp5_cgroup", "oom", "cgroup_enabled", isolation.enabled, "bool")
    record("exp5_cgroup", "oom", "memory_max", isolation.memory_max, "cgroup_value")
    record("exp5_cgroup", "oom", "pids_max", isolation.pids_max, "processes")
    record("exp5_cgroup", "oom", "cpu_weight", isolation.cpu_weight, "weight")
    record(
        "exp5_cgroup",
        "oom",
        "residual_cgroup_dirs",
        len(residual_dirs),
        "directories",
        ",".join(residual_dirs),
    )
    record(
        "exp5_cgroup",
        "oom",
        "base_removed",
        not isolation.base.exists(),
        "bool",
    )


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    exp1_makespan()
    exp2_scheduler()
    exp3_context()
    exp4_checkpoint()
    exp5_cgroup()

    jsonl = OUT / "experiments.jsonl"
    with jsonl.open("w", encoding="utf-8") as handle:
        for row in ROWS:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    csv_path = OUT / "summary.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=("experiment", "variant", "metric", "value", "unit", "note"),
        )
        writer.writeheader()
        writer.writerows(ROWS)

    print(json.dumps({"raw": str(jsonl), "csv": str(csv_path), "rows": len(ROWS)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
