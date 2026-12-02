import json
import unittest

from agentrt.models import (
    AgentControlBlock,
    AgentState,
    InvalidTransition,
    Task,
    TaskResult,
)


def make_task(**overrides):
    values = {
        "task_id": "task-1",
        "app_id": "demo",
        "role": "MockAgent",
        "payload": {"prompt": "hello"},
    }
    values.update(overrides)
    return Task(**values)


class AgentStateTests(unittest.TestCase):
    def test_task_round_trip_preserves_public_fields(self):
        task = make_task(priority=7, deps=("upstream",), prefix_key="shared")

        restored = Task.from_dict(task.to_dict())

        self.assertEqual(task, restored)
        self.assertEqual(restored.state, AgentState.PENDING)
        self.assertEqual(restored.priority, 7)
        self.assertEqual(restored.deps, ("upstream",))

    def test_single_task_success_path_is_allowed(self):
        task = make_task()

        task.transition_to(AgentState.READY)
        task.transition_to(AgentState.RUNNING)
        task.transition_to(AgentState.SUCCEEDED)

        self.assertEqual(task.state, AgentState.SUCCEEDED)

    def test_illegal_transition_does_not_mutate_task(self):
        task = make_task()

        with self.assertRaises(InvalidTransition):
            task.transition_to(AgentState.RUNNING)

        self.assertEqual(task.state, AgentState.PENDING)

    def test_same_state_transition_is_rejected(self):
        task = make_task()

        with self.assertRaises(InvalidTransition):
            task.transition_to(AgentState.PENDING)

    def test_terminal_state_cannot_transition(self):
        task = make_task(state=AgentState.SUCCEEDED)

        with self.assertRaises(InvalidTransition):
            task.transition_to(AgentState.FAILED)

    def test_payload_must_be_json_object(self):
        with self.assertRaises(ValueError):
            Task(app_id="demo", role="MockAgent", payload=["not", "an", "object"])

    def test_from_dict_rejects_unknown_fields(self):
        data = make_task().to_dict()
        data["future_field"] = "not defined in v0.1"

        with self.assertRaises(ValueError):
            Task.from_dict(data)

    def test_from_dict_rejects_invalid_state_value(self):
        data = make_task().to_dict()
        data["state"] = "NOT_A_STATE"

        with self.assertRaises(ValueError):
            Task.from_dict(data)


class AgentControlBlockTests(unittest.TestCase):
    def test_control_block_copies_task_identity_and_attaches_pid(self):
        task = make_task(priority=4, retry_count=2, checkpoint_step=3)

        block = AgentControlBlock.from_task(task)
        block.attach_worker(4321)
        payload = block.to_dict()

        self.assertEqual(block.task_id, "task-1")
        self.assertEqual(block.state, AgentState.PENDING)
        self.assertEqual(block.mailbox_id, "task-1")
        self.assertEqual(block.pid, 4321)
        self.assertEqual(payload["context_refs"], [])
        self.assertEqual(payload["priority"], 4)

    def test_control_block_uses_same_transition_rules(self):
        block = AgentControlBlock.from_task(make_task())

        block.transition_to(AgentState.READY)

        with self.assertRaises(InvalidTransition):
            block.transition_to(AgentState.SUCCEEDED)
        self.assertEqual(block.state, AgentState.READY)


class TaskResultTests(unittest.TestCase):
    def test_success_result_round_trip(self):
        result = TaskResult.success(
            task_id="task-1",
            worker_pid=4321,
            result={"text": "hello"},
        )

        restored = TaskResult.from_dict(json.loads(json.dumps(result.to_dict())))

        self.assertEqual(restored, result)
        self.assertEqual(restored.message_type, "TASK_RESULT")

    def test_failed_result_requires_error(self):
        with self.assertRaises(ValueError):
            TaskResult.failure(
                task_id="task-1",
                worker_pid=4321,
                error="",
            )


if __name__ == "__main__":
    unittest.main()
