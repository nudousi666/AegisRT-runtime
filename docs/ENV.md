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
