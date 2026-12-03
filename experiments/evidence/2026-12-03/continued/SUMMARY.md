# 2026-12-03 Continued Experiment Summary

Environment: Windows 11, Python 3.11.18, SQLite 3.53.1, local workspace.
Runtime: AegisRT v0.4.0, MockLLM, deterministic tools.
Raw data: `experiments.jsonl` and `summary.csv` in this directory.

## Results

| Experiment | Variant | Metric | Value | Note |
|---|---|---|---|---|
| 1 makespan | serial | makespan | 1.1510 s | 6 tasks, max_running=1 |
| 1 makespan | concurrent | makespan | 0.3409 s | 6 tasks, max_running=4 |
| 2 scheduling | fifo | first started | short-1 | submission order |
| 2 scheduling | critical | first started | chain-a | longest downstream chain |
| 2 scheduling | fifo | makespan | 1.1126 s | 6 tasks, max_running=1 |
| 2 scheduling | critical | makespan | 0.9589 s | 6 tasks, max_running=1 |
| 3 context | 16 agents | logical bytes | 71046 | shared base + forks |
| 3 context | 16 agents | physical bytes | 385 | SHA-256 blocks + zlib |
| 3 context | 16 agents | dedup ratio | 184.5351x | logical / physical |
| 3 context | 16 agents | blocks / refs | 17 / 33 | 16 forks + base |
| 4 checkpoint | kill step 3 | retry count | 1 | one retry |
| 4 checkpoint | kill step 3 | resumed from | 2 | steps 1-2 not rerun |
| 4 checkpoint | kill step 3 | steps executed | 2 | steps 3-4 after retry |
| 4 checkpoint | kill step 3 | checkpoint step | 4 | final committed step |
| 5 cgroup | OOM | status | skipped | cgroup v2 unavailable on Windows |

## Interpretation

- Concurrency reduced makespan from 1.1510 s to 0.3409 s on six 0.2 s tasks.
- Critical-path ordering started the long chain before the short tasks; in this
  single run it also reduced makespan. This is a microbenchmark, not a
  statistical claim.
- 16 forked contexts shared one base block. The logical total was 71,046 bytes
  while physical storage was 385 bytes, a 184.5x dedup ratio.
- A kill before step 3 resumed at step 2, re-executed only steps 3-4, and
  reached checkpoint 4.
- The cgroup OOM experiment was not run on Windows. It must be run on a Linux
  host with cgroup v2, ideally the planned openEuler 24.03 VM.

## Limitations

- Each variant was run once; this is a mechanism demonstration, not a
  statistically robust benchmark.
- The cgroup experiment is unverified on this host.
- MockLLM and deterministic tools isolate runtime behavior from model variance.
- The scheduling result depends on the synthetic task shape and should be
  repeated with more seeds before being presented as a general performance win.
