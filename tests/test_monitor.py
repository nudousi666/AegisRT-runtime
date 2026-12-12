import json
import os
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path


class TraceConcurrencyTests(unittest.TestCase):
    def test_parallel_processes_write_complete_jsonl_lines(self):
        root = Path(__file__).resolve().parents[1] / ".tmp-tests"
        root.mkdir(parents=True, exist_ok=True)
        directory = root / f"trace-{uuid.uuid4().hex}"
        directory.mkdir()
        trace_path = directory / "trace.jsonl"
        try:
            env = os.environ.copy()
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
            processes = [
                subprocess.Popen(
                    [
                        sys.executable,
                        "-c",
                        (
                            "from agentrt.monitor import TraceWriter;"
                            f"writer=TraceWriter({str(trace_path)!r});"
                            "[writer.emit('event', worker="
                            f"{worker}, sequence=j) for j in range(50)]"
                        ),
                    ],
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                for worker in range(8)
            ]
            for process in processes:
                stdout, stderr = process.communicate(timeout=20)
                self.assertEqual(process.returncode, 0, f"{stdout}\n{stderr}")

            records = [
                json.loads(line)
                for line in trace_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            self.assertEqual(len(records), 400)
            self.assertTrue(all(record["event"] == "event" for record in records))
        finally:
            shutil.rmtree(directory, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
