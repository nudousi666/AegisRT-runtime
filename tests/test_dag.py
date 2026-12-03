import unittest

from agentrt.dag import Dag, DagError
from agentrt.models import AgentState, Task


def make_task(task_id, *, deps=(), state=AgentState.PENDING, priority=0, prefix_key=None):
    return Task(
        task_id=task_id,
        app_id="demo",
        role="Mock",
        payload={"prompt": task_id},
        deps=deps,
        state=state,
        priority=priority,
        prefix_key=prefix_key,
    )


class DagTests(unittest.TestCase):
    def test_critical_rank_prefers_long_downstream_chain(self):
        tasks = [
            make_task("A"),
            make_task("B", deps=("A",)),
            make_task("C", deps=("B",)),
            make_task("D"),
        ]

        ranks = Dag(tasks).critical_ranks()

        self.assertEqual(ranks["A"], 3)
        self.assertEqual(ranks["B"], 2)
        self.assertEqual(ranks["C"], 1)
        self.assertEqual(ranks["D"], 1)

    def test_cycle_is_rejected(self):
        with self.assertRaises(DagError):
            Dag([make_task("A", deps=("B",)), make_task("B", deps=("A",))])

    def test_missing_dependency_is_rejected(self):
        with self.assertRaises(DagError):
            Dag([make_task("A", deps=("missing",))])

    def test_ready_and_blocked_propagation(self):
        a = make_task("A")
        b = make_task("B", deps=("A",))
        c = make_task("C", deps=("B",))
        dag = Dag([a, b, c])

        self.assertEqual([task.task_id for task in dag.ready_tasks()], ["A"])
        a.state = AgentState.SUCCEEDED
        self.assertEqual([task.task_id for task in dag.ready_tasks()], ["B"])

        a.state = AgentState.FAILED
        b.state = AgentState.BLOCKED
        c.state = AgentState.PENDING
        blocked = Dag([a, b, c]).blocked_tasks()
        self.assertEqual({task.task_id for task in blocked}, {"B", "C"})


if __name__ == "__main__":
    unittest.main()
