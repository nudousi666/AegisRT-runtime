import tempfile
import unittest
from pathlib import Path

from agentrt.database import DuplicateTaskError, TaskStore
from agentrt.models import AgentState, Task


class TaskStoreTests(unittest.TestCase):
    def test_create_rejects_duplicate_task_id(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                first = Task(
                    task_id="duplicate-1",
                    app_id="demo",
                    role="MockAgent",
                    payload={"prompt": "first"},
                )
                second = Task(
                    task_id="duplicate-1",
                    app_id="demo",
                    role="MockAgent",
                    payload={"prompt": "second"},
                )
                store.create(first)

                with self.assertRaises(DuplicateTaskError):
                    store.create(second)

                self.assertEqual(store.get("duplicate-1"), first)

    def test_task_survives_a_new_store_instance(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "runtime.db"
            task = Task(
                task_id="persisted-1",
                app_id="demo",
                role="MockAgent",
                payload={"prompt": "hello"},
            )
            with TaskStore(db_path) as store:
                store.save(task)

            with TaskStore(db_path) as store:
                restored = store.get("persisted-1")

        self.assertEqual(restored, task)

    def test_record_persists_result_and_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                task = Task(
                    task_id="result-1",
                    app_id="demo",
                    role="MockAgent",
                    payload={"prompt": "hello"},
                    state=AgentState.SUCCEEDED,
                )
                store.save(task)
                store.set_result("result-1", {"text": "hello"})

                record = store.get_record("result-1")

        self.assertEqual(record.task, task)
        self.assertEqual(record.result, {"text": "hello"})
        self.assertIsNone(record.error)

    def test_missing_task_returns_none(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                self.assertIsNone(store.get("missing"))
                self.assertIsNone(store.get_record("missing"))


if __name__ == "__main__":
    unittest.main()
