import json
import os
import subprocess
import sys
import unittest

from agentrt.models import AgentState, Task, TaskResult


def worker_input(**overrides):
    values = {
        "task_id": "task-worker-1",
        "app_id": "demo",
        "role": "MockAgent",
        "payload": {"prompt": "hello"},
        "state": AgentState.RUNNING,
    }
    values.update(overrides)
    return json.dumps(Task(**values).to_dict())


class WorkerProcessTests(unittest.TestCase):
    def run_worker(self, stdin):
        return subprocess.run(
            [sys.executable, "-m", "agentrt.worker"],
            input=stdin,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

    def test_worker_runs_in_independent_process_and_returns_result(self):
        completed = self.run_worker(worker_input())
        output = json.loads(completed.stdout)
        result = TaskResult.from_dict(output)

        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(result.status, AgentState.SUCCEEDED.value)
        self.assertEqual(result.task_id, "task-worker-1")
        self.assertEqual(result.result, {"text": "hello"})
        self.assertNotEqual(result.worker_pid, os.getpid())
        self.assertEqual(completed.stderr, "")

    def test_worker_converts_bad_prompt_to_failed_result(self):
        completed = self.run_worker(
            worker_input(payload={"prompt": {"not": "a string"}})
        )
        result = TaskResult.from_dict(json.loads(completed.stdout))

        self.assertNotEqual(completed.returncode, 0)
        self.assertEqual(result.status, AgentState.FAILED.value)
        self.assertIn("prompt", result.error)

    def test_malformed_json_exits_without_a_result_envelope(self):
        completed = self.run_worker("{not-json")

        self.assertNotEqual(completed.returncode, 0)
        self.assertEqual(completed.stdout, "")
        self.assertIn("invalid task json", completed.stderr.lower())


if __name__ == "__main__":
    unittest.main()
