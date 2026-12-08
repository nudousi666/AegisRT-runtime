# Kali Linux validation

Date: 2026-12-08

Environment:

```text
Kali GNU/Linux Rolling 2026.2
Kernel 6.19.14+kali-amd64
Python 3.11.18
SQLite 3.54.1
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
