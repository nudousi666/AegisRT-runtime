"""Run five repetitions of all Runtime experiments and aggregate real data."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import platform
import socket
import sqlite3
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from statistics import median
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "experiments" / "evidence" / "2026-12-12" / "stage9"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def p95_nearest_rank(values: list[float]) -> float:
    ordered = sorted(values)
    rank = max(1, math.ceil(0.95 * len(ordered)))
    return ordered[min(rank - 1, len(ordered) - 1)]


def number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def aggregate_rows(
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[
            (str(row["experiment"]), str(row["variant"]), str(row["metric"]))
        ].append(row)
    output: list[dict[str, Any]] = []
    for (experiment, variant, metric), values in sorted(grouped.items()):
        raw_values = [item["value"] for item in values]
        numeric = [float(value) for value in raw_values if number(value)]
        output.append(
            {
                "experiment": experiment,
                "variant": variant,
                "metric": metric,
                "runs": len(values),
                "median": median(numeric) if len(numeric) == len(values) else "",
                "p95": p95_nearest_rank(numeric) if len(numeric) == len(values) else "",
                "min": min(numeric) if len(numeric) == len(values) else "",
                "max": max(numeric) if len(numeric) == len(values) else "",
                "unit": values[0].get("unit", ""),
                "note": values[0].get("note", ""),
                "values_json": json.dumps(raw_values, ensure_ascii=False, sort_keys=True),
            }
        )
    return output


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def metric_map(aggregated: list[dict[str, Any]]) -> dict[tuple[str, str, str], dict[str, Any]]:
    return {
        (row["experiment"], row["variant"], row["metric"]): row
        for row in aggregated
    }


def svg_bar_chart(
    path: Path,
    *,
    title: str,
    labels: list[str],
    medians: list[float],
    p95s: list[float],
    unit: str,
    color: str = "#2563eb",
) -> None:
    width = 900
    height = 360
    left = 80
    right = 40
    top = 72
    bottom = 64
    plot_width = width - left - right
    plot_height = height - top - bottom
    maximum = max(medians + p95s) or 1.0
    group_width = plot_width / len(labels)
    bar_width = min(54.0, group_width / 3)
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{left}" y="36" font-family="Arial" font-size="20" font-weight="700" fill="#0f172a">{escape(title)}</text>',
        f'<text x="{left}" y="58" font-family="Arial" font-size="12" fill="#475569">Median (dark) and nearest-rank P95 (light), {escape(unit)}</text>',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_height}" stroke="#94a3b8"/>',
        f'<line x1="{left}" y1="{top + plot_height}" x2="{width - right}" y2="{top + plot_height}" stroke="#94a3b8"/>',
    ]
    for index, label in enumerate(labels):
        center = left + group_width * (index + 0.5)
        median_height = medians[index] / maximum * plot_height
        p95_height = p95s[index] / maximum * plot_height
        median_x = center - bar_width
        p95_x = center + 4
        elements.extend(
            [
                f'<rect x="{median_x:.2f}" y="{top + plot_height - median_height:.2f}" width="{bar_width:.2f}" height="{median_height:.2f}" fill="{color}"/>',
                f'<rect x="{p95_x:.2f}" y="{top + plot_height - p95_height:.2f}" width="{bar_width:.2f}" height="{p95_height:.2f}" fill="{color}" opacity="0.35"/>',
                f'<text x="{center:.2f}" y="{top + plot_height + 24}" text-anchor="middle" font-family="Arial" font-size="13" fill="#0f172a">{escape(label)}</text>',
                f'<text x="{median_x:.2f}" y="{top + plot_height - median_height - 7:.2f}" text-anchor="middle" font-family="Arial" font-size="11" fill="#0f172a">{medians[index]:.4g}</text>',
                f'<text x="{p95_x + bar_width:.2f}" y="{top + plot_height - p95_height - 7:.2f}" text-anchor="middle" font-family="Arial" font-size="11" fill="#475569">{p95s[index]:.4g}</text>',
            ]
        )
    elements.append("</svg>")
    path.write_text("\n".join(elements) + "\n", encoding="utf-8")


def environment() -> dict[str, Any]:
    cgroup = Path("/sys/fs/cgroup/cgroup.controllers")
    os_release: dict[str, str] = {}
    release_path = Path("/etc/os-release")
    if release_path.exists():
        for line in release_path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                os_release[key] = value.strip().strip('"')
    return {
        "captured_at": now(),
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "os_release": os_release,
        "python": sys.version,
        "python_executable": sys.executable,
        "sqlite": sqlite3.sqlite_version,
        "python_hash_seed": os.environ.get("PYTHONHASHSEED"),
        "cgroup_v2": cgroup.exists(),
        "cgroup_controllers": cgroup.read_text(encoding="utf-8").strip()
        if cgroup.exists()
        else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args(argv)
    if args.runs < 5:
        raise SystemExit("--runs must be at least 5")
    output = Path(args.output_dir)
    runs_dir = output / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)

    all_rows: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []
    command = [sys.executable, str(ROOT / "scripts" / "run_experiments.py")]
    for index in range(1, args.runs + 1):
        run_id = f"run-{index:02d}"
        run_dir = runs_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["AEGIS_EXPERIMENT_OUT"] = str(run_dir)
        env["PYTHONHASHSEED"] = "0"
        env["PYTHONIOENCODING"] = "utf-8"
        completed = subprocess.run(
            command,
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        (run_dir / "stdout.txt").write_text(completed.stdout, encoding="utf-8")
        (run_dir / "stderr.txt").write_text(completed.stderr, encoding="utf-8")
        status = {
            "run": run_id,
            "returncode": completed.returncode,
            "finished_at": now(),
        }
        statuses.append(status)
        if completed.returncode != 0:
            continue
        rows = [
            json.loads(line)
            for line in (run_dir / "experiments.jsonl").read_text(
                encoding="utf-8"
            ).splitlines()
            if line.strip()
        ]
        for row in rows:
            all_rows.append({"run": run_id, **row})

    write_jsonl(output / "runs.jsonl", all_rows)
    write_jsonl(output / "run_status.jsonl", statuses)
    aggregated = aggregate_rows(all_rows)
    with (output / "aggregated.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        fieldnames = [
            "experiment",
            "variant",
            "metric",
            "runs",
            "median",
            "p95",
            "min",
            "max",
            "unit",
            "note",
            "values_json",
        ]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(aggregated)
    (output / "environment.json").write_text(
        json.dumps(environment(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    metrics = metric_map(aggregated)
    required = [
        ("exp1_makespan", "serial", "makespan"),
        ("exp1_makespan", "concurrent", "makespan"),
        ("exp2_scheduler", "fifo", "makespan"),
        ("exp2_scheduler", "critical", "makespan"),
        ("exp2_scheduler", "fifo", "mean_wait"),
        ("exp2_scheduler", "critical", "mean_wait"),
        ("exp2_scheduler", "fifo", "p95_wait"),
        ("exp2_scheduler", "critical", "p95_wait"),
        ("exp3_context", "16_agents", "dedup_ratio"),
        ("exp4_checkpoint", "kill_step_3", "resumed_from"),
        ("exp5_cgroup", "oom", "status"),
    ]
    checks = {
        "all_runs_completed": all(item["returncode"] == 0 for item in statuses),
        "five_runs_per_metric": all(
            metrics.get(key, {}).get("runs") == args.runs for key in required
        ),
        "cgroup_completed_on_all_runs": len(
            [
                row
                for row in all_rows
                if row["experiment"] == "exp5_cgroup"
                and row["variant"] == "oom"
                and row["metric"] == "status"
                and row["value"] == "completed"
            ]
        )
        == args.runs,
        "oom_other_agent_survived_all_runs": len(
            [
                row
                for row in all_rows
                if row["experiment"] == "exp5_cgroup"
                and row["variant"] == "healthy"
                and row["metric"] == "healthy_state"
                and row["value"] == "SUCCEEDED"
            ]
        )
        == args.runs,
    }

    svg_bar_chart(
        output / "concurrency_makespan.svg",
        title="Serial vs concurrent makespan",
        labels=["Serial", "Concurrent"],
        medians=[
            float(metrics[("exp1_makespan", "serial", "makespan")]["median"]),
            float(metrics[("exp1_makespan", "concurrent", "makespan")]["median"]),
        ],
        p95s=[
            float(metrics[("exp1_makespan", "serial", "makespan")]["p95"]),
            float(metrics[("exp1_makespan", "concurrent", "makespan")]["p95"]),
        ],
        unit="seconds",
        color="#2563eb",
    )
    svg_bar_chart(
        output / "scheduler_makespan.svg",
        title="FIFO vs critical-path makespan",
        labels=["FIFO", "Critical path"],
        medians=[
            float(metrics[("exp2_scheduler", "fifo", "makespan")]["median"]),
            float(metrics[("exp2_scheduler", "critical", "makespan")]["median"]),
        ],
        p95s=[
            float(metrics[("exp2_scheduler", "fifo", "makespan")]["p95"]),
            float(metrics[("exp2_scheduler", "critical", "makespan")]["p95"]),
        ],
        unit="seconds",
        color="#0f766e",
    )
    svg_bar_chart(
        output / "scheduler_wait.svg",
        title="FIFO vs critical-path queue wait",
        labels=["FIFO", "Critical path"],
        medians=[
            float(metrics[("exp2_scheduler", "fifo", "mean_wait")]["median"]),
            float(metrics[("exp2_scheduler", "critical", "mean_wait")]["median"]),
        ],
        p95s=[
            float(metrics[("exp2_scheduler", "fifo", "p95_wait")]["median"]),
            float(metrics[("exp2_scheduler", "critical", "p95_wait")]["median"]),
        ],
        unit="seconds; bars show mean wait and median per-run P95",
        color="#0369a1",
    )
    svg_bar_chart(
        output / "context_storage.svg",
        title="Context logical vs physical bytes",
        labels=["Logical", "Physical"],
        medians=[
            float(metrics[("exp3_context", "16_agents", "logical_bytes")]["median"]),
            float(metrics[("exp3_context", "16_agents", "physical_bytes")]["median"]),
        ],
        p95s=[
            float(metrics[("exp3_context", "16_agents", "logical_bytes")]["p95"]),
            float(metrics[("exp3_context", "16_agents", "physical_bytes")]["p95"]),
        ],
        unit="bytes",
        color="#7c3aed",
    )
    svg_bar_chart(
        output / "checkpoint_recovery.svg",
        title="Checkpoint recovery work",
        labels=["Resumed from", "Steps re-executed"],
        medians=[
            float(metrics[("exp4_checkpoint", "kill_step_3", "resumed_from")]["median"]),
            float(metrics[("exp4_checkpoint", "kill_step_3", "steps_executed")]["median"]),
        ],
        p95s=[
            float(metrics[("exp4_checkpoint", "kill_step_3", "resumed_from")]["p95"]),
            float(metrics[("exp4_checkpoint", "kill_step_3", "steps_executed")]["p95"]),
        ],
        unit="steps",
        color="#ea580c",
    )

    def value(exp: str, variant: str, metric: str, field: str = "median") -> Any:
        return metrics[(exp, variant, metric)][field]

    summary = {
        "generated_at": now(),
        "runs": args.runs,
        "checks": checks,
        "all_passed": all(checks.values()),
        "headline": {
            "serial_makespan_median_s": value("exp1_makespan", "serial", "makespan"),
            "concurrent_makespan_median_s": value("exp1_makespan", "concurrent", "makespan"),
            "concurrent_speedup": round(
                float(value("exp1_makespan", "serial", "makespan"))
                / float(value("exp1_makespan", "concurrent", "makespan")),
                4,
            ),
            "fifo_makespan_median_s": value("exp2_scheduler", "fifo", "makespan"),
            "critical_makespan_median_s": value("exp2_scheduler", "critical", "makespan"),
            "fifo_mean_wait_median_s": value("exp2_scheduler", "fifo", "mean_wait"),
            "critical_mean_wait_median_s": value("exp2_scheduler", "critical", "mean_wait"),
            "context_dedup_ratio_median": value("exp3_context", "16_agents", "dedup_ratio"),
            "checkpoint_resumed_from_median": value("exp4_checkpoint", "kill_step_3", "resumed_from"),
            "checkpoint_steps_executed_median": value("exp4_checkpoint", "kill_step_3", "steps_executed"),
            "cgroup_oom_kills_median": value("exp5_cgroup", "oom", "oom_kills"),
        },
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    lines = [
        "# Stage 9 repeated experiments",
        "",
        f"Runs per experiment: {args.runs}",
        "",
        "| Experiment | Variant | Metric | Median | P95 |",
        "|---|---|---|---:|---:|",
    ]
    for key in required:
        row = metrics[key]
        lines.append(
            f"| {key[0]} | {key[1]} | {key[2]} | {row['median']} | {row['p95']} |"
        )
    lines.extend(
        [
            "",
            f"Checks: `{json.dumps(checks, sort_keys=True)}`",
            "",
            "Charts: `concurrency_makespan.svg`, `scheduler_makespan.svg`,",
            "`scheduler_wait.svg`, `context_storage.svg`,",
            "`checkpoint_recovery.svg`.",
            "",
            "All values are generated from `runs.jsonl` and the per-run JSONL files.",
        ]
    )
    (output / "SUMMARY.md").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )
    failures = output / "failures"
    failures.mkdir(exist_ok=True)
    (failures / "README.md").write_text(
        "# Preserved failure evidence\n\n"
        "Earlier Windows/exploratory runs are intentionally retained under\n"
        "`experiments/evidence/2026-12-03/continued/` and test failure logs under\n"
        "`experiments/evidence/` rather than deleted. This stage's control run\n"
        "requires cgroup v2; unavailable hosts are recorded as unavailable, not\n"
        "as successful isolation.\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
