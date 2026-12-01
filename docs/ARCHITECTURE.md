# Architecture

Buy or Wait? shares one deterministic calculation core between a standalone CSV workflow and a website forecast workflow. Both check dated cash movements, payment eligibility, and the minimum reserve using decimal arithmetic.

| Directory | Ownership |
| --- | --- |
| `product/frontend/` | React workspace and Three.js landing. The workspace uses the shared API client for signed-in requests. |
| `product/backend/` | Spring Boot and Spring Security. Account access, snapshot assembly, PostgreSQL persistence, and Flyway migrations. |
| `code/` | Python ledger reconciliation, forecast rules, decision core, CSV entry point, and private HTTP adapter. |
| `code/evaluation/` and `dataset/` | Offline benchmark runner, independent reference validator, versioned fixtures and results, and the original challenge inputs. |
| `product/compose*.yaml` | Local deployment for Nginx, Spring Boot, the private Python engine, and persistent PostgreSQL. |

## Website request flow

1. The user records a dated balance, reserve, and cash movements. Saving a new observation invalidates earlier coverage and opening-balance assertions. Coverage includes the weekly allowance for unlisted essentials or an explicit zero.
2. The readiness preview validates saved inputs. Evaluation assembles a fresh owner-scoped snapshot and sends it to Python using a shared service credential.
3. The structured adapter checks the 90-day supplied-flow forecast. The optional planner chooses among verified instructions. Java validates the response before saving the forecast and its snapshot. History shows the saved assumptions and any informational after-deadline date. [API guide](../product/docs/engine-integration.md)

The workspace at `/` opens balance, expense coverage, and purchase dialogs. The record editor at `/records` writes the ledger row and its settlement evidence in one transaction. Record filters and totals are computed over the owner's full collection, with amounts grouped by currency. Forecast history at `/forecasts` paginates saved assessments. Detail at `/forecasts/:id` reads the original snapshot and result. Both lists use an ID tie-breaker for stable ordering. [Financial records API](../product/docs/FINANCIAL_FACTS.md#workspace-records-api) · [Forecast API](../product/docs/ENGINE_DECISIONS.md#paginated-forecast-history)

## Calculation and model boundaries

Python validates dated events, projects the cash balance, and checks eligibility before preparing timing options. The model receives verified options and a purchase preference. Python checks the selected option against both the financial constraints and goal, then uses the deterministic policy if the response fails validation. Java independently validates the engine response before persistence. The browser uses the saved planner source and warning to distinguish live AI from a rule-based result. [Engine models and timeouts](../code/docs/ENGINE_SERVICE.md#choose-a-purchase-planning-model)

## CSV request flow

`code/main.py` reads `dataset/`, reconciles financial evidence, and projects recurring cash flows. Extraction uses the shipped caches and optional model fallbacks. The shared engine evaluates available payment terms, checks the reserve and deadline, and writes one ordered result per request. [Python modules](../code/README.md) · [CSV specification](../problem_statement.md)
