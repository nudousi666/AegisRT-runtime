import tempfile
import unittest
from pathlib import Path

from agentrt.context import ContextStore
from agentrt.database import TaskStore


class ContextStoreTests(unittest.TestCase):
    def test_same_content_is_stored_once(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                context = ContextStore(store)
                first = context.create(["same block"])
                second = context.create(["same block"])
                stats = context.stats()

                self.assertEqual(context.block_ids(first), context.block_ids(second))
                self.assertEqual(stats["block_count"], 1)
                self.assertEqual(len(context.read(first)), 1)

    def test_fork_does_not_mutate_parent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                context = ContextStore(store)
                parent = context.create(["parent"])
                child = context.fork(parent, ["child"])

                self.assertEqual(len(context.block_ids(parent)), 1)
                self.assertEqual(len(context.block_ids(child)), 2)
                self.assertNotEqual(context.block_ids(parent), context.block_ids(child))

    def test_shared_block_is_counted_once_in_physical_bytes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                context = ContextStore(store)
                base = context.create(["shared " * 200])
                for index in range(4):
                    context.fork(base, [f"child-{index}"])
                stats = context.stats()

                self.assertGreater(stats["logical_bytes"], stats["physical_bytes"])
                self.assertGreater(stats["dedup_ratio"], 1.0)
                self.assertEqual(stats["block_count"], 5)

    def test_large_text_is_compressed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                context = ContextStore(store)
                text = "shared context " * 500
                context_id = context.create([text])
                block_id = context.block_ids(context_id)[0]
                block = store.get_block(block_id)

                self.assertEqual(block["codec"], "zlib")
                self.assertLess(block["stored_size"], block["raw_size"])
                self.assertEqual(context.read(context_id)[0].decode("utf-8"), text)


if __name__ == "__main__":
    unittest.main()
