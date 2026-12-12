"""Scan tracked files for secrets, personal paths, and oversized artifacts."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "experiments" / "evidence" / "2026-12-12" / "submission-check"

SECRET_PATTERNS = {
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "github_token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    "openai_key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    "credential_assignment": re.compile(
        r"(?i)\b(?:password|passwd|api[_-]?key|access[_-]?token|secret)\s*[:=]\s*['\"][^'\"]+"
    ),
}

PERSONAL_PATH_PATTERNS = {
    "windows_user_path": re.compile(r"C:\\\\Users\\\\[^\\\s\"']+"),
    "linux_user_path": re.compile(r"/(?:home|root)/[A-Za-z0-9._-]+"),
}

SKIP_SUFFIXES = {
    ".db",
    ".sqlite",
    ".sqlite3",
    ".iso",
    ".vmdk",
    ".vdi",
    ".qcow2",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".zip",
    ".gz",
    ".xz",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def tracked_files() -> list[Path]:
    completed = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.decode("utf-8", errors="replace"))
    return [
        ROOT / item.decode("utf-8")
        for item in completed.stdout.split(b"\0")
        if item
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--max-bytes", type=int, default=5 * 1024 * 1024)
    args = parser.parse_args(argv)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)

    issues: list[dict[str, Any]] = []
    checked = 0
    for path in tracked_files():
        relative = path.relative_to(ROOT).as_posix()
        if not path.is_file():
            continue
        checked += 1
        size = path.stat().st_size
        if size > args.max_bytes:
            issues.append(
                {
                    "kind": "large_file",
                    "file": relative,
                    "line": 0,
                    "detail": f"{size} bytes",
                }
            )
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for line_number, line in enumerate(text.splitlines(), 1):
            for name, pattern in SECRET_PATTERNS.items():
                if pattern.search(line):
                    issues.append(
                        {
                            "kind": name,
                            "file": relative,
                            "line": line_number,
                            "detail": "sensitive-looking assignment or token",
                        }
                    )
            for name, pattern in PERSONAL_PATH_PATTERNS.items():
                if pattern.search(line):
                    issues.append(
                        {
                            "kind": name,
                            "file": relative,
                            "line": line_number,
                            "detail": "absolute local user path",
                        }
                    )

    result = {
        "generated_at": utc_now(),
        "tracked_files_checked": checked,
        "max_file_bytes": args.max_bytes,
        "issue_count": len(issues),
        "issues": issues,
        "all_passed": not issues,
    }
    (output / "submission-check.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    lines = [
        "# Submission file check",
        "",
        f"Tracked files checked: {checked}",
        f"Issues: {len(issues)}",
        "",
    ]
    if issues:
        lines.extend(
            [
                "| Type | File | Line |",
                "|---|---|---:|",
            ]
        )
        for issue in issues:
            lines.append(
                f"| {issue['kind']} | `{issue['file']}` | {issue['line']} |"
            )
    else:
        lines.append("No sensitive tokens, personal user paths, or oversized files were found.")
    (output / "SUMMARY.md").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
