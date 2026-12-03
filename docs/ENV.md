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

## WSL state

The Windows features `Microsoft-Windows-Subsystem-Linux` and
`VirtualMachinePlatform` were enabled through the reviewed script
`scripts/enable_wsl_features.ps1`.

Windows reports `RestartNeeded=True`. Before the restart, `wsl --status` still
returns exit code 50 and reports that WSL is not installed.

Pending after restart:

```text
wsl --install -d Ubuntu --no-launch
wsl --set-default-version 2
```

Ubuntu's first launch requires the user to create the Linux account and password.

## cgroup v2

Not validated yet. Confirm after the WSL/Ubuntu restart:

```bash
test -f /sys/fs/cgroup/cgroup.controllers
cat /sys/fs/cgroup/cgroup.controllers
```

## openEuler route

Not validated. WSL Ubuntu is the development environment only and is not a
substitute for openEuler evidence. A later openEuler 24.03 LTS VM or cloud host is
still required for the national-OS and cgroup stage.

## Evidence

Raw first-stage evidence is stored in:

```text
experiments/evidence/2026-12-03/first-stage/
```

