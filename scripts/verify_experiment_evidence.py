"""Verify aggregated experiment data against every per-run JSONL row."""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "experiments" / "evidence" / "2026-12-12" / "stage9"


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args(argv)
    output = Path(args.output_dir)

    runs = load_jsonl(output / "runs.jsonl")
    statuses = load_jsonl(output / "run_status.jsonl")
    environment = json.loads((output / "environment.json").read_text(encoding="utf-8"))
    with (output / "aggregated.csv").open(encoding="utf-8", newline="") as handle:
        aggregated = list(csv.DictReader(handle))

    source_rows: list[dict[str, Any]] = []
    source_checks: list[bool] = []
    for status in statuses:
        run_path = output / "runs" / status["run"] / "experiments.jsonl"
        source_checks.append(run_path.exists())
        if not run_path.exists():
            continue
        raw_rows = load_jsonl(run_path)
        for raw in raw_rows:
            source_rows.append({"run": status["run"], **raw})
    by_run_key = {
        (
            row["run"],
            row["experiment"],
            row["variant"],
            row["metric"],
        ): row["value"]
        for row in runs
    }
    source_checks.append(
        len(source_rows) == len(runs)
        and all(
            by_run_key[
                (
                    row["run"],
                    row["experiment"],
                    row["variant"],
                    row["metric"],
                )
            ]
            == row["value"]
            for row in source_rows
        )
    )

    grouped: dict[tuple[str, str, str], list[float]] = defaultdict(list)
    grouped_counts: dict[tuple[str, str, str], int] = defaultdict(int)
    for row in runs:
        key = (row["experiment"], row["variant"], row["metric"])
        grouped_counts[key] += 1
        if isinstance(row["value"], (int, float)) and not isinstance(row["value"], bool):
            grouped[key].append(float(row["value"]))

    aggregate_checks: list[bool] = []
    for row in aggregated:
        key = (row["experiment"], row["variant"], row["metric"])
        values = grouped.get(key, [])
        aggregate_checks.append(int(row["runs"]) == grouped_counts.get(key, 0))
        if values and row["median"]:
            aggregate_checks.append(abs(float(row["median"]) - sorted(values)[len(values) // 2]) < 1e-9)
        if values and row["p95"]:
            rank = max(1, math.ceil(0.95 * len(values)))
            aggregate_checks.append(
                abs(float(row["p95"]) - sorted(values)[rank - 1]) < 1e-9
            )

    charts = [
        "concurrency_makespan.svg",
        "scheduler_makespan.svg",
        "scheduler_wait.svg",
        "context_storage.svg",
        "checkpoint_recovery.svg",
    ]
    checks = {
        "five_complete_runs": len(statuses) >= 5
        and all(status["returncode"] == 0 for status in statuses),
        "per_run_jsonl_matches_runs_jsonl": all(source_checks),
        "aggregates_match_raw_numeric_values": all(aggregate_checks),
        "python_hash_seed_fixed": environment.get("python_hash_seed") == "0",
        "cgroup_v2_recorded": environment.get("cgroup_v2") is True,
        "at_least_two_charts": sum(
            (output / name).is_file() and (output / name).stat().st_size > 0
            for name in charts
        )
        >= 2,
        "cgroup_pass_samples": len(
            [
                row
                for row in runs
                if row["experiment"] == "exp5_cgroup"
                and row["variant"] == "oom"
                and row["metric"] == "status"
                and row["value"] == "completed"
            ]
        )
        >= 5,
    }
    verification = {
        "source_run_count": len(statuses),
        "source_row_count": len(source_rows),
        "aggregate_row_count": len(aggregated),
        "checks": checks,
        "all_passed": all(checks.values()),
    }
    (output / "verification.json").write_text(
        json.dumps(verification, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(verification, ensure_ascii=False))
    return 0 if verification["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
