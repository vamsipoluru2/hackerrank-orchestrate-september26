# Benchmarks

The published metrics use the deterministic engine and offline evidence. Development scenarios have an independent reference ledger. Public labels measure agreement on the supplied examples. The 250 bulk requests check output and schedule validity.

| Suite | Published result |
| --- | --- |
| 25 public examples | 4/25 exact on all six decision fields, 20/25 affordability, and 22/25 payment method |
| 80 independent development cases | 71/76 exact on all six fields, 1.73% normalized amount error, and 4/4 missing-input outcomes |
| 250 original requests | 250/250 contract-compatible rows. All 187 emitted schedules passed checks against the engine forecast. |
| Frozen 40-case holdout | Original predictions, metrics, and source fingerprint retained exactly. Later release-blocker replay was regression testing on the known cases. |

The normalized amount metric averages absolute safe-to-pay error divided by the requested amount. All 355 public, development, and bulk predictions and explanations matched the pre-cleanup checkout. Four development cases still breach reserve when checked against independently realized grocery expenses. [Published run](../code/evaluation/final_engine/after/results.json) · [Original baseline](../code/evaluation/phase4a/baseline/results.json) · [Frozen holdout](../code/evaluation/final_engine/holdout/results.json) · [Release corrections](../code/evaluation/release_blockers/REPORT.md)

## Reproduce the public, development, and bulk runs

From `code/`, use a new output directory for every run.

```sh
python -m evaluation.phase4a.run --suite baseline --output-dir evaluation/runs/local-parity
```

The runner captures the three suites and records predictions, summary metrics, and source hashes. The frozen holdout is retained for provenance. The fixtures directory holds the archived sample outputs used by tests and the six starter snapshots.

From the repository root, the existing diagnostics are:

```sh
python code/evaluation/tools/compare_samples.py
python code/evaluation/tools/debug_request.py request_01
python code/evaluation/tools/compare_planners.py
python code/evaluation/tools/synthetic_benchmark.py
```

The planner comparison defaults to the offline policy. Optional comparisons use `--llama MODEL=ORIGIN` or `--anthropic MODEL` with the appropriate configured provider. `--output PATH` writes a JSON report. Historic model comparisons and experimental grocery forecast runs are available through the archive.

## Recover historical evidence

The local Git tag `vamsi-build-pre-cleanup` points to `0aa011aa6e0bb31d1bd025c1b8fad35bc09ba8d6`. Browse an original report or list the tagged tree without switching branches:

```sh
git show vamsi-build-pre-cleanup:code/evaluation/phase4d/REPORT.md
git show vamsi-build-pre-cleanup:code/evaluation/tools/PLANNER_MODEL_COMPARISON.md
git ls-tree -r --name-only vamsi-build-pre-cleanup
```

For broad recovery, `git worktree add --detach ../buyorwait-archive vamsi-build-pre-cleanup` opens the complete checkpoint in a separate directory. Use the archived source hashes and the commit recorded for each frozen run when verifying historical provenance.
