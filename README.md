# AegisRT

AegisRT is an operating-system-style runtime for multi-agent execution. This
repository currently implements only the first vertical slice:

```text
submit
  -> PENDING
  -> READY
  -> RUNNING
  -> independent Worker process
  -> MockLLM
  -> TASK_RESULT
  -> SUCCEEDED
```

This slice intentionally does not implement a DAG, scheduler, context store,
checkpoint recovery, IPC, cgroup isolation, or a real LLM.

## Repository layout

```text
src/agentrt/   Runtime package
tests/         Automated tests
docs/          Interfaces, architecture, and development evidence
experiments/   Reproducible experiments and raw evidence
scripts/       Setup, demo, and experiment entry points
```

## Development

```powershell
uv venv --python 3.11 .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Single-task demo

```powershell
.\.venv\Scripts\agentctl.exe --db runtime.db submit `
  --app-id demo --role MockAgent --payload '{"prompt":"hello"}'

.\.venv\Scripts\agentctl.exe --db runtime.db run <TASK_ID>

.\.venv\Scripts\agentctl.exe --db runtime.db cancel <TASK_ID>
```

The interfaces are specified in `docs/INTERFACES.md`.
