"""Deterministic repository fixture and tools for the code-review demo."""

from __future__ import annotations

import difflib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

MARKER = ".aegis-demo"

FIXTURE_FILES = {
    "auth.py": (
        "def can_login(role: str) -> bool:\n"
        '    return role == "user"\n'
    ),
    "api.py": (
        "def status_code(ok: bool) -> int:\n"
        "    return 500 if ok else 200\n"
    ),
    "storage.py": (
        "def normalize_key(key: str) -> str:\n"
        "    return key\n"
    ),
    "tests/test_fixture.py": (
        "import unittest\n\n"
        "from auth import can_login\n"
        "from api import status_code\n"
        "from storage import normalize_key\n\n\n"
        "class FixtureTests(unittest.TestCase):\n"
        "    def test_admin_can_login(self):\n"
        '        self.assertTrue(can_login("admin"))\n\n'
        "    def test_http_statuses(self):\n"
        "        self.assertEqual(status_code(True), 200)\n"
        "        self.assertEqual(status_code(False), 500)\n\n"
        "    def test_storage_key_normalization(self):\n"
        '        self.assertEqual(normalize_key(" User-1 "), "user-1")\n\n\n'
        'if __name__ == "__main__":\n'
        "    unittest.main()\n"
    ),
}

FIXED_FILES = {
    "auth.py": (
        "def can_login(role: str) -> bool:\n"
        '    return role in {"user", "admin"}\n'
    ),
    "api.py": (
        "def status_code(ok: bool) -> int:\n"
        "    return 200 if ok else 500\n"
    ),
    "storage.py": (
        "def normalize_key(key: str) -> str:\n"
        "    return key.strip().lower()\n"
    ),
}

REVIEW_FINDINGS = {
    "auth": "AUTH-001: admin is rejected by can_login",
    "api": "API-001: successful requests return HTTP 500",
    "storage": "STORAGE-001: normalize_key preserves case and whitespace",
    "tests": "TEST-001: repository tests expose three mismatches",
}


def create_demo_repository(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / MARKER).write_text("aegisrt-demo-v1\n", encoding="utf-8")
    for relative, content in FIXTURE_FILES.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


def ensure_demo_repository(root: str | Path) -> Path:
    path = Path(root).resolve()
    marker = path / MARKER
    if not marker.is_file() or marker.read_text(encoding="utf-8").strip() != "aegisrt-demo-v1":
        raise ValueError(f"not an AegisRT demo repository: {path}")
    return path


def run_demo_tests(root: str | Path) -> dict[str, Any]:
    workspace = ensure_demo_repository(root)
    for cache_dir in workspace.rglob("__pycache__"):
        shutil.rmtree(cache_dir, ignore_errors=True)
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(workspace)
    environment["PYTHONHASHSEED"] = "0"
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-v",
        ],
        cwd=workspace,
        env=environment,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"
    match = re.search(r"Ran (\d+) tests?", combined)
    failures = sorted(set(re.findall(r"^FAIL: ([A-Za-z0-9_]+)", combined, re.MULTILINE)))
    return {
        "passed": completed.returncode == 0,
        "returncode": completed.returncode,
        "tests_run": int(match.group(1)) if match else 0,
        "failures": failures,
        "result": "OK" if completed.returncode == 0 else "FAILED",
    }


def plan_demo(root: str | Path, areas: list[str]) -> dict[str, Any]:
    workspace = ensure_demo_repository(root)
    return {
        "areas": list(areas),
        "initial_tests": run_demo_tests(workspace),
        "workflow": [
            "review",
            "fix",
            "test",
            "report",
        ],
    }


def review_demo(
    root: str | Path,
    area: str,
    *,
    delay_seconds: float = 0.1,
) -> dict[str, Any]:
    workspace = ensure_demo_repository(root)
    if area not in REVIEW_FINDINGS:
        raise ValueError(f"unknown review area: {area}")
    if delay_seconds:
        time.sleep(max(0.0, float(delay_seconds)))
    source_map = {
        "auth": "auth.py",
        "api": "api.py",
        "storage": "storage.py",
        "tests": "tests/test_fixture.py",
    }
    source = workspace / source_map[area]
    if not source.is_file():
        raise ValueError(f"review source missing: {source.relative_to(workspace)}")
    return {
        "area": area,
        "finding": REVIEW_FINDINGS[area],
        "files": [source_map[area]],
    }


def apply_demo_fix(
    root: str | Path,
    dependency_results: dict[str, Any],
) -> dict[str, Any]:
    workspace = ensure_demo_repository(root)
    diff_lines: list[str] = []
    reviews: dict[str, Any] = {}
    for dependency in dependency_results.values():
        output = dependency.get("output") if isinstance(dependency, dict) else None
        if isinstance(output, dict) and output.get("area") in REVIEW_FINDINGS:
            reviews[str(output["area"])] = output
    if set(reviews) != set(REVIEW_FINDINGS):
        raise ValueError("fixer did not receive all four reviewer results")

    for relative, fixed_content in FIXED_FILES.items():
        target = workspace / relative
        before = target.read_text(encoding="utf-8")
        target.write_text(fixed_content, encoding="utf-8")
        diff_lines.extend(
            difflib.unified_diff(
                before.splitlines(),
                fixed_content.splitlines(),
                fromfile=relative,
                tofile=relative,
                lineterm="",
            )
        )
    return {
        "files": sorted(FIXED_FILES),
        "diff": "\n".join(diff_lines),
        "reviews": reviews,
    }


def build_demo_report(dependency_results: dict[str, Any]) -> dict[str, Any]:
    outputs = [
        dependency.get("output")
        for dependency in dependency_results.values()
        if isinstance(dependency, dict)
    ]
    plan = next(
        (output for output in outputs if isinstance(output, dict) and "initial_tests" in output),
        None,
    )
    fix = next(
        (output for output in outputs if isinstance(output, dict) and "reviews" in output),
        None,
    )
    tests = next(
        (
            output
            for output in outputs
            if isinstance(output, dict) and "tests_run" in output
        ),
        None,
    )
    if plan is None or fix is None or tests is None:
        raise ValueError("reporter is missing planner, fixer, or tester output")
    return {
        "areas": plan["areas"],
        "initial_tests": plan["initial_tests"],
        "reviewers": fix["reviews"],
        "patch": {
            "files": fix["files"],
            "diff": fix["diff"],
        },
        "tests": tests,
    }
