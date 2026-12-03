import tempfile
import unittest
from pathlib import Path

from agentrt.database import TaskStore
from agentrt.demo import run_demo


class DemoTests(unittest.TestCase):
    def test_code_review_demo_completes_with_shared_context(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with TaskStore(Path(temp_dir) / "runtime.db") as store:
                result = run_demo(store, max_running=4, trace_path=None)

                self.assertEqual(result["summary"]["succeeded"], 8)
                self.assertEqual(result["summary"]["max_observed_running"], 4)
                self.assertGreater(result["context_stats"]["dedup_ratio"], 3.0)
                states = {item["state"] for item in result["tasks"]}
                self.assertEqual(states, {"SUCCEEDED"})


if __name__ == "__main__":
    unittest.main()
