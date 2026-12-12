"""Run and verify the complete code-review demo twice."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "experiments" / "evidence" / "2026-12-09" / "demo"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def reset_file(path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        try:
            path.with_name(path.name + suffix).unlink()
        except FileNotFoundError:
            pass


def run_cli_demo(
    name: str,
    *,
    output_dir: Path,
    crash_reviewer: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], subprocess.CompletedProcess[str]]:
    db_path = output_dir / f"{name}.db"
    trace_path = output_dir / f"{name}-trace.jsonl"
    reset_file(db_path)
    reset_file(trace_path)
    command = [
        sys.executable,
        "-m",
        "agentrt.cli",
        "--db",
        str(db_path),
        "demo",
        "--max-running",
        "4",
        "--trace",
        str(trace_path),
        "--prefix",
        "demo",
    ]
    if crash_reviewer:
        command.extend(["--crash-reviewer", crash_reviewer])
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(ROOT / "src")
    environment["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    (output_dir / f"{name}.stderr.txt").write_text(completed.stderr, encoding="utf-8")
    if completed.returncode != 0:
        (output_dir / f"{name}.stdout.txt").write_text(
            completed.stdout, encoding="utf-8"
        )
        raise RuntimeError(f"{name} demo failed with code {completed.returncode}")
    payload = json.loads(completed.stdout)
    (output_dir / f"{name}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    events = [
        json.loads(line)
        for line in trace_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return payload, events, completed


def max_active_reviewers(events: list[dict[str, Any]]) -> int:
    starts: dict[str, float] = {}
    intervals: list[tuple[float, float]] = []
    for event in events:
        task_id = str(event.get("task_id", ""))
        if "-reviewer-" not in task_id:
            continue
        timestamp = datetime.fromisoformat(str(event["ts"])).timestamp()
        if event["event"] == "worker_started":
            starts[task_id] = timestamp
        elif event["event"] in {"task_succeeded", "task_failed"} and task_id in starts:
            intervals.append((starts.pop(task_id), timestamp))
    points: list[tuple[float, int]] = []
    for start, end in intervals:
        points.extend(((start, 1), (end, -1)))
    active = 0
    peak = 0
    for _timestamp, delta in sorted(points, key=lambda item: (item[0], item[1])):
        active += delta
        peak = max(peak, active)
    return peak


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args(argv)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    baseline, baseline_events, _ = run_cli_demo("baseline", output_dir=output_dir)
    crashed, crashed_events, _ = run_cli_demo(
        "crash-storage",
        output_dir=output_dir,
        crash_reviewer="storage",
    )

    baseline_trace = baseline_events
    crash_trace = crashed_events
    baseline_reviewers = {
        event["task_id"]
        for event in baseline_trace
        if event["event"] == "worker_started" and "-reviewer-" in event["task_id"]
    }
    baseline_peak = max_active_reviewers(baseline_trace)
    crash_peak = max_active_reviewers(crash_trace)
    crash_events = [
        event
        for event in crash_trace
        if event["event"] in {"worker_crash_injected", "retry_scheduled"}
    ]
    report = baseline["report"]
    checks = {
        "end_to_end_succeeded": baseline["summary"]["succeeded"] == 8,
        "repository_tests_passed_after_fix": report["tests"]["passed"],
        "initial_repository_tests_failed": not report["initial_tests"]["passed"],
        "all_four_reviewer_results": set(report["reviewers"])
        == {"auth", "api", "storage", "tests"},
        "four_reviewers_observed": len(baseline_reviewers) == 4,
        "four_reviewers_overlapped": baseline_peak >= 4 and crash_peak >= 3,
        "reviewer_crash_recovered": crashed["summary"]["succeeded"] == 8
        and bool(crash_events),
        "summary_digest_matches": baseline["summary_digest"]
        == crashed["summary_digest"],
    }
    summary = {
        "generated_at": utc_now(),
        "baseline": {
            "summary": baseline["summary"],
            "summary_digest": baseline["summary_digest"],
            "reviewer_peak": baseline_peak,
        },
        "crash_run": {
            "summary": crashed["summary"],
            "summary_digest": crashed["summary_digest"],
            "reviewer_peak": crash_peak,
            "events": crash_events,
        },
        "context_stats": baseline["context_stats"],
        "report": report,
        "checks": checks,
        "all_passed": all(checks.values()),
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / "diff.patch").write_text(
        report["patch"]["diff"] + "\n",
        encoding="utf-8",
    )
    lines = [
        "# Complete code-review demo",
        "",
        f"Generated at: {summary['generated_at']}",
        "",
        "| Check | Result |",
        "|---|---|",
    ]
    lines.extend(
        f"| {name.replace('_', ' ')} | {value} |"
        for name, value in checks.items()
    )
    lines.extend(
        [
            "",
            f"Baseline digest: `{baseline['summary_digest']}`",
            f"Crash-run digest: `{crashed['summary_digest']}`",
            f"Baseline reviewer peak: {baseline_peak}",
            f"Crash-run reviewer peak: {crash_peak}",
            f"Context stats: `{json.dumps(baseline['context_stats'], sort_keys=True)}`",
            "",
            "The Tester executes the generated repository tests; it does not",
            "substitute a MockLLM response for a test result.",
        ]
    )
    (output_dir / "SUMMARY.md").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "output": str(output_dir),
                "all_passed": summary["all_passed"],
                "checks": checks,
            },
            ensure_ascii=False,
        )
    )
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
