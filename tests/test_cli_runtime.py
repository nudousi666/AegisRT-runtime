import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class AgentctlRuntimeTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "agentrt.cli", *args],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

    def submit(self, db_path, task_id, *, deps=(), payload=None):
        args = [
            "--db",
            str(db_path),
            "submit",
            "--task-id",
            task_id,
            "--app-id",
            "demo",
            "--role",
            "Mock",
            "--payload",
            json.dumps(payload or {"prompt": task_id, "delay_seconds": 0}),
        ]
        for dep in deps:
            args.extend(["--dep", dep])
        return self.run_cli(*args)

    def test_run_all_and_status(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "runtime.db"
            trace_path = Path(temp_dir) / "trace.jsonl"

            for task_id in ("A", "B", "C"):
                submitted = self.submit(db_path, task_id)
                self.assertEqual(submitted.returncode, 0, submitted.stderr)
            with_deps = self.submit(db_path, "D", deps=("B", "C"))
            self.assertEqual(with_deps.returncode, 0, with_deps.stderr)

            completed = self.run_cli(
                "--db",
                str(db_path),
                "run-all",
                "--max-running",
                "2",
                "--timeout",
                "10",
                "--retries",
                "0",
                "--trace",
                str(trace_path),
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            output = json.loads(completed.stdout)
            self.assertEqual(output["summary"]["succeeded"], 4)
            self.assertTrue(trace_path.exists())

            status = self.run_cli("--db", str(db_path), "status")
            snapshot = json.loads(status.stdout)
            self.assertEqual(snapshot["total"], 4)
            self.assertEqual(snapshot["states"].get("SUCCEEDED"), 4)

    def test_cycle_is_reported_without_starting_workers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "runtime.db"
            first = self.submit(db_path, "A", deps=("B",))
            second = self.submit(db_path, "B", deps=("A",))
            self.assertEqual(first.returncode, 0, first.stderr)
            # B depends on A, so submitting B after A is accepted; the runtime must
            # reject the cycle before spawning any worker.
            self.assertEqual(second.returncode, 0, second.stderr)

            completed = self.run_cli(
                "--db", str(db_path), "run-all", "--max-running", "2"
            )

            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("cycle", completed.stderr.lower())

    def test_demo_command_finishes_eight_tasks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "demo.db"
            trace_path = Path(temp_dir) / "demo.jsonl"
            completed = self.run_cli(
                "--db",
                str(db_path),
                "demo",
                "--max-running",
                "4",
                "--trace",
                str(trace_path),
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            output = json.loads(completed.stdout)
            self.assertEqual(output["summary"]["succeeded"], 8)
            self.assertGreater(output["context_stats"]["dedup_ratio"], 1.0)
            self.assertTrue(trace_path.exists())

    def test_demo_cli_recovers_a_crashed_reviewer(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "demo.db"
            trace_path = Path(temp_dir) / "demo.jsonl"
            completed = self.run_cli(
                "--db",
                str(db_path),
                "demo",
                "--max-running",
                "4",
                "--trace",
                str(trace_path),
                "--crash-reviewer",
                "storage",
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            output = json.loads(completed.stdout)
            self.assertEqual(output["summary"]["succeeded"], 8)
            self.assertTrue(output["report"]["tests"]["passed"])
            self.assertEqual(len(output["report"]["reviewers"]), 4)
            self.assertRegex(output["summary_digest"], r"^[0-9a-f]{64}$")
            events = [
                json.loads(line)
                for line in trace_path.read_text(encoding="utf-8").splitlines()
            ]
            names = [event["event"] for event in events]
            self.assertIn("worker_crash_injected", names)
            self.assertIn("retry_scheduled", names)



if __name__ == "__main__":
    unittest.main()
