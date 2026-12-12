import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agentrt.dag import DagError
from agentrt.database import TaskStore
from agentrt.isolation import CgroupError
from agentrt.models import AgentState, Task
from agentrt.runtime import Runtime


def task(task_id, **overrides):
    values = {
        "task_id": task_id,
        "app_id": "demo",
        "role": "Mock",
        "payload": {"prompt": task_id, "delay_seconds": 0},
    }
    values.update(overrides)
    return Task(**values)


class RuntimeTests(unittest.TestCase):
    def test_worker_protocol_uses_utf8_under_utf8_parent_environment(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                store.create(
                    task(
                        "unicode",
                        payload={"prompt": "你好", "delay_seconds": 0},
                    )
                )
                with mock.patch.dict(
                    os.environ,
                    {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
                ):
                    summary = Runtime(
                        store,
                        max_running=1,
                        timeout_seconds=10,
                        max_retries=0,
                    ).run_all()
                record = store.get_record("unicode")

        self.assertEqual(summary["succeeded"], 1)
        self.assertEqual(record.result["text"], "你好")

    def test_cgroup_attach_failure_fails_task_instead_of_running_unisolated(self):
        class FailingIsolation:
            enabled = True

            @staticmethod
            def attach(pid: int, task_id: str) -> None:
                raise CgroupError("controller delegation denied")

            @staticmethod
            def cleanup(task_id: str) -> None:
                return

            @staticmethod
            def cgroup_path(task_id: str) -> Path:
                return Path("/tmp") / task_id

        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                store.create(task("A"))
                summary = Runtime(
                    store,
                    max_running=1,
                    timeout_seconds=10,
                    max_retries=0,
                    isolation=FailingIsolation(),
                ).run_all()
                record = store.get_record("A")

        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["succeeded"], 0)
        self.assertEqual(record.task.state, AgentState.FAILED)
        self.assertIn("cgroup isolation failed", record.error)

    def test_cgroup_failure_does_not_stop_unrelated_task(self):
        class SelectiveIsolation:
            enabled = True
            memory_max = "64M"
            pids_max = "32"
            cpu_weight = "100"

            @staticmethod
            def attach(pid: int, task_id: str) -> None:
                if task_id == "isolated":
                    raise CgroupError("controller delegation denied")

            @staticmethod
            def cleanup(task_id: str) -> None:
                return

            @staticmethod
            def cgroup_path(task_id: str) -> Path:
                return Path("/tmp") / task_id

        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                store.create(task("isolated"))
                store.create(task("healthy"))
                summary = Runtime(
                    store,
                    max_running=2,
                    timeout_seconds=10,
                    max_retries=0,
                    isolation=SelectiveIsolation(),
                ).run_all()

                self.assertEqual(store.get("healthy").state, AgentState.SUCCEEDED)
                self.assertEqual(store.get("isolated").state, AgentState.FAILED)
                self.assertEqual(summary["failed"], 1)
                self.assertEqual(summary["succeeded"], 1)

    def test_dag_runs_to_completion_with_concurrency_limit(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                for index in range(4):
                    store.create(
                        task(
                            f"T{index}",
                            payload={"prompt": str(index), "delay_seconds": 0.15},
                        )
                    )
                runtime = Runtime(
                    store, max_running=2, timeout_seconds=10, max_retries=0
                )
                summary = runtime.run_all()

                self.assertEqual(summary["succeeded"], 4)
                self.assertLessEqual(summary["max_observed_running"], 2)

    def test_failure_propagates_to_transitive_descendants(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                store.create(
                    task("A", payload={"prompt": "A", "fail_at_step": 1})
                )
                store.create(task("B", deps=("A",)))
                store.create(task("C", deps=("B",)))
                summary = Runtime(
                    store, max_running=2, timeout_seconds=10, max_retries=0
                ).run_all()

                self.assertEqual(summary["failed"], 1)
                self.assertEqual(summary["blocked"], 2)
                self.assertEqual(store.get("B").state, AgentState.BLOCKED)
                self.assertEqual(store.get("C").state, AgentState.BLOCKED)

    def test_checkpoint_resumes_after_third_step_kill(self):
        steps = [
            {"kind": "llm", "prompt": "one", "delay_seconds": 0},
            {"kind": "tool", "tool": "append", "args": {"text": "x", "suffix": "y"}},
            {"kind": "llm", "prompt": "three", "delay_seconds": 0},
            {"kind": "tool", "tool": "upper", "args": {"text": "done"}},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                store.create(
                    task("C", payload={"steps": steps, "kill_at_step": 3})
                )
                summary = Runtime(
                    store, max_running=1, timeout_seconds=10, max_retries=1
                ).run_all()
                record = store.get_record("C")

                self.assertEqual(summary["succeeded"], 1)
                self.assertEqual(record.task.state, AgentState.SUCCEEDED)
                self.assertEqual(record.task.retry_count, 1)
                self.assertEqual(record.task.checkpoint_step, 4)
                self.assertEqual(record.result["resumed_from"], 2)
                self.assertEqual(record.result["steps_executed"], 2)

    def test_effect_journal_prevents_duplicate_tool_call(self):
        steps = [
            {"kind": "tool", "tool": "append", "args": {"text": "x", "suffix": "y"}},
            {"kind": "llm", "prompt": "two", "delay_seconds": 0},
            {"kind": "tool", "tool": "upper", "args": {"text": "done"}},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                store.create(
                    task(
                        "E",
                        payload={
                            "steps": steps,
                            "crash_after_effect_step": 1,
                        },
                    )
                )
                summary = Runtime(
                    store, max_running=1, timeout_seconds=10, max_retries=1
                ).run_all()
                record = store.get_record("E")

                self.assertEqual(summary["succeeded"], 1)
                self.assertEqual(record.result["replayed_effects"], 1)
                self.assertEqual(store.effect_count("E"), 2)

    def test_worker_timeout_becomes_failed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                store.create(
                    task(
                        "slow",
                        payload={
                            "steps": [
                                {
                                    "kind": "llm",
                                    "prompt": "slow",
                                    "delay_seconds": 2,
                                }
                            ]
                        },
                    )
                )
                summary = Runtime(
                    store, max_running=1, timeout_seconds=0.1, max_retries=0
                ).run_all()
                record = store.get_record("slow")

                self.assertEqual(summary["failed"], 1)
                self.assertEqual(record.task.state, AgentState.FAILED)
                self.assertIn("timed out", record.error)

    def test_cycle_is_rejected_before_workers_start(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                store.create(task("A", deps=("B",)))
                store.create(task("B", deps=("A",)))

                with self.assertRaises(DagError):
                    Runtime(store, max_running=2).run_all()

    def test_trace_records_retry_and_checkpoint(self):
        steps = [
            {"kind": "llm", "prompt": "one", "delay_seconds": 0},
            {"kind": "llm", "prompt": "two", "delay_seconds": 0},
            {"kind": "llm", "prompt": "three", "delay_seconds": 0},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            trace_path = Path(temp_dir) / "trace.jsonl"
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                store.create(
                    task("C", payload={"steps": steps, "kill_at_step": 3})
                )
                Runtime(
                    store,
                    max_running=1,
                    timeout_seconds=10,
                    max_retries=1,
                    trace_path=trace_path,
                ).run_all()
                events = [
                    json.loads(line)["event"]
                    for line in trace_path.read_text(encoding="utf-8").splitlines()
                ]

                self.assertIn("retry_scheduled", events)
                self.assertIn("step_committed", events)
                self.assertIn("task_succeeded", events)

    def test_fifo_and_critical_start_different_tasks(self):
        def first_started(directory: Path, mode: str) -> str:
            trace_path = directory / f"{mode}.jsonl"
            with TaskStore(directory / f"{mode}.db") as store:
                for task_id in ("short-1", "short-2"):
                    store.create(task(task_id, payload={"prompt": task_id, "delay_seconds": 0.05}))
                store.create(task("chain-a", payload={"prompt": "a", "delay_seconds": 0.05}))
                store.create(task("chain-b", deps=("chain-a",), payload={"prompt": "b", "delay_seconds": 0.05}))
                Runtime(
                    store,
                    max_running=1,
                    timeout_seconds=10,
                    max_retries=0,
                    trace_path=trace_path,
                    scheduler_mode=mode,
                ).run_all()
            for line in trace_path.read_text(encoding="utf-8").splitlines():
                event = json.loads(line)
                if event["event"] == "worker_started":
                    return event["task_id"]
            raise AssertionError("no worker_started event")

        with tempfile.TemporaryDirectory() as temp_dir:
            directory = Path(temp_dir)
            self.assertEqual(first_started(directory, "fifo"), "short-1")
            self.assertEqual(first_started(directory, "critical"), "chain-a")


if __name__ == "__main__":
    unittest.main()
