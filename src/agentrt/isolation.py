"""Optional cgroup v2 isolation for Linux; safe no-op elsewhere."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path


class CgroupError(RuntimeError):
    """Raised when requested cgroup isolation cannot be established."""


class CgroupIsolation:
    def __init__(
        self,
        base: str = "/sys/fs/cgroup/aegisrt",
        *,
        memory_max: str = "64M",
        pids_max: str = "32",
        cpu_weight: str = "100",
        cgroup_root: str = "/sys/fs/cgroup",
        strict: bool = False,
    ) -> None:
        self.base = Path(base)
        self.cgroup_root = Path(cgroup_root)
        self.memory_max = memory_max
        self.pids_max = pids_max
        self.cpu_weight = cpu_weight
        self.enabled = False
        self.setup_error: str | None = None
        self.oom_kills: dict[str, int] = {}
        if os.name != "posix" or not (self.cgroup_root / "cgroup.controllers").exists():
            return
        try:
            self._configure_base()
            self.enabled = True
        except OSError as exc:
            self.setup_error = str(exc)
            if strict:
                raise CgroupError(f"cgroup v2 setup failed: {exc}") from exc

    def _configure_base(self) -> None:
        available = set(
            (self.cgroup_root / "cgroup.controllers").read_text(encoding="utf-8").split()
        )
        required = {"cpu", "memory", "pids"}
        missing = required - available
        if missing:
            raise OSError(
                f"required cgroup controllers unavailable: {', '.join(sorted(missing))}"
            )
        root_subtree_control = self.cgroup_root / "cgroup.subtree_control"
        root_current = set(
            root_subtree_control.read_text(encoding="utf-8").split()
        )
        root_missing = required - root_current
        if root_missing:
            root_subtree_control.write_text(
                " ".join(f"+{name}" for name in sorted(root_missing)),
                encoding="utf-8",
            )
        self.base.mkdir(parents=True, exist_ok=True)
        subtree_control = self.base / "cgroup.subtree_control"
        current = set(subtree_control.read_text(encoding="utf-8").split())
        missing_enabled = required - current
        if missing_enabled:
            subtree_control.write_text(
                " ".join(f"+{name}" for name in sorted(missing_enabled)),
                encoding="utf-8",
            )
        for limit_file in ("memory.max", "memory.swap.max", "pids.max", "cpu.weight"):
            if not (self.base / limit_file).exists():
                raise OSError(f"cgroup limit file missing after setup: {limit_file}")

    @staticmethod
    def _directory_name(task_id: str) -> str:
        digest = hashlib.sha256(task_id.encode("utf-8")).hexdigest()[:16]
        return f"task-{digest}"

    def cgroup_path(self, task_id: str) -> Path:
        return self.base / self._directory_name(task_id)

    def attach(self, pid: int, task_id: str) -> bool:
        if not self.enabled:
            return False
        target = self.cgroup_path(task_id)
        try:
            target.mkdir(parents=True, exist_ok=True)
            (target / "memory.max").write_text(self.memory_max, encoding="utf-8")
            if (target / "memory.swap.max").exists():
                (target / "memory.swap.max").write_text("0", encoding="utf-8")
            (target / "pids.max").write_text(self.pids_max, encoding="utf-8")
            if (target / "cpu.weight").exists():
                (target / "cpu.weight").write_text(self.cpu_weight, encoding="utf-8")
            (target / "cgroup.procs").write_text(str(pid), encoding="utf-8")
            self.oom_kills[task_id] = self.oom_kill_count(task_id)
            return True
        except OSError as exc:
            try:
                target.rmdir()
            except OSError:
                pass
            raise CgroupError(
                f"could not attach pid {pid} for task {task_id}: {exc}"
            ) from exc

    def oom_kill_count(self, task_id: str) -> int:
        if not self.enabled:
            return 0
        events = self.cgroup_path(task_id) / "memory.events"
        try:
            lines = events.read_text(encoding="utf-8").splitlines()
        except OSError:
            return 0
        values = {
            key: int(value)
            for key, value in (line.split(maxsplit=1) for line in lines if " " in line)
        }
        count = values.get("oom_kill", 0)
        self.oom_kills[task_id] = count
        return count

    def cleanup(self, task_id: str) -> None:
        if not self.enabled:
            return
        target = self.cgroup_path(task_id)
        try:
            target.rmdir()
        except OSError:
            pass

    def cleanup_base(self) -> None:
        if not self.enabled:
            return
        try:
            self.base.rmdir()
        except OSError:
            pass
