# Scripts

Reproducible setup, demo, experiment, and evidence entry points.

## `run_experiments.py`

Runs the five experiments and writes `experiments/evidence/2026-12-03/continued/`
JSONL and CSV:

```powershell
python scripts/run_experiments.py
```

## `capture_first_stage_evidence.py`

Captures the v0.1 first-stage CLI/test/environment evidence. Kept for history.

## `enable_wsl_features.ps1`

Enables the WSL and VirtualMachinePlatform Windows features. It does not
restart the machine automatically.

Scripts must use real runtime output and must not contain fabricated results.
