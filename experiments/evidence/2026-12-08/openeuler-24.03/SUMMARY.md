# openEuler 24.03 LTS validation

Date: 2026-12-08

Environment:

```text
openEuler 24.03 (LTS)
Kernel 6.6.0-28.0.0.34.oe2403.x86_64
Python 3.11.6
SQLite 3.42.0
cgroup2fs
controllers: cpuset cpu io memory hugetlb pids rdma misc
```

Results:

```text
Tests: 60 passed
memory.max: 64M
pids.max: 16
cpu.weight: 100
OOM task: FAILED
OOM exit code: -9
oom_kill: 1
unrelated task: SUCCEEDED
residual task cgroups: 0
base cgroup removed: true
```

Raw SQLite databases, JSONL experiment rows, and cgroup traces are in `raw/`.
