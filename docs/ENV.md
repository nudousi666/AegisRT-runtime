# Runtime Environment

Captured: 2026-12-03

## Windows host

```text
OS: Windows 11 Home, build 26200
Current user: non-administrator
CPU: 13th Gen Intel Core i7-1360P
C: free space at capture time: approximately 14.9 GB
```

## Host Python environment

```text
Python: 3.11.18
sqlite3: 3.53.1
subprocess: available
virtual environment: .venv/
```

These values come from the project-local Python environment, not from Ubuntu or
openEuler.

## Linux development VM

Validation route was changed from a new WSL Ubuntu installation to the existing
VMware Kali VM because the VM was already available.

```text
Hypervisor: VMware Workstation 26.0
Guest: Kali GNU/Linux Rolling 2026.2
Kernel: 6.19.14+kali-amd64
Architecture: x86_64
Python: 3.11.18 (uv-managed inside the VM)
SQLite: 3.54.1
subprocess: available
cgroup: cgroup2fs
controllers: cpuset cpu io memory hugetlb pids rdma misc
```

The full 31-test suite, duplicate submission, cancellation, and the single-task
CLI closure all passed in this VM under Python 3.11.

## WSL state

The Windows features `Microsoft-Windows-Subsystem-Linux` and
`VirtualMachinePlatform` were enabled through the reviewed script
`scripts/enable_wsl_features.ps1`.

Windows reports `RestartNeeded=True`. WSL Ubuntu is not used by this first-stage
validation because the Kali VM already satisfies the Linux environment check.

## openEuler route

Route confirmed: create a separate openEuler 24.03 LTS VM with the installed
VMware Workstation. Kali validates the current Runtime and cgroup v2 mechanics,
but it does not substitute for the later openEuler evidence.

## Evidence

Raw first-stage evidence is stored in:

```text
experiments/evidence/2026-12-03/first-stage/
experiments/evidence/2026-12-03/kali-linux/
```

## Continued implementation run (2026-12-03, Windows)

```text
Python: 3.11.18
SQLite: 3.53.1
OS: Windows 11 Home, build 26200
Runtime: AegisRT v0.6.0
Tests: 63 passed
DAG concurrency: max_running=4 observed
Checkpoint: kill at step 3, resume at step 2, checkpoint 4
Effect journal: duplicate tool execution avoided on replay
Context: 71046 logical bytes / 385 physical bytes / 184.5x dedup
cgroup v2: unavailable on this Windows host; validated in Linux VMs
openEuler: validated on 24.03 LTS
```

The local test runner uses ordinary workspace directories because the Windows
sandbox denies access to Python's 0700 `TemporaryDirectory` directories. This is
a host-environment workaround, not a package requirement.

Continued evidence:

```text
experiments/evidence/2026-12-03/continued/summary.csv
experiments/evidence/2026-12-03/continued/experiments.jsonl
experiments/evidence/2026-12-03/continued/SUMMARY.md
```

## Linux cgroup and openEuler validation (2026-12-08)

Kali Linux:

```text
Kernel: 6.19.14+kali-amd64
Python: 3.11.18
SQLite: 3.54.1
Tests: 60 passed
cgroup: cgroup2fs
```

openEuler 24.03 LTS:

```text
Kernel: 6.6.0-28.0.0.34.oe2403.x86_64
Python: 3.11.6
SQLite: 3.42.0
Tests: 60 passed
cgroup: cgroup2fs
controllers: cpuset cpu io memory hugetlb pids rdma misc
kernel arguments: systemd.unified_cgroup_hierarchy=1 cgroup_no_v1=all
```

Both systems passed the real OOM isolation experiment:

```text
memory.max: 64M
pids.max: 16
cpu.weight: 100
OOM task: FAILED with exit code -9 and oom_kill=1
unrelated task: SUCCEEDED
residual task cgroups: 0
base cgroup removed: true
```

Evidence:

```text
experiments/evidence/2026-12-08/kali-linux/
experiments/evidence/2026-12-08/openeuler-24.03/
```
