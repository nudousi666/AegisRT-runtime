# Stage 9 repeated experiments

Runs per experiment: 5

| Experiment | Variant | Metric | Median | P95 |
|---|---|---|---:|---:|
| exp1_makespan | serial | makespan | 0.8734 | 0.8783 |
| exp1_makespan | concurrent | makespan | 0.2739 | 0.3252 |
| exp2_scheduler | fifo | makespan | 0.8947 | 0.8967 |
| exp2_scheduler | critical | makespan | 0.8919 | 0.8921 |
| exp2_scheduler | fifo | mean_wait | 0.3991 | 0.3999 |
| exp2_scheduler | critical | mean_wait | 0.3973 | 0.3982 |
| exp2_scheduler | fifo | p95_wait | 0.791 | 0.792 |
| exp2_scheduler | critical | p95_wait | 0.7874 | 0.7884 |
| exp3_context | 16_agents | dedup_ratio | 184.5351 | 184.5351 |
| exp4_checkpoint | kill_step_3 | resumed_from | 2.0 | 2.0 |
| exp5_cgroup | oom | status |  |  |

Checks: `{"all_runs_completed": true, "cgroup_completed_on_all_runs": true, "five_runs_per_metric": true, "oom_other_agent_survived_all_runs": true}`

Charts: `concurrency_makespan.svg`, `scheduler_makespan.svg`,
`scheduler_wait.svg`, `context_storage.svg`,
`checkpoint_recovery.svg`.

All values are generated from `runs.jsonl` and the per-run JSONL files.
