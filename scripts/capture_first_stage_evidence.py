"""Capture real first-stage test, CLI, process, and environment evidence."""

from __future__ import annotations

import json
import locale
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_DIR = Path(
    os.environ.get(
        "AEGIS_EVIDENCE_DIR",
        str(ROOT / "experiments" / "evidence" / "2026-12-03" / "first-stage"),
    )
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_text_lf(path: Path, text: str) -> None:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if normalized:
        normalized = normalized.rstrip("\n") + "\n"
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(normalized)


def child_environment() -> dict[str, str]:
    environment = os.environ.copy()
    source_root = str(ROOT / "src")
    existing = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        f"{source_root}{os.pathsep}{existing}" if existing else source_root
    )
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONUTF8"] = "1"
    return environment


def read_os_release() -> dict[str, str]:
    path = Path("/etc/os-release")
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" not in line or line.startswith("#"):
            continue
        key, value = line.split("=", 1)
        values[key] = value.strip().strip('"')
    return values


def decode_output(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in data:
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode(locale.getpreferredencoding(False), errors="replace")


def run_command(
    name: str,
    command: list[str],
    *,
    timeout: float = 120,
) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    started_at = now()
    completed_bytes = subprocess.run(
        command,
        cwd=ROOT,
        env=child_environment(),
        capture_output=True,
        text=False,
        timeout=timeout,
        check=False,
    )
    completed = subprocess.CompletedProcess(
        args=completed_bytes.args,
        returncode=completed_bytes.returncode,
        stdout=decode_output(completed_bytes.stdout),
        stderr=decode_output(completed_bytes.stderr),
    )
    finished_at = now()
    write_text_lf(EVIDENCE_DIR / f"{name}.stdout.txt", completed.stdout)
    write_text_lf(EVIDENCE_DIR / f"{name}.stderr.txt", completed.stderr)
    event = {
        "event": name,
        "command": command,
        "started_at": started_at,
        "finished_at": finished_at,
        "returncode": completed.returncode,
    }
    return completed, event


def agentctl(*args: str) -> list[str]:
    return [sys.executable, "-m", "agentrt.cli", *args]


def main() -> int:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    events: list[dict[str, Any]] = []

    environment = {
        "captured_at": now(),
        "platform": platform.platform(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": sys.version,
        "python_executable": sys.executable,
        "sqlite": sqlite3.sqlite_version,
        "subprocess_available": hasattr(subprocess, "run"),
        "cgroup_v2_available_on_host": Path("/sys/fs/cgroup/cgroup.controllers").exists(),
        "os_release": read_os_release(),
    }
    cgroup_controllers = Path("/sys/fs/cgroup/cgroup.controllers")
    if cgroup_controllers.exists():
        environment["cgroup_controllers"] = cgroup_controllers.read_text(
            encoding="utf-8"
        ).strip()
    else:
        environment["cgroup_controllers"] = None
    write_text_lf(
        EVIDENCE_DIR / "environment.json",
        json.dumps(environment, ensure_ascii=False, indent=2) + "\n",
    )

    if os.name == "nt":
        wsl_completed, wsl_event = run_command("wsl-status", ["wsl.exe", "--status"])
        events.append(wsl_event)
    else:
        wsl_completed = subprocess.CompletedProcess(
            args=["wsl.exe", "--status"],
            returncode=0,
            stdout="",
            stderr="",
        )
    write_text_lf(
        EVIDENCE_DIR / "wsl-status.json",
        json.dumps(
            {
                "status": "captured" if os.name == "nt" else "not_applicable",
                "returncode": wsl_completed.returncode if os.name == "nt" else None,
                "stdout": wsl_completed.stdout,
                "stderr": wsl_completed.stderr,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
    )

    tests, event = run_command(
        "tests",
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
    )
    events.append(event)

    help_result, event = run_command("agentctl-help", agentctl("--help"))
    events.append(event)

    with tempfile.TemporaryDirectory(prefix="aegis-first-stage-") as temp_dir:
        db_path = str(Path(temp_dir) / "runtime.db")
        submit, event = run_command(
            "single-task-submit",
            agentctl(
                "--db",
                db_path,
                "submit",
                "--task-id",
                "first-stage-evidence",
                "--app-id",
                "first-stage",
                "--role",
                "MockAgent",
                "--payload",
                '{"prompt":"hello"}',
            ),
        )
        events.append(event)

        run_result, event = run_command(
            "single-task-run",
            agentctl("--db", db_path, "run", "first-stage-evidence"),
        )
        events.append(event)

        duplicate, event = run_command(
            "duplicate-submit",
            agentctl(
                "--db",
                db_path,
                "submit",
                "--task-id",
                "first-stage-evidence",
                "--app-id",
                "first-stage",
                "--role",
                "MockAgent",
            ),
        )
        events.append(event)

        cancel_submit, event = run_command(
            "cancel-submit",
            agentctl(
                "--db",
                db_path,
                "submit",
                "--task-id",
                "first-stage-cancel",
                "--app-id",
                "first-stage",
                "--role",
                "MockAgent",
            ),
        )
        events.append(event)

        cancel_result, event = run_command(
            "cancel-result",
            agentctl("--db", db_path, "cancel", "first-stage-cancel"),
        )
        events.append(event)

    write_text_lf(
        EVIDENCE_DIR / "events.jsonl",
        "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
    )

    submit_task = json.loads(submit.stdout)["task"] if submit.returncode == 0 else {}
    run_payload = json.loads(run_result.stdout) if run_result.returncode == 0 else {}
    cancelled_payload = (
        json.loads(cancel_result.stdout) if cancel_result.returncode == 0 else {}
    )
    tests_ok = tests.returncode == 0
    success_ok = run_payload.get("task", {}).get("state") == "SUCCEEDED"
    result_ok = run_payload.get("result", {}).get("text") == "hello"
    duplicate_ok = duplicate.returncode != 0
    cancel_ok = cancelled_payload.get("task", {}).get("state") == "CANCELLED"

    summary = [
        "# First-stage evidence",
        "",
        f"Generated at: {now()}",
        "",
        f"- Tests passed: {tests_ok} (exit code {tests.returncode})",
        f"- Submitted state: {submit_task.get('state')}",
        f"- Final state: {run_payload.get('task', {}).get('state')}",
        f"- Result text: {run_payload.get('result', {}).get('text')}",
        f"- Worker PID: {run_payload.get('result', {}).get('worker_pid')}",
        f"- Duplicate submission rejected: {duplicate_ok}",
        f"- Pending task cancellation succeeded: {cancel_ok}",
        f"- Host: {environment['platform']}",
        f"- os-release: {environment['os_release'].get('PRETTY_NAME')}",
        f"- Kernel: {environment['kernel']}",
        f"- Python: {sys.version.splitlines()[0]}",
        f"- SQLite: {sqlite3.sqlite_version}",
        f"- cgroup v2 available: {environment['cgroup_v2_available_on_host']}",
        (
            f"- WSL status return code: {wsl_completed.returncode}"
            if os.name == "nt"
            else "- WSL status: not applicable on Linux"
        ),
        "",
        "Raw stdout, stderr, command exit codes, environment values, and CLI",
        "events are stored beside this summary.",
    ]
    write_text_lf(
        EVIDENCE_DIR / "SUMMARY.md",
        "\n".join(summary) + "\n",
    )

    return 0 if all((tests_ok, success_ok, result_ok, duplicate_ok, cancel_ok)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
