# Competition Evidence Matrix

Status: v0.7 repeated experiments, 2026-12-12.

| Requirement | Code | Test / experiment | Demo evidence | Status |
|---|---|---|---|---|
| Unified execution abstraction and lifecycle | `models.py`, `database.py`, `cli.py` | `tests/test_models.py`, `tests/test_database.py`, `tests/test_cli.py` | `agentctl submit/run` | Implemented |
| DAG, dynamic readiness, and scheduling | `dag.py`, `scheduler.py`, `runtime.py` | `tests/test_dag.py`, `tests/test_scheduler.py`, `tests/test_runtime.py` | `agentctl run-all`, `demo` | Implemented |
| Context reuse, compression, isolation | `context.py`, `database.py` | `tests/test_context.py`, experiment 3 | `demo` context stats | Implemented |
| Single-Agent failure isolation and recovery | `runtime.py`, `worker.py`, `isolation.py` | `tests/test_runtime.py`, experiment 4 | `kill_at_step=3` recovery | Implemented |
| Agent-to-Agent communication | `ipc.py`, `database.py` | `tests/test_ipc.py` | mailbox trace events | Implemented |
| Domestic OS and cgroup validation | `isolation.py`, `docs/ENV.md` | experiment 5 | Kali and openEuler OOM isolation | Implemented |
| Complex multi-Agent application | `demo.py`, `demo_tools.py` | `tests/test_demo.py` | patched 8-task code-review demo | Implemented |
| Main innovation: checkpoint recovery | `worker.py`, `runtime.py`, `database.py` | `tests/test_runtime.py`, experiment 4 | resume at step 2, checkpoint 4 | Implemented |
| Auxiliary innovation: prefix affinity | `scheduler.py` | `tests/test_scheduler.py`, experiment 2 | `prefix_key="review"` in demo | Implemented |

## Evidence paths

- Tests: `tests/` (68 tests).
- Trace: `runtime-trace.jsonl`, `demo-trace.jsonl`, or `--trace` output.
- Experiments: `experiments/evidence/2026-12-03/continued/summary.csv` and
  `experiments.jsonl`.
- Linux cgroup evidence: `experiments/evidence/2026-12-08/kali-linux/` and
  `experiments/evidence/2026-12-08/openeuler-24.03/`.
- Complete demo: `experiments/evidence/2026-12-09/demo/` and
  `experiments/evidence/2026-12-09/openeuler-demo/`.
- Repeated experiments: `experiments/evidence/2026-12-12/stage9/`.
- Clean-check evidence: `experiments/evidence/2026-12-12/clean-check/`.
- Clean-clone evidence: `experiments/evidence/2026-12-12/clean-clone-check/`.
- Submission scan: `experiments/evidence/2026-12-12/submission-check/`.
- Interfaces: `docs/INTERFACES.md`.
- Architecture: `docs/ARCHITECTURE.md`.

## Honest gaps

- Windows cgroup is intentionally a safe no-op; cgroup pass evidence comes from
  Kali and openEuler.
- The 10-12 minute demo video, final project report, and答辩 rehearsal are not
  part of this code increment.
- Scheduling numbers are single microbenchmark runs; repeat with seeds before
  claiming a general performance improvement.
