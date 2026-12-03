# Development Log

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

OpenEuler and cgroup validation are not part of this slice and remain pending for
their scheduled stage. There is no blocker to accepting the Windows single-task
closure.

### Next gate

Do not start DAG work automatically. First review this slice and confirm that the
v0.1 command and result envelopes are acceptable to both team members.
