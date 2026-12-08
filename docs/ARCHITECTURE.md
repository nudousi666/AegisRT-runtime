# AegisRT Architecture

## 1. Position

AegisRT is a local, single-host Agent Runtime. It treats an Agent invocation as
an execution object managed by an operating-system-style control plane:

```text
control plane                    execution plane
-------------                    ---------------
Task / ACB / state machine       independent Worker process
DAG / scheduler / main loop      MockLLM / tools / step loop
SQLite task state                SQLite checkpoints + effect journal
mailbox + ack                    context references
JSONL trace                      Worker PID / exit code
```

The project deliberately avoids a real LLM, a web UI, Kubernetes, and
distributed coordination in this stage. The point is to make lifecycle,
scheduling, isolation, and recovery visible and testable.

## 2. Components

```text
agentctl
  |
  v
Runtime (runtime.py)
  |-- Dag (dag.py) ------------ validate, critical rank, readiness
  |-- Scheduler (scheduler.py) - four-level READY order
  |-- TaskStore (database.py) -- tasks, mailbox, checkpoints, effects, context
  |-- TraceWriter (monitor.py) - JSONL events
  |-- CgroupIsolation --------- optional Linux cgroup v2
  |
  +--> Worker process (worker.py)
         |-- MockLLM (llm.py)
         |-- TOOLS registry
         |-- checkpoint + effect journal writes
         +-- TASK_RESULT on stdout
```

## 3. Task lifecycle

```text
PENDING
  |  dependencies satisfied
  v
READY
  |  dispatched
  v
RUNNING
  |  Worker success          | Worker crash / timeout
  v                          v
SUCCEEDED                    FAILED
                              |  retry budget remains
                              v
                           RETRY_WAIT
                              |
                              v
                            READY  ---> RUNNING (resume at checkpoint)
```

A dependency failure produces:

```text
FAILED upstream
  -> direct child BLOCKED
  -> transitive descendants BLOCKED
```

Unrelated branches continue.

## 4. Main loop

```text
validate DAG
recover stale RUNNING tasks (if any)
loop:
  refresh READY / BLOCKED from the persisted DAG
  while running < max_running and READY:
      choose task by critical rank, prefix affinity, priority, arrival
      transition READY -> RUNNING
      spawn Worker
  collect finished Workers
      success -> SUCCEEDED + persisted result
      crash / timeout -> FAILED; retry if budget remains
  stop when no task is RUNNING, READY, PENDING, or BLOCKED
write runtime_finished trace event
```

The Runtime is the only writer of task state. A Worker never changes a Task row.

## 5. Step checkpoint protocol

```text
Worker starts
  read latest checkpoint step from SQLite
  start at step N+1
  for each remaining step:
      check effect journal for tool steps
      execute step
      commit tool effect (if any)
      commit checkpoint(step, output)
  return TASK_RESULT
```

A crash before step 3 leaves checkpoints 1 and 2. The retry starts at step 3.
The already completed steps are not executed again.

If the crash happens after a tool effect is committed but before its checkpoint,
the retry re-enters the step, finds the effect key, reuses the result, and does
not call the tool a second time.

## 6. Data model

```text
tasks(task_id PK, task_json, result_json, error, updated_at)

mailbox(message_id PK, task_id, sender, kind, payload_json,
        dedupe_key UNIQUE, acked, created_at)

checkpoints(task_id, step, output_json, created_at,
            PRIMARY KEY(task_id, step))

effects(effect_key PK, task_id, step, tool, args_hash,
        result_json, committed_at)

context_blocks(block_id PK, codec, raw_size, stored_size,
               content BLOB, created_at)

context_refs(context_id, position, block_id,
             PRIMARY KEY(context_id, position))
```

## 7. Why these invariants matter

- **No task-state writes from Workers** prevents a crashed Worker from
  overwriting a recovered state.
- **Checkpoint at step boundaries** keeps recovery coarse enough to be
  understandable and cheap enough to implement without token-level snapshots.
- **Effect journal before checkpoint** closes the crash window between a side
  effect and the checkpoint that records it.
- **DAG validation before dispatch** prevents half the graph from running before
  a cycle is discovered.
- **Deterministic MockLLM and tools** make the demo reproducible and make test
  failures meaningful.

## 8. Current boundary

Validated on Windows 11, Kali Linux, and openEuler 24.03 LTS. The Linux
validation recorded:

- cgroup v2 mount and controllers,
- per-Agent `memory.max`, `pids.max`, `cpu.weight`,
- OOM exit code and trace event,
- proof that other Agents continue,
- cgroup cleanup after Runtime exit.

The cgroup failure path is fail-closed: if a requested cgroup cannot be created
or the Worker cannot be attached, that task fails and never runs unisolated.
