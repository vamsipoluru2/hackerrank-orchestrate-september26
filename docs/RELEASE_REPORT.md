# Portfolio release

The React and Three.js website, Java API, PostgreSQL database, and private Python engine ran together in Docker Compose on November 30, 2026. The deployment was verified from application checkpoint `88eafc860ce31680b06a953153f4ea3888c2c821` on `vamsi-build`.

## Run locally

Follow the [quick start](../README.md#run-the-website) to generate `.local/demo.env`. Then run from the repository root.

```powershell
docker compose --env-file .local/demo.env -p buyorwait-demo -f product/compose.yaml up -d --build --wait
docker compose --env-file .local/demo.env -p buyorwait-demo -f product/compose.yaml ps
```

Open [the website](http://127.0.0.1:8080) or [Java API health](http://127.0.0.1:8080/actuator/health). The website is the only published port and binds to host loopback. The default uses local password sign-in and the offline timing policy. The database persists in the project's named volume. [Development and optional Qwen setup](DEVELOPMENT.md#run-the-local-docker-demo)

## What passed

- The production website loaded through Nginx. Java and Python health checks passed, and Flyway applied all nine migrations to the isolated PostgreSQL database.
- A browser registered and signed in with a synthetic user. It received access and refresh cookies, and unauthenticated access was rejected before sign-in and after logout.
- The browser saved a balance and reserve, created income, bill, and expense records, edited a bill, and removed an expense. Incomplete expense coverage disabled assessment and the API returned HTTP 422 when previewed.
- Affordable, delayed, and unaffordable purchases returned the expected statuses. Invalid amounts cleared earlier results, and an after-deadline date appeared as an advisory with an empty payment plan.
- After all four containers were stopped and recreated, the browser signed in again and reopened the same profile, records, and forecast history. Reconfiguring live mode to use an unavailable local provider returned a verified offline date with the AI warning.

## Measured latency

Windows host with an Intel Core i5-10300H at 2.50 GHz. Docker Engine 29.8.0 and Compose 5.5.1 ran Linux containers with eight logical CPUs and 5.79 GiB available to Docker. The synthetic cases used two cash movements and three purchase outcomes. The private client ran inside the Python container. The authenticated client ran on the host and timed Nginx, Java, Python, and saving to PostgreSQL. Sign-in and CSRF setup were outside the timed interval.

Each layer had three warm-up calls, then 20 requests at each concurrency level. Latencies are for successful requests, and p95 uses the nearest rank. No requests were retried.

| Layer | Concurrency | Success | Failures | Median ms | P95 ms | Max ms |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Private Python HTTP | 1 | 20/20 (100%) | 0 | 842.60 | 1101.35 | 1437.69 |
| Private Python HTTP | 5 | 8/20 (40%) | 12 × 503 | 1042.72 | 1218.65 | 1218.65 |
| Private Python HTTP | 10 | 4/20 (20%) | 16 × 503 | 1010.35 | 1068.47 | 1068.47 |
| Authenticated Java API | 1 | 19/20 (95%) | 1 × 504 | 1016.81 | 1587.60 | 1587.60 |
| Authenticated Java API | 5 | 8/20 (40%) | 12 × 503 | 1074.03 | 1111.40 | 1111.40 |
| Authenticated Java API | 10 | 4/20 (20%) | 16 × 503 | 1400.72 | 1495.50 | 1495.50 |

The private service admits two simultaneous evaluations without an evaluation queue. The 503 responses reflect that limit. A single authenticated assessment timed out with 504 during the measured serial run. A separate first browser attempt also timed out while Maven verification was running. The full browser rerun passed. These are local demo measurements on one machine.

### Local planner

A separate host-only test used CPython 3.14.5 and llama.cpp with Qwen2.5-0.5B-Instruct Q4_K_M on four CPU threads, a 2,048-token context and one slot. Each mode ran two warm-up requests and eight timed requests serially. Evaluation is the in-process financial adapter, including any planner call. The provider column times the local HTTP round trip and model generation together, separate from the deterministic calculation. Docker HTTP and database overhead are excluded.

| Mode | Evaluation median / p95 / max (ms) | Provider median / p95 / max (ms) | Valid model responses | Fallbacks |
| --- | --- | --- | --- | ---: |
| Deterministic calculation | 0.42 / 0.63 / 0.63 | — | — | 0 |
| Calculation plus offline timing | 0.40 / 0.51 / 0.51 | — | — | 0 |
| Calculation plus live Qwen | 1810.86 / 3020.12 / 3020.12 | 1810.17 / 3019.35 / 3019.35 | 8/8 (100%) | 0 |

All eight live replies selected an allowed option. The unavailable-provider browser check separately confirmed the fallback path in Docker. The application checkpoint also exercised live and invalid-model replies through the browser. [Application verification](APPLICATION_REPORT.md)

[Reproduce the sample](DEVELOPMENT.md#reproduce-the-latency-sample)

## Financial parity and regression tests

| Suite | Result |
| --- | --- |
| Public | 25/25 identical to the checkpoint. 7.43% normalized amount error, 4/25 exact on all six fields, 20/25 affordability, and 22/25 payment method. |
| Independent development | 80/80 identical. 1.73% normalized amount error, 71/76 exact on all six fields among decision cases, and 4/4 missing-input outcomes. |
| Original bulk CSV | 250/250 identical and contract-compatible. All 187 emitted schedules passed checks against the engine forecast, with zero deadline or protected-spending violations. |
| Original starter | 6/6 passed and matched the checkpoint exactly. |
| Regression suites | 228 Python core cases with one expected D02 failure, 32 Python service tests, 148 Java tests and Maven packaging, 21 frontend tests and the production build, and three browser smoke scenarios. The separate real Docker browser workflow passed. |

The 355 comparisons include predictions, explanations, and schedule checks. The original frozen holdout and the labeled post-correction regression replay were preserved without rerunning the holdout. [Benchmark definitions, archived results, and recovery](BENCHMARKS.md)

## Portfolio demo

1. Create an account with a synthetic address such as `demo@example.invalid`, then sign in.
2. Record a ₹50,000 balance as of October 20, 2026, with a ₹10,000 reserve. Choose settled cash excluding unsettled debits and acknowledge the balance basis.
3. Add a confirmed scheduled ₹20,000 bill settling October 21 and a confirmed scheduled ₹20,000 salary settling October 30. Use INR, select salary as the income type, and identify both as outside the observed balance.
4. Try to evaluate a purchase before confirming expenses. Then confirm coverage through January 18, 2027, and enter a zero weekly allowance for this fully specified synthetic ledger.
5. With an October 20 request date and November 19 deadline, check a ₹15,000 purchase that is affordable now, a ₹25,000 purchase that must wait until October 30, and a ₹100,000 purchase that is unaffordable.
6. Pick the flexibility goal and show the latest verified payment date in offline mode, or the verified model choice when live Qwen is configured. Reopen a saved forecast from history and compare its inputs with the current profile.

## Limitations and repository review

- Four D02 development cases breach reserve against independently realized grocery expenses. Website forecasts require explicit essential-expense coverage and use a one-currency, full-payment, 90-day forecast. A saved result is conditional on its inputs. [Limitations](LIMITATIONS.md)
- The local SMTP sink was verified at the application checkpoint. External Gmail delivery, Google OAuth sign-in, and live Anthropic extraction were unverified.
- Verification used synthetic accounts. The tracked-tree review found no credential material, model weights, generated build directories, or unrelated learning files. The dependency lockfile, pinned Python requirements, Maven wrappers, archive tags, and benchmark evidence are retained.
- Before public redistribution, verify permission for the challenge statement, supplied CSVs and images, and derived caches, fixtures, and evaluation outputs that reproduce supplied material. Use the synthetic demo for portfolio screenshots and walkthroughs. [HackerRank terms](https://www.hackerrank.com/about-us/terms-of-service)

## Resume bullets

- Built a React and Three.js financial planning app backed by Spring Boot, PostgreSQL, and a private Python service, with authenticated profiles, evidence-based cash-flow forecasts, and persistent decision history.
- Developed a deterministic Decimal forecasting engine that reduced normalized amount error from 7.12% to 1.73% on 80 independent development scenarios, a 75.7% relative reduction, and produced 250/250 contract-compatible CSV outputs.
- Restricted local Qwen planning to verified dates and tested deterministic fallback through a Docker Compose stack, with 148 Java tests and 355 matching financial predictions and explanations at release.

## Files modified

- Deployment files include `product/compose.yaml`, `product/.env.example`, `product/frontend/Dockerfile`, `product/frontend/nginx.conf`, `code/Dockerfile`, and `code/.dockerignore`.
- The measurement command lives in `product/backend/scripts/benchmark-release.py`.
- Documentation updates cover `README.md`, `docs/ARCHITECTURE.md`, `docs/DEVELOPMENT.md`, `code/docs/ENGINE_SERVICE.md`, and this report.

Find the local release commit with `git log -1 --format=%H -- docs/RELEASE_REPORT.md`.
