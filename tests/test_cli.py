import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agentrt.cli import run_task
from agentrt.database import TaskStore
from agentrt.models import AgentState, Task


class AgentctlTests(unittest.TestCase):
    def run_agentctl(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "agentrt.cli", *args],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

    def test_submit_then_run_reaches_succeeded(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "runtime.db")
            submitted = self.run_agentctl(
                "--db",
                db_path,
                "submit",
                "--app-id",
                "demo",
                "--role",
                "MockAgent",
                "--payload",
                '{"prompt":"hello"}',
            )

            self.assertEqual(submitted.returncode, 0, submitted.stderr)
            submitted_task = json.loads(submitted.stdout)["task"]
            self.assertEqual(submitted_task["state"], "PENDING")

            completed = self.run_agentctl(
                "--db",
                db_path,
                "run",
                submitted_task["task_id"],
            )
            output = json.loads(completed.stdout)

            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(output["task"]["state"], "SUCCEEDED")
            self.assertEqual(output["result"]["text"], "hello")
            self.assertEqual(output["error"], None)
            self.assertNotEqual(output["result"]["worker_pid"], None)

    def test_unknown_task_returns_nonzero_exit(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            completed = self.run_agentctl(
                "--db",
                str(Path(temp_dir) / "runtime.db"),
                "run",
                "missing",
            )

        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("not found", completed.stderr.lower())

    def test_worker_without_result_becomes_failed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                task = Task(
                    task_id="no-output",
                    app_id="demo",
                    role="MockAgent",
                    payload={"prompt": "hello"},
                )
                store.save(task)

                result_task = run_task(
                    store,
                    task.task_id,
                    worker_command=[sys.executable, "-c", "pass"],
                )
                record = store.get_record(task.task_id)

        self.assertEqual(result_task.state, AgentState.FAILED)
        self.assertIn("without a valid TASK_RESULT", record.error)

    def test_malformed_worker_output_becomes_failed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                task = Task(
                    task_id="bad-output",
                    app_id="demo",
                    role="MockAgent",
                    payload={"prompt": "hello"},
                )
                store.save(task)

                result_task = run_task(
                    store,
                    task.task_id,
                    worker_command=[sys.executable, "-c", "print('{bad json')"],
                )
                record = store.get_record(task.task_id)

        self.assertEqual(result_task.state, AgentState.FAILED)
        self.assertIn("invalid JSON", record.error)

    def test_worker_timeout_becomes_failed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                task = Task(
                    task_id="timeout",
                    app_id="demo",
                    role="MockAgent",
                    payload={"prompt": "hello"},
                )
                store.save(task)

                result_task = run_task(
                    store,
                    task.task_id,
                    worker_command=[
                        sys.executable,
                        "-c",
                        "import time; time.sleep(5)",
                    ],
                    timeout_seconds=0.1,
                )
                record = store.get_record(task.task_id)

        self.assertEqual(result_task.state, AgentState.FAILED)
        self.assertIn("timed out", record.error)


if __name__ == "__main__":
    unittest.main()
