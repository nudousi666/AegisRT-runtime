import unittest

from agentrt.models import Task
from agentrt.scheduler import order_ready


def make_task(task_id, *, priority=0, prefix_key=None, created_at="2026-01-01T00:00:00+00:00"):
    return Task(
        task_id=task_id,
        app_id="demo",
        role="Mock",
        payload={},
        priority=priority,
        prefix_key=prefix_key,
        created_at=created_at,
    )


class SchedulerTests(unittest.TestCase):
    def test_critical_path_beats_priority_and_arrival(self):
        tasks = [
            make_task("low-rank", priority=100, created_at="2026-01-01T00:00:00+00:00"),
            make_task("high-rank", priority=0, created_at="2026-01-02T00:00:00+00:00"),
        ]
        ordered = order_ready(tasks, {"low-rank": 1, "high-rank": 5})

        self.assertEqual([task.task_id for task in ordered], ["high-rank", "low-rank"])

    def test_prefix_match_is_second_level(self):
        tasks = [
            make_task("other", priority=10, prefix_key="other"),
            make_task("same", priority=0, prefix_key="shared"),
        ]
        ordered = order_ready(
            tasks, {"other": 3, "same": 3}, current_prefix="shared"
        )

        self.assertEqual([task.task_id for task in ordered], ["same", "other"])

    def test_priority_then_arrival_then_id(self):
        tasks = [
            make_task("b", priority=1, created_at="2026-01-01T00:00:01+00:00"),
            make_task("a", priority=1, created_at="2026-01-01T00:00:00+00:00"),
            make_task("c", priority=2, created_at="2026-01-01T00:00:02+00:00"),
        ]
        ordered = order_ready(tasks, {"a": 1, "b": 1, "c": 1})

        self.assertEqual([task.task_id for task in ordered], ["c", "a", "b"])


if __name__ == "__main__":
    unittest.main()
