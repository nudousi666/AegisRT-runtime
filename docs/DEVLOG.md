# Development Log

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
```

Outstanding:

- Windows requires a restart before Ubuntu can be installed
- cgroup v2 and Linux versions must be checked after Ubuntu is available
- openEuler 24.03 LTS VM/cloud validation is not yet available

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

### Blocker

OpenEuler and cgroup validation remain pending for their scheduled stage. They
are not part of the Windows single-task behavior, but they are required before
the full first-stage Linux environment precheck can be marked complete.

### Next gate

Do not start DAG work automatically. First review this slice and confirm that the
v0.1 command and result envelopes are acceptable to both team members.
