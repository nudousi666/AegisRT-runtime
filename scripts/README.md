# Scripts

Reproducible setup, demo, experiment, and evidence entry points.

## `run_experiments.py`

Runs the five experiments and writes `experiments/evidence/2026-12-03/continued/`
JSONL and CSV:

```powershell
python scripts/run_experiments.py
```

Set `AEGIS_EXPERIMENT_OUT` to write evidence to another directory, for example
the Kali/openEuler runs under `experiments/evidence/2026-12-08/`.

## `run_stage8_demo.py`

Runs the complete code-review demo twice: once as a baseline and once with a
Reviewer crash. It writes traces, the patch, both JSON summaries, and a digest
comparison under `experiments/evidence/2026-12-09/demo/`.

## `run_experiment_suite.py`

Runs all five experiments five or more times and writes combined raw JSONL,
median/P95 aggregates, environment metadata, and SVG charts.

## `verify_experiment_evidence.py`

Recomputes every aggregate from per-run JSONL and fails if a value is missing or
mismatched.

## `run_all_checks.py`

Runs the full test suite and complete Demo from a clean checkout.

## `check_submission.py`

Scans tracked files for credential-like text, personal absolute paths, and
files larger than the configured limit.

## `capture_first_stage_evidence.py`

Captures the v0.1 first-stage CLI/test/environment evidence. Kept for history.

## `create_openeuler_vm.ps1`

Creates the reproducible VMware VMX configuration for the validated
openEuler 24.03 LTS VMDK. The image itself is not committed.

## `enable_wsl_features.ps1`

Enables the WSL and VirtualMachinePlatform Windows features. It does not
restart the machine automatically.

Scripts must use real runtime output and must not contain fabricated results.
