# AgentRuntime Interfaces v0.6

Date: 2026-12-09

## 1. Scope

Version 0.6 implements the core closed loop:

```text
submit -> DAG validation -> READY ordering -> independent Worker
       -> step checkpoint / effect journal -> TASK_RESULT
       -> SUCCEEDED | FAILED | BLOCKED
       -> retry from last committed step after a crash
```

It also includes mailbox IPC, content-addressed context, a deterministic demo,
and fail-closed cgroup v2 isolation on Linux.

Not in scope: a required real LLM, web UI, Landlock, namespaces, distributed
execution, and production message brokers.

## 2. AgentState

Stable values:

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

## 3. Task

`Task` is a JSON-serializable dataclass.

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

`from_dict` rejects unknown fields, invalid payloads, and invalid states.

## 4. Payload step schema

A task may carry `payload.steps`, a non-empty list. If absent, the Worker runs
one deterministic MockLLM step using `payload.prompt`.

LLM step:

```json
{"kind": "llm", "prompt": "review auth", "delay_seconds": 0}
```

Tool step:

```json
{"kind": "tool", "tool": "append", "args": {"text": "x", "suffix": "y"}}
```

Aggregate step (uses results of direct dependencies injected by Runtime):

```json
{"kind": "aggregate"}
```

Fault-injection fields at the payload top level:

| Field | Meaning |
|---|---|
| `kill_at_step` | kill the Worker before this 1-based step |
| `crash_after_effect_step` | commit the tool effect, then crash before checkpoint |
| `fail_at_step` | raise a deterministic failure at this 1-based step |

Built-in tools: `upper`, `append`, `sum`, `allocate`.

Fault injection is one-shot: Runtime strips it when scheduling a retry, so a
recovered task can finish.

## 5. AgentControlBlock

The ACB mirrors task identity and runtime metadata: `task_id`, `app_id`, `role`,
`state`, `pid`, `cgroup_path`, `context_refs`, `mailbox_id`, `priority`,
`resource_request`, `retry_count`, `checkpoint_id`.

`AgentControlBlock.from_task(task)` creates the block. `attach_worker(pid,
cgroup_path=None)` records process metadata. It uses the same transition rules.

## 6. TaskResult

Workers emit exactly one JSON object on stdout:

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

A successful result must have a result object and no error. A failed result
must have an error string.

In checkpoint mode, the success `result` contains:

```json
{
  "text": "final text",
  "steps_executed": 2,
  "resumed_from": 2,
  "replayed_effects": 1,
  "checkpoint_step": 4
}
```

## 7. Worker protocol

One-shot mode:

```text
python -m agentrt.worker
```

Input: one Task JSON object on stdin. Output: one `TASK_RESULT` on stdout. The
default MockLLM payload returns `result.text == "hello"` and exit code 0.

Checkpoint mode is selected by `AGENTRT_DB`:

```text
AGENTRT_DB=/path/runtime.db AGENTRT_TRACE=/path/trace.jsonl python -m agentrt.worker
```

The Worker reads the latest checkpoint for the task, executes only the remaining
steps, writes a checkpoint after every committed step, and returns the same
`TASK_RESULT` envelope. Diagnostics go to stderr; stdout is reserved for the
envelope.

## 8. DAG and Runtime

`Dag` validates:

- duplicate task IDs,
- missing dependencies,
- self-dependencies,
- cycles.

`Dag.ready_tasks()` returns PENDING/BLOCKED tasks whose direct dependencies are
all `SUCCEEDED`. `Dag.blocked_tasks()` returns tasks whose direct dependency is
`FAILED`, `CANCELLED`, or `BLOCKED`.

Runtime behavior:

1. Validate the DAG before starting any Worker.
2. Refresh READY/BLOCKED states.
3. Dispatch READY tasks up to `max_running`.
4. Start one independent Worker per task.
5. Collect results, enforce timeout, and record trace events.
6. On a crash/timeout, mark `FAILED`, then `RETRY_WAIT`, then `READY` if retries
   remain. `checkpoint_step` is reloaded from the database before the retry.
7. Propagate failure to transitive descendants as `BLOCKED`.
8. Stop when no task is running, ready, pending, or blocked.

`run-all` summary:

```json
{
  "succeeded": 4,
  "failed": 0,
  "blocked": 0,
  "cancelled": 0,
  "total": 4,
  "max_observed_running": 2,
  "scheduler_mode": "critical"
}
```

## 9. Scheduler order

READY tasks are ordered by:

1. critical-path rank, higher first (longest downstream chain),
2. `prefix_key` equal to the current execution prefix,
3. explicit priority, higher first,
4. arrival order, then task ID as a stable tie-break.

`agentctl run-all --scheduler fifo` switches to submission order for controlled
comparison experiments.

## 10. Mailbox IPC

SQLite table `mailbox`:

- `message_id` is a monotonic autoincrement ID.
- `task_id` is the receiving task.
- `acked=0` means pending.
- `dedupe_key` is optional and unique; sending the same key returns the
  existing message ID.
- `receive_messages(task_id)` returns unacked messages in ID order.
- `ack_message(message_id)` marks one message consumed.
- Unacked messages survive a process restart.

A Worker drains its mailbox at the start of a checkpointed run and acks after
all steps succeed. A crash before ack leaves the messages available for the
retry.

## 11. Context store

`ContextStore` uses content-addressed blocks:

```text
block_id = SHA-256(content)
```

- identical content is stored once;
- blocks at or above 256 bytes are zlib-compressed when smaller;
- `context_id` references an ordered list of block IDs;
- `fork(parent, extra)` copies the reference list and appends new blocks;
- child changes never mutate the parent;
- statistics report logical bytes, physical bytes, block count, ref count,
  dedup ratio, and compression ratio.

## 12. Checkpoints and effect journal

Tables:

```text
checkpoints(task_id, step, output_json, created_at)
effects(effect_key, task_id, step, tool, args_hash, result_json, committed_at)
```

Rules:

- A checkpoint is written only after a step completes.
- `checkpoint_step` is the number of the last committed step.
- A retry starts at `latest_checkpoint_step(task_id)`.
- A tool step computes
  `effect_key = SHA-256(task_id:step:tool:SHA-256(sorted args))`.
- Before calling a tool, the Worker checks the journal. If the key exists, the
  committed result is reused and `replayed_effects` increments.
- After a successful tool call, the effect is committed before the checkpoint.
  A crash between effect commit and checkpoint therefore cannot duplicate the
  side effect.

## 13. `agentctl`

Global option:

```text
--db PATH    SQLite database, default: agentrt.db
```

Submit:

```text
agentctl [--db PATH] submit --app-id APP --role ROLE
  [--payload JSON] [--task-id ID] [--dep ID]... [--priority N]
  [--prefix-key KEY] [--context-id ID]
```

Run one task:

```text
agentctl [--db PATH] run TASK_ID [--timeout SECONDS]
```

Run a DAG:

```text
agentctl [--db PATH] run-all [--max-running N] [--timeout SECONDS]
  [--retries N] [--trace PATH] [--scheduler critical|fifo] [--isolation]
```

Status:

```text
agentctl [--db PATH] status
```

Demo:

```text
agentctl [--db PATH] demo [--max-running N] [--trace PATH]
  [--prefix PREFIX] [--crash-reviewer auth|api|storage|tests]
```

The demo creates a temporary repository with three known defects and an
initially failing test suite. Planner, four Reviewers, Fixer, Tester, and
Reporter form one DAG. Fixer returns a constrained unified diff, and Tester
executes the patched repository tests. `--crash-reviewer` injects one one-shot
Reviewer process crash and relies on Runtime retry.

Cancel:

```text
agentctl [--db PATH] cancel TASK_ID
```

Only `PENDING` and `READY` tasks can be cancelled. `run` and `run-all` return 0
only when all executed tasks are `SUCCEEDED`.

## 14. Persistence boundary

SQLite tables:

```text
tasks, mailbox, checkpoints, effects, context_blocks, context_refs
```

Only the task snapshot, final result object, failure reason, update time,
mailbox messages, checkpoints, effects, and context blocks are stored.

## 15. Invariants

- Only the Runtime control plane writes task state.
- A Worker writes checkpoints and effects, never task state.
- A checkpoint is committed at a step boundary, never inside an LLM call.
- A DAG is validated before any Worker starts.
- A Worker result is accepted only when its `task_id` matches and its envelope
  is valid.
- A failed task blocks its descendants; unrelated branches continue.
- All experiment numbers must come from real JSONL, CSV, or terminal output.
