# AgentRuntime Interfaces v0.2

Date: 2026-12-03

## 1. Scope

Version 0.1 freezes only the single-task vertical slice:

```text
PENDING -> READY -> RUNNING -> SUCCEEDED
                           \-> FAILED
```

The Runtime control plane is the only writer of task state. A Worker reads one
Task, calls MockLLM, and emits one `TASK_RESULT`. It never updates task state.

This version does not define DAG scheduling, context storage, checkpoints, IPC,
cgroup isolation, retries, or real LLM adapters.

## 2. `AgentState`

The string values are stable:

```text
PENDING, READY, RUNNING, SUCCEEDED, FAILED,
WAITING_IO, RETRY_WAIT, CANCELLED, BLOCKED
```

Allowed transitions:

| From | To |
|---|---|
| `PENDING` | `READY`, `BLOCKED`, `CANCELLED` |
| `READY` | `RUNNING`, `CANCELLED` |
| `RUNNING` | `WAITING_IO`, `SUCCEEDED`, `FAILED`, `CANCELLED` |
| `WAITING_IO` | `RUNNING`, `FAILED`, `CANCELLED` |
| `FAILED` | `RETRY_WAIT`, `CANCELLED` |
| `RETRY_WAIT` | `READY`, `CANCELLED` |
| `BLOCKED` | `READY`, `CANCELLED` |
| `SUCCEEDED` | none |
| `CANCELLED` | none |

Same-state transitions are rejected. A rejected transition raises
`InvalidTransition` and leaves the object unchanged.

## 3. `Task`

`Task` is a JSON-serializable Python dataclass. Required caller inputs are
`app_id`, `role`, and a JSON object `payload`.

| Field | Type | Default |
|---|---|---|
| `task_id` | non-empty string | UUID4 hex |
| `app_id` | non-empty string | required |
| `role` | non-empty string | required |
| `payload` | JSON object | required |
| `state` | `AgentState` | `PENDING` |
| `deps` | tuple of task IDs | `()` |
| `priority` | integer | `0` |
| `prefix_key` | string or null | `None` |
| `context_id` | string or null | `None` |
| `estimated_time` | non-negative float | `0.0` |
| `retry_count` | non-negative integer | `0` |
| `checkpoint_step` | non-negative integer | `0` |
| `created_at` | ISO-8601 UTC string | current UTC time |

Methods:

```python
task.transition_to(AgentState.READY) -> None
task.to_dict() -> dict[str, object]
Task.from_dict(data) -> Task
```

`from_dict` rejects unknown fields, invalid JSON payloads, and invalid states.
`deps`, `prefix_key`, and `context_id` are carried for interface compatibility
but have no scheduling or context behavior in v0.1.

## 4. `AgentControlBlock`

The Agent Control Block mirrors the task identity and runtime execution
metadata:

| Field | Type |
|---|---|
| `task_id` | string |
| `app_id` | string |
| `role` | string |
| `state` | `AgentState` |
| `pid` | integer or null |
| `cgroup_path` | string or null |
| `context_refs` | tuple of strings |
| `mailbox_id` | string |
| `priority` | integer |
| `resource_request` | JSON object |
| `retry_count` | integer |
| `checkpoint_id` | string or null |

`AgentControlBlock.from_task(task)` creates the block. `attach_worker(pid,
cgroup_path=None)` records process metadata. The block uses the same transition
validation as `Task`. Worker process creation, cgroup setup, and mailbox behavior
are outside v0.1.

## 5. `TaskResult`

Workers emit exactly one JSON object with:

| Field | Type |
|---|---|
| `message_type` | literal `"TASK_RESULT"` |
| `task_id` | string |
| `status` | `"SUCCEEDED"` or `"FAILED"` |
| `worker_pid` | positive integer |
| `result` | JSON object or null |
| `error` | string or null |
| `started_at` | ISO-8601 UTC string |
| `finished_at` | ISO-8601 UTC string |

`TaskResult.from_dict()` validates the envelope. A successful result must have a
result object and no error. A failed result must have an error string.

## 6. Worker process protocol

Command:

```text
python -m agentrt.worker
```

Input: one Task JSON object on stdin.

Success output: one `TASK_RESULT` JSON object on stdout with status `SUCCEEDED`,
exit code 0, and `result.text == "hello"` for the default MockLLM payload.

Expected task failure: one `TASK_RESULT` JSON object on stdout with status
`FAILED` and a non-zero exit code.

Malformed input: a diagnostic on stderr and a non-zero exit code.

Diagnostics never share stdout with the result envelope.

## 7. `agentctl` CLI

Global option:

```text
--db PATH    SQLite task store, default: agentrt.db
```

Submit:

```text
agentctl [--db PATH] submit --app-id APP --role ROLE [--payload JSON] [--task-id ID]
```

The command inserts a `PENDING` task and prints:

```json
{"task": {...}}
```

If `--task-id` matches an existing task, submission is rejected with a non-zero
exit code. The existing row is not overwritten.

Run:

```text
agentctl [--db PATH] run TASK_ID [--timeout SECONDS]
```

The command loads the task, advances `PENDING -> READY -> RUNNING`, starts an
independent Worker process, validates the `TASK_RESULT`, and records either
`SUCCEEDED` or `FAILED`. It prints:

```json
{"task": {...}, "result": {...}, "error": null}
```

Exit code is 0 only after a successful result is recorded.

Worker timeout, malformed output, missing output, and unexpected exit are
converted into explicit failures. Those failures must not crash the Runtime.

Cancel:

```text
agentctl [--db PATH] cancel TASK_ID
```

`PENDING` and `READY` tasks can be cancelled explicitly. They move to
`CANCELLED`, the error field records `task cancelled by user`, and the command
returns exit code 0. Terminal tasks cannot be cancelled.

During `run`, a user interrupt moves the task from `RUNNING` to `CANCELLED` and
records a cancellation error.

## 8. Minimal persistence boundary

`TaskStore` is the v0.1 SQLite adapter. It has these operations:

```python
TaskStore(path)
store.create(task)
store.save(task)
store.get(task_id)
store.set_result(task_id, result, error=None)
store.get_record(task_id)
```

`create()` inserts a new task and raises `DuplicateTaskError` for an existing
task ID. `save()` updates a task snapshot and is reserved for Runtime state
transitions.

Only the task snapshot, final result object, failure reason, and update time are
stored. No DAG edges, mailbox, effect journal, or checkpoint tables exist in
v0.2.
