"""Optional cgroup v2 isolation for Linux; safe no-op elsewhere."""

from __future__ import annotations

import os
from pathlib import Path


class CgroupIsolation:
    def __init__(
        self,
        base: str = "/sys/fs/cgroup/aegisrt",
        *,
        memory_max: str = "64M",
        pids_max: str = "32",
        cpu_weight: str = "100",
    ) -> None:
        self.base = Path(base)
        self.memory_max = memory_max
        self.pids_max = pids_max
        self.cpu_weight = cpu_weight
        self.enabled = False
        if os.name == "posix" and Path("/sys/fs/cgroup/cgroup.controllers").exists():
            try:
                self.base.mkdir(parents=True, exist_ok=True)
                self.enabled = True
            except OSError:
                self.enabled = False

    def attach(self, pid: int, task_id: str) -> bool:
        if not self.enabled:
            return False
        target = self.base / task_id
        try:
            target.mkdir(parents=True, exist_ok=True)
            (target / "memory.max").write_text(self.memory_max, encoding="utf-8")
            (target / "pids.max").write_text(self.pids_max, encoding="utf-8")
            if (target / "cpu.weight").exists():
                (target / "cpu.weight").write_text(self.cpu_weight, encoding="utf-8")
            (target / "cgroup.procs").write_text(str(pid), encoding="utf-8")
            return True
        except OSError:
            self.enabled = False
            return False

    def cleanup(self, task_id: str) -> None:
        if not self.enabled:
            return
        target = self.base / task_id
        try:
            target.rmdir()
        except OSError:
            pass
