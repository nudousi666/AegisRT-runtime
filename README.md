AegisRT

AegisRT is an operating-system-style runtime for multi-agent execution. It
treats an Agent as a managed execution object: a task enters the system, gets a
lifecycle state, runs in an independent Worker process, and is isolated,
observed, and recovered at step boundaries.

The repository currently implements the core closed loop through checkpoint
recovery, plus a deterministic code-review demo and reproducible experiments.

## Implemented capabilities

- Task, AgentState, AgentControlBlock, and TaskResult models with a strict
  lifecycle whitelist.
- SQLite persistence for tasks, results, mailbox messages, checkpoints,
  effect journal entries, and content-addressed context blocks.
- DAG submission with dependency validation, cycle detection, READY refresh,
  and transitive BLOCKED propagation.
- Concurrent Runtime with `max_running`, per-task timeout, retry, and a JSONL
  trace.
- Four-level READY ordering: critical-path rank, `prefix_key` affinity,
  explicit priority, arrival order.
- Mailbox IPC with monotonic message IDs, ack, unacked replay after restart, and
  optional dedupe keys.
- Content-addressed context blocks with SHA-256 IDs, zlib compression, cheap
  forks, and logical/physical byte statistics.
- Step-level checkpoints: each completed step writes its output before the next
  step starts; a crash resumes after the last committed step.
- Effect journal: tool side effects use a deterministic `effect_key`; a replay
  after a crash reuses the committed result instead of executing the tool
  again.
- cgroup v2 isolation validated on Kali Linux and openEuler 24.03 LTS. On
  Windows the cgroup hook is a safe no-op.
- `agentctl` commands for single-task runs, DAG runs, status, cancellation, and
  the demo.
- 68 automated tests covering DAG, scheduler, IPC, context, checkpoint, effect,
  replay, failure propagation, timeout, CLI, and demo.

Not implemented in this stage: a real LLM as a required dependency, a web UI,
Landlock, namespaces, multi-machine distribution, Kubernetes, or a full
MCP/A2A stack.

## Repository layout

```text
src/agentrt/
  models.py        lifecycle, Task, ACB, TaskResult
  database.py      SQLite tasks, mailbox, checkpoints, effects, context
  dag.py           cycle detection, critical rank, readiness
  scheduler.py     four-level READY ordering
  runtime.py       concurrent main loop, retry, trace, cgroup hook
  worker.py        independent Worker, steps, effect journal
  llm.py           deterministic MockLLM
  context.py       content-addressed context and forks
  ipc.py           mailbox wrapper
  monitor.py       JSONL trace
  isolation.py     optional cgroup v2
  cli.py           agentctl
  demo.py          deterministic code-review application
tests/             68 unit/integration tests
docs/              interfaces, architecture, environment, dev log
experiments/       reproducible experiments and raw JSONL/CSV
scripts/           demo, experiments, environment helpers
```

## Quick start

Windows PowerShell:

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m unittest discover -s tests -v
python -m agentrt.cli --db runtime.db submit --task-id A --app-id demo --role MockAgent --payload '{"prompt":"hello"}'
python -m agentrt.cli --db runtime.db run A
```

Install the console script if desired:

```powershell
python -m pip install -e .
agentctl --db runtime.db run A
```

## DAG run

```powershell
python -m agentrt.cli --db dag.db submit --task-id A --app-id demo --role MockAgent --payload '{"prompt":"A","delay_seconds":0.1}'
python -m agentrt.cli --db dag.db submit --task-id B --app-id demo --role MockAgent --payload '{"prompt":"B","delay_seconds":0.1}' --dep A
python -m agentrt.cli --db dag.db submit --task-id C --app-id demo --role MockAgent --payload '{"prompt":"C","delay_seconds":0.1}' --dep A
python -m agentrt.cli --db dag.db run-all --max-running 2 --timeout 30 --retries 1 --trace dag-trace.jsonl
python -m agentrt.cli --db dag.db status
```

`run-all` stops at a DAG error before spawning a Worker. A failed upstream task
turns every transitive descendant into `BLOCKED`.

## Checkpoint recovery

Submit a task with at least four steps and inject a kill before step 3:

```powershell
$payload = '{"steps":[{"kind":"llm","prompt":"one","delay_seconds":0},{"kind":"tool","tool":"append","args":{"text":"x","suffix":"y"}},{"kind":"llm","prompt":"three","delay_seconds":0},{"kind":"tool","tool":"upper","args":{"text":"done"}}],"kill_at_step":3}'
python -m agentrt.cli --db checkpoint.db submit --task-id C --app-id demo --role MockAgent --payload $payload
python -m agentrt.cli --db checkpoint.db run-all --max-running 1 --timeout 30 --retries 1 --trace checkpoint-trace.jsonl
```

The retry starts at the last committed step (2), so steps 1 and 2 are not
re-executed. If a tool side effect was committed but its checkpoint was not, the
effect journal returns the committed result instead of calling the tool again.

## Code-review demo

```powershell
python -m agentrt.cli --db demo.db demo --max-running 4 `
  --trace demo-trace.jsonl --prefix demo

python -m agentrt.cli --db demo-crash.db demo --max-running 4 `
  --trace demo-crash-trace.jsonl --prefix demo `
  --crash-reviewer storage
```

The demo creates a Planner, four parallel Reviewers sharing a forked context,
a Fixer that writes a controlled patch, a Tester that executes the generated
repository's tests, and a Reporter. It starts with failing repository tests,
finishes with 8/8 tasks `SUCCEEDED`, and records context dedup statistics.

The optional `--crash-reviewer` value kills one Reviewer on its first attempt.
Runtime retry resumes automatically and produces the same deterministic summary
digest as the baseline run.

## Experiments

```powershell
python scripts/run_experiments.py
```

Results are written to
`experiments/evidence/2026-12-03/continued/experiments.jsonl` and `summary.csv`.
The five experiments are serial/concurrent makespan, FIFO/critical-path
scheduling, context dedup, checkpoint recovery, and cgroup OOM isolation. The
cgroup experiment has real Kali and openEuler runs under
`experiments/evidence/2026-12-08/`.

Complete stage-8 demo evidence:

```powershell
python scripts/run_stage8_demo.py
```

Repeated experiment suite:

```powershell
python scripts/run_experiment_suite.py --runs 5
python scripts/verify_experiment_evidence.py
```

One-command clean-check:

```powershell
python scripts/run_all_checks.py
```

Final project documents are under `docs/`, including the project overview,
process log, experiment report, defense outline, video script, and AI-use notes.

- `docs/项目文档.md`
- `docs/过程文档.md`
- `docs/实验报告.md`
- `docs/答辩提纲.md`
- `docs/DEMO_SCRIPT.md`
- `docs/AI_USAGE.md`

## Design rules

- Only the Runtime control plane writes task state.
- A Worker writes checkpoints and effects, never task state.
- A checkpoint is written only at a step commit boundary, never inside an LLM
  call.
- A step is not considered complete until its checkpoint is committed.
- Tool effects are idempotent through `effect_key = hash(task_id, step, tool,
  args_hash)`.
- A DAG is validated before the first Worker starts.
- A Worker never shares stdout with Runtime diagnostics.

See `docs/INTERFACES.md` and `docs/ARCHITECTURE.md` for the full contract.

## Current limitations

- Windows has no cgroup v2, so it uses the safe no-op path. OOM isolation and
  the openEuler run are validated separately in the Linux evidence directories.
- The demo uses MockLLM and deterministic tools; it is not a real code-review
  model.
- The runtime is a local single-host prototype. It does not implement
  distributed consensus, container isolation, or a production message broker.
