# Repository cleanup

The starting checkpoint was `0aa011aa6e0bb31d1bd025c1b8fad35bc09ba8d6` on `vamsi-build`. The local tag `vamsi-build-pre-cleanup` preserves that complete tracked tree, including the original audit, reorganization report, experimental runs, and practice source.

## Active tracked tree

```text
.github/workflows/           Product CI
.gitignore                  Local settings and generated output rules
AGENTS.md, CLAUDE.md        Repository instructions
README.md                   Overview and quick start
code/
  *.py, cache/              Python engine, private service, and evidence caches
  tests/, service_tests/    Python regression and HTTP tests
  docs/                     Service setup and structured adapter rules
  evaluation/
    fixtures/, tools/       Exact saved inputs and reusable diagnostics
    phase4a/                Offline runner, reference validator, labels, baseline provenance
    final_engine/           Final published output, source hashes, original holdout
    release_blockers/       Correction report
    usage_report.md        Submission model and token report
dataset/                    Original inputs, payments, media, and output template
docs/                       Architecture, development, benchmarks, and limitations
output.csv                  Existing batch submission artifact
problem_statement.md       CSV challenge specification
product/
  backend/                  Spring Boot, domain packages, migrations, and Maven Wrapper
  frontend/                 React and Three.js, feature directories, and npm lockfile
  docs/                     API, financial facts, client, forecasting, and mail operations
  compose*.yaml             Deployment configuration
```

## Removed and relocated

- Archived 173 tracked files. These include the Java practice source, local IDE settings, empty evaluation entry point, older phase and audit reports, intermediate benchmark dumps, and research-only forecasting scripts. The original Phase 4A summary, metadata, and patch remain alongside the reusable runner.
- Moved `sample_output.csv` from `code/evaluation/`, `rebuild_starter_cases.json` from `code/evaluation/history/`, and `public_predictions.csv` from `code/evaluation/phase4d/after/` into `code/evaluation/fixtures/`. The Phase 4D CSV is now `phase4d_public_predictions.csv`. Updated the test, starter check, sample comparator, and runner paths without regenerating any fixture.
- Retired the ignored local submission ZIP and compiled Java practice class after copying them outside the repository. Local auth settings, virtual environments, and other development prerequisites remain ignored. Added Docker ignore files to keep local dependencies, build outputs, and secrets out of build contexts.
- Consolidated the maintained documentation and kept the existing API guide path and contract examples. [Archive recovery commands](BENCHMARKS.md#recover-historical-evidence)

## Verification

| Check | Result |
| --- | --- |
| Public, independent development, and bulk | All 355 predictions and explanations matched the archived baseline. The two generated CSVs were byte-identical. The direct CLI also produced the same 250 bulk rows. |
| Python | 221 core cases with the known D02 expected failure, 32 service tests passed, and six starter responses matched the previous checkpoint. |
| Evaluation tools | Four retained commands ran successfully. Their output matched apart from measured planner latency. |
| Java | 145/146 in the combined suite, matching the previous checkpoint. Auth, engine contract, real Python smoke, and the HTTP workflow with disposable PostgreSQL passed. The isolated mailer suite passed 6/6 and Maven packaged the app. |
| Frontend and Compose | 19 tests and three browser scenarios passed. The production bundle matched byte for byte. Compose configuration validated. |

The source and migration checks matched the tag for all application modules, Flyway files, and dependency manifests. The original holdout inputs, results, and freeze manifest are identical to the tag. The holdout was excluded from the cleanup run. Expected issues remain the four D02 grocery misses, the legacy migration-count assertion, and the SMTP success-log assertion that only fails in the combined suite. [Published metrics](BENCHMARKS.md) · [Limitations](LIMITATIONS.md)

Find the final local commit with `git log -1 --format=%H -- docs/CLEANUP_REPORT.md`.
