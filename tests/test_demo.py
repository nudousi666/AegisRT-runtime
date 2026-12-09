import json
import shutil
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path

from agentrt.database import TaskStore
from agentrt.demo import REVIEW_AREAS, run_demo


@contextmanager
def test_workspace():
    root = Path(__file__).resolve().parents[1] / ".tmp-tests"
    root.mkdir(parents=True, exist_ok=True)
    workspace = root / f"demo-{uuid.uuid4().hex}"
    workspace.mkdir()
    try:
        yield workspace
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


class DemoTests(unittest.TestCase):
    def run_demo_once(self, directory: Path, *, crash_reviewer=None):
        directory.mkdir(parents=True, exist_ok=True)
        db_path = directory / "runtime.db"
        trace_path = directory / "trace.jsonl"
        with TaskStore(db_path) as store:
            result = run_demo(
                store,
                max_running=4,
                trace_path=trace_path,
                prefix="demo",
                crash_reviewer=crash_reviewer,
            )
            records = {
                task.task_id: store.get_record(task.task_id)
                for task in store.list_tasks()
            }
        events = [
            json.loads(line)
            for line in trace_path.read_text(encoding="utf-8").splitlines()
        ]
        return result, records, events

    def test_code_review_demo_runs_real_patch_and_repository_tests(self):
        with test_workspace() as temp_dir:
            result, _records, _events = self.run_demo_once(temp_dir)

            self.assertEqual(result["summary"]["succeeded"], 8)
            self.assertEqual(result["summary"]["max_observed_running"], 4)
            self.assertGreater(result["context_stats"]["dedup_ratio"], 3.0)
            self.assertEqual(set(result["report"]["reviewers"]), set(REVIEW_AREAS))
            self.assertFalse(result["report"]["initial_tests"]["passed"])
            self.assertTrue(result["report"]["tests"]["passed"])
            self.assertEqual(
                set(result["report"]["patch"]["files"]),
                {"auth.py", "api.py", "storage.py"},
            )
            self.assertIn("--- auth.py", result["report"]["patch"]["diff"])
            self.assertRegex(result["summary_digest"], r"^[0-9a-f]{64}$")
            states = {item["state"] for item in result["tasks"]}
            self.assertEqual(states, {"SUCCEEDED"})

    def test_reviewer_crash_is_retried_and_demo_still_completes(self):
        with test_workspace() as directory:
            baseline, _records, _events = self.run_demo_once(directory / "baseline")
            crashed, records, events = self.run_demo_once(
                directory / "crashed",
                crash_reviewer="storage",
            )

            crashed_record = records["demo-reviewer-storage"]
            self.assertEqual(crashed["summary"]["succeeded"], 8)
            self.assertEqual(crashed_record.task.retry_count, 1)
            self.assertEqual(crashed["summary_digest"], baseline["summary_digest"])
            event_names = [event["event"] for event in events]
            self.assertIn("worker_crash_injected", event_names)
            self.assertIn("retry_scheduled", event_names)
            self.assertIn("task_succeeded", event_names)

    def test_two_demo_runs_have_identical_summary_digest(self):
        with test_workspace() as root:
            (root / "one").mkdir()
            (root / "two").mkdir()
            first, _records_one, _events_one = self.run_demo_once(root / "one")
            second, _records_two, _events_two = self.run_demo_once(root / "two")

            self.assertEqual(first["summary_digest"], second["summary_digest"])
            self.assertEqual(first["report"], second["report"])


if __name__ == "__main__":
    unittest.main()
