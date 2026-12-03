import tempfile
import unittest
from pathlib import Path

from agentrt.database import TaskStore
from agentrt.ipc import Mailbox


class MailboxTests(unittest.TestCase):
    def test_unacked_message_survives_a_new_store_instance(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "runtime.db"
            with TaskStore(db_path) as store:
                mailbox = Mailbox(store)
                mailbox.send("task-1", sender="planner", kind="note", payload={"n": 1})

            with TaskStore(db_path) as store:
                mailbox = Mailbox(store)
                messages = mailbox.receive("task-1")

                self.assertEqual(len(messages), 1)
                self.assertEqual(messages[0].payload, {"n": 1})
                self.assertEqual(mailbox.pending("task-1"), 1)

    def test_ack_removes_message_from_pending(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                mailbox = Mailbox(store)
                message_id = mailbox.send(
                    "task-1", sender="planner", kind="note", payload={}
                )
                mailbox.ack(message_id)

                self.assertEqual(mailbox.receive("task-1"), [])
                self.assertEqual(mailbox.pending("task-1"), 0)

    def test_dedupe_key_returns_same_message(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                mailbox = Mailbox(store)
                first = mailbox.send(
                    "task-1",
                    sender="planner",
                    kind="note",
                    payload={},
                    dedupe_key="same",
                )
                second = mailbox.send(
                    "task-1",
                    sender="planner",
                    kind="note",
                    payload={},
                    dedupe_key="same",
                )

                self.assertEqual(first, second)
                self.assertEqual(len(mailbox.receive("task-1")), 1)


if __name__ == "__main__":
    unittest.main()
