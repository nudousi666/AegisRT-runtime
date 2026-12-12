"""One-command test and complete-demo check for a clean checkout."""

from __future__ import annotations

import argparse
import json
import locale
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "experiments" / "evidence" / "2026-12-12" / "clean-check"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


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
    output_dir: Path,
    *,
    timeout: int = 180,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    env["PYTHONHASHSEED"] = "0"
    env["PYTHONIOENCODING"] = "utf-8"
    completed_bytes = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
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
    (output_dir / f"{name}.stdout.txt").write_text(
        completed.stdout, encoding="utf-8"
    )
    (output_dir / f"{name}.stderr.txt").write_text(
        completed.stderr, encoding="utf-8"
    )
    return completed


def git_commit() -> str | None:
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return completed.stdout.strip() if completed.returncode == 0 else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args(argv)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    tests = run_command(
        "tests",
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        output_dir,
    )
    demo = run_command(
        "demo",
        [
            sys.executable,
            str(ROOT / "scripts" / "run_stage8_demo.py"),
            "--output-dir",
            str(output_dir / "demo"),
        ],
        output_dir,
    )
    checks = {
        "tests_passed": tests.returncode == 0,
        "complete_demo_passed": demo.returncode == 0,
    }
    summary: dict[str, Any] = {
        "generated_at": utc_now(),
        "git_commit": git_commit(),
        "python": sys.version,
        "platform": sys.platform,
        "checks": checks,
        "all_passed": all(checks.values()),
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / "SUMMARY.md").write_text(
        "# Clean checkout checks\n\n"
        f"Generated at: {summary['generated_at']}\n\n"
        f"- Tests passed: {checks['tests_passed']}\n"
        f"- Complete demo passed: {checks['complete_demo_passed']}\n"
        f"- Git commit: `{summary['git_commit']}`\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
