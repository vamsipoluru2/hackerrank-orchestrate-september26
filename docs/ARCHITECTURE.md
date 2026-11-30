# Architecture

Buy or Wait? shares one deterministic calculation core between a standalone CSV workflow and a website forecast workflow. Both check dated cash movements, payment eligibility, and the minimum reserve using decimal arithmetic.

| Directory | Ownership |
| --- | --- |
| `product/frontend/` | React and Three.js UI. Landing, financial facts, and forecast history use signed-in requests through the shared API client. |
| `product/backend/` | Spring Boot and Spring Security. Account access, snapshot assembly, PostgreSQL persistence, and Flyway migrations. |
| `code/` | Python ledger reconciliation, forecast rules, decision core, CSV entry point, and private HTTP adapter. |
| `code/evaluation/` and `dataset/` | Offline benchmark runner, independent reference validator, versioned fixtures and results, and the original challenge inputs. |
| `product/compose*.yaml` | Local deployment for Nginx, Spring Boot, the private Python engine, and persistent PostgreSQL. |

## Website request flow

1. The user records a dated balance, reserve, and cash movements. Saving a new observation invalidates earlier coverage and opening-balance assertions. Coverage includes the weekly allowance for unlisted essentials or an explicit zero.
2. The readiness preview validates saved inputs. Evaluation assembles a fresh owner-scoped snapshot and sends it to Python using a shared service credential.
3. The structured adapter checks the 90-day supplied-flow forecast. The optional planner chooses among verified instructions. Java validates the response before saving the forecast and its snapshot. History shows the saved assumptions and any informational after-deadline date. [API guide](../product/docs/engine-integration.md)

The base record and its settlement evidence are separate writes. If the facts write fails, the editor retains the record ID for retry. An unsaved edit blocks preview or evaluation until the user resolves it. [Financial facts](../product/docs/FINANCIAL_FACTS.md)

## CSV request flow

`code/main.py` reads `dataset/`, reconciles financial evidence, and projects recurring cash flows. Extraction uses the shipped caches and optional model fallbacks. The shared engine evaluates available payment terms, checks the reserve and deadline, and writes one ordered result per request. [Python modules](../code/README.md) · [CSV specification](../problem_statement.md)
