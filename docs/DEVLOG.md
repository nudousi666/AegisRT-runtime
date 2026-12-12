# Development Log

## 2026-12-12 - Repeated experiments and final documentation

Completed:

- added a five-run experiment supervisor with fixed `PYTHONHASHSEED`;
- added nearest-rank P95 and median aggregation;
- added FIFO/critical-path queue waiting-time metrics;
- added data-backed SVG charts;
- added an independent verifier linking every aggregate to per-run JSONL;
- added one-command test-and-demo verification;
- added project, process, experiment, defense, video, AI-use, and submission
  documents;
- sanitized historical local absolute paths in saved evidence.

Stage-9 result:

```text
5 complete runs
175 source observations
35 aggregate metrics
verification all_passed=true
```

Current remaining delivery item is the human-recorded 10-12 minute video.

## 2026-12-09 - Complete code-review demo

Implemented:

- Planner emits four review areas and records the initially failing repository
  tests.
- Auth, API, storage, and tests Reviewers return structured findings in parallel.
- Fixer writes a constrained patch to `auth.py`, `api.py`, and `storage.py` and
  records a unified diff.
- Tester executes the generated repository's `unittest` suite instead of
  returning a MockLLM response as a test result.
- Reporter combines planner, reviewer, patch, and tester outputs.
- `--crash-reviewer` kills one Reviewer on its first attempt; Runtime retry
  completes the demo.
- `--prefix` and a stable summary digest make independent runs comparable.
- Worker stdout/stderr use temporary files, removing a large-result pipe
  deadlock while preserving concurrent execution.

Verification:

```text
python -m unittest tests.test_demo -v
Ran 3 tests
OK

python scripts/run_stage8_demo.py
all_passed=true
```

Stage-8 checks:

```text
initial repository tests failed before patch
repository tests passed after patch
four reviewer results returned
four reviewers observed concurrently
Reviewer storage crash injected and retried
baseline and crash-run summary digests match
```

Evidence:

- `experiments/evidence/2026-12-09/demo/SUMMARY.md`
- `experiments/evidence/2026-12-09/demo/diff.patch`
- `experiments/evidence/2026-12-09/demo/baseline-trace.jsonl`
- `experiments/evidence/2026-12-09/demo/crash-storage-trace.jsonl`
- `experiments/evidence/2026-12-09/openeuler-demo/SUMMARY.md`

## 2026-12-08 - cgroup v2 OOM and openEuler validation

Implemented and verified:

- cgroup isolation now explicitly enables `cpu`, `memory`, and `pids`
  controllers before creating per-task cgroups.
- Worker stdin is sent only after the process is attached to its cgroup, removing
  the race where an unisolated Worker could start allocating memory.
- cgroup setup or attach failure now fails that task instead of silently running
  it without isolation.
- OOM exits are identified from `memory.events` and the negative Worker return
  code.
- Worker pipes are closed after collection.
- resource probes verify that an unrelated Agent completes while the OOM Agent
  fails, and that task cgroups are removed afterwards.
- official openEuler 24.03 LTS x86_64 VM image was validated with cgroup v2.

Verification:

```text
Kali Linux, Python 3.11.18:
Ran 60 tests
OK

openEuler 24.03 LTS, Python 3.11.6:
Ran 60 tests
OK
```

Real cgroup result on both Linux systems:

```text
memory.max = 64M
pids.max = 16
cpu.weight = 100
OOM task = FAILED
OOM exit code = -9
oom_kill = 1
unrelated task = SUCCEEDED
residual task cgroups = 0
base cgroup removed = true
```

Raw evidence:

- `experiments/evidence/2026-12-08/kali-linux/`
- `experiments/evidence/2026-12-08/openeuler-24.03/`

## 2026-12-03 - First-stage hardening and evidence

Completed:

- duplicate task IDs now fail without overwriting the first task
- `agentctl cancel` cancels pending or ready tasks
- user interruption during `run` records `CANCELLED`
- added reproducible evidence capture under `experiments/evidence/2026-12-03/`
- captured real test stdout/stderr, CLI output, command exit codes, Worker PID,
  environment values, and JSONL command events
- captured a GUI screenshot of the generated first-stage evidence summary
- enabled WSL and VirtualMachinePlatform Windows features without automatic
  restart

Verification:

```text
python -m unittest tests.test_database tests.test_cli -v
Ran 13 tests
OK

python scripts/capture_first_stage_evidence.py
Ran 31 tests
evidence_exit=0

Linux/Kali VM, Python 3.11.18:
python -m unittest discover -s tests -v
Ran 31 tests
OK
```

Environment result:

- Kali GNU/Linux Rolling 2026.2, kernel 6.19.14
- Python 3.11.18 and SQLite 3.54.1
- cgroup v2 (`cgroup2fs`) with cpuset, cpu, io, memory, pids, and other controllers
- single task reached `SUCCEEDED` with `text=hello`

The existing VMware VM replaced the planned new WSL Ubuntu installation for the
first-stage Linux check. A separate openEuler 24.03 LTS VM remains required for
the later national-OS validation stage; VMware is the confirmed host route.

## 2026-12-03 - A1-1 repository skeleton

The first A planning-table task requires a public repository, the agreed
directory skeleton, a README, and `main`/`dev`/`feat` branches.

Completed locally:

- confirmed `src/agentrt/`, `tests/`, and `docs/`
- added `experiments/` and `scripts/` with scope descriptions
- documented the repository layout in `README.md`
- retained the existing first commit instead of rewriting local history
- created the local `main`, `dev`, `feat/a`, and `feat/b` branch structure

Public repository:

- `https://github.com/nudousi666/AegisRT-runtime`
- pushed `main`, `dev`, `feat/a`, and `feat/b` at commit `07d2f79`
- verified all four remote branch refs against the local commit

## 2026-12-02 - First single-task slice

### Scope

Implemented only:

- `AgentState`, `Task`, `AgentControlBlock`, and `TaskResult`
- state transition validation
- deterministic `MockLLM`
- independent Worker process and stdin/stdout `TASK_RESULT` protocol
- minimal SQLite task persistence
- `agentctl submit` and `agentctl run`

Not implemented: DAG scheduling, context storage, checkpoints, retry loop, IPC,
cgroup isolation, real LLM access, or a multi-agent demo.

### Interface

`docs/INTERFACES.md` v0.1 was written before implementation.

### Environment

```text
CPython 3.11.18
SQLite 3.53.1
Windows
Project-local virtual environment: .venv/
```

No third-party runtime dependency was added.

### Tests

Initial test-first run produced 5 import errors because implementation modules
did not exist yet.

Per-module real results:

```text
python -m unittest tests.test_models -v
Ran 12 tests
OK

python -m unittest tests.test_llm -v
Ran 3 tests
OK

python -m unittest tests.test_worker -v
Ran 3 tests
OK

python -m unittest tests.test_database -v
Ran 3 tests
OK

python -m unittest tests.test_cli -v
Ran 5 tests
OK
```

The database module's first run failed during temporary-directory cleanup because
open SQLite connections kept the Windows database file locked. The tests and
store usage were corrected to close connections with a context manager, then the
module was rerun successfully.

Full regression:

```text
python -m unittest discover -s tests -v
Ran 26 tests in 3.148s
OK
```

Syntax check:

```text
python -m compileall -q src tests
compileall: OK
```

### Real CLI smoke result

Submit returned:

```json
{"task":{"task_id":"2365e24013b64ad38839b7ed6fe7196c","app_id":"demo","role":"MockAgent","payload":{"prompt":"hello"},"state":"PENDING"}}
```

Run returned a `SUCCEEDED` task with:

```json
{"result":{"text":"hello","worker_pid":40464},"error":null}
```

The Worker PID was recorded from the independent Worker process. The test suite
also asserts that this PID differs from the Runtime test process PID.

### Later environment resolution

This entry records the status at the end of 2026-12-02. On 2026-12-03, the
existing Kali VM was used for the Linux environment check under Python 3.11.
Python, SQLite, subprocess, and cgroup v2 all passed, closing the first-stage
environment gate. Actual openEuler 24.03 validation remains scheduled for the
later national-OS stage; VMware is the confirmed VM route.

### Next gate

Do not start DAG work automatically. First review this slice and confirm that the
v0.1 command and result envelopes are acceptable to both team members.

## 2026-12-03 - Core closed loop: DAG, IPC, context, checkpoint

Implemented beyond the v0.1 single-task slice:

- DAG validation with duplicate, missing, self, and cycle checks
- critical-path ranks plus prefix affinity, priority, and arrival ordering
- concurrent Runtime with `max_running`, per-task timeout, and retry
- transitive BLOCKED propagation for failed dependencies
- SQLite mailbox with monotonic IDs, ack, unacked replay, and dedupe keys
- content-addressed context blocks with zlib and cheap forks
- step-level checkpoints and an effect journal with one-shot crash injection
- JSONL trace for runtime, Worker, recovery, and success/failure events
- `agentctl run-all`, `status`, `--dep`, `--priority`, `--prefix-key`,
  `--context-id`, and `--scheduler`
- deterministic code-review demo with 8 tasks and shared forked context
- optional cgroup v2 hook for Linux
- 58 tests covering models, DAG, scheduler, IPC, context, checkpoint, effect
  replay, timeout, failure propagation, CLI, and demo

Verification:

```text
python -m unittest discover -s tests -v
Ran 58 tests in 9.579s
OK
```

The run used a workspace-local temporary-directory wrapper because the Windows
sandbox denies `TemporaryDirectory` cleanup and 0700 directory access; the
wrapper is only a local test harness, not part of the package.

Experiment results (real output, `experiments/evidence/2026-12-03/continued/`):

```text
serial 6 tasks:      1.1510 s (max_running=1)
concurrent 6 tasks:  0.3409 s (max_running=4)
FIFO first started:  short-1
critical first:      chain-a
FIFO makespan:       1.1126 s
critical makespan:   0.9589 s
context logical:     71046 bytes
context physical:    385 bytes
context dedup:       184.5351x
checkpoint retry:    1
resumed_from:        2
steps_executed:      2
checkpoint_step:     4
cgroup OOM:          skipped (cgroup v2 unavailable on Windows)
```

The critical-path microbenchmark changed the start order as designed and was
faster in this single run. These are single microbenchmark runs, not a
statistical claim; the raw JSONL and CSV are kept so the numbers can be rerun
and checked.

The cgroup/OOM and openEuler validation formerly listed here was completed on
2026-12-08. The complete Demo was implemented on 2026-12-09. Remaining
final-delivery work is the recorded demo video, final report, and答辩 rehearsal.
