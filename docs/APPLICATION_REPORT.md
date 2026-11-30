# Application and AI workflow verification

The application was verified from cleanup checkpoint `073fd80a9520cb19d70b25cb609c033e84106193` on `vamsi-build`. The browser used the React production build, Spring Boot, disposable PostgreSQL, and the private Python service. It used synthetic financial records and a loopback SMTP sink for registration and login codes.

## Browser workflows

- Registered through the normal email flow, verified the account code, signed in with an OTP, and checked token issuance and refresh, unauthorized requests, recovery when the browser session was missing, and logout.
- Saved and updated currency, balance, and reserve. Added income, a bill, and an expense, edited settlement details, and deleted an expense. Review of stale balance inclusion and missing essentials prevented actionable guidance.
- Verified affordable, unaffordable, and later purchases, along with invalid input, stale-result clearing, and saved forecast history. A disconnected engine showed an unavailable state, and after-deadline dates were informational.
- Ran the deterministic planner and then live Qwen 2.5 0.5B through llama.cpp. Java accepted the verified model option and the browser displayed it. An invalid option supplied through a separate test reply triggered the deterministic fallback in the same browser workflow.

## AI responsibilities and corrections

| Workflow | Verification |
| --- | --- |
| Website | Python verifies payable dates and gives the planner only those dates and the goal. Java validates the returned choice. The UI shows the selected timing without a conflicting payment instruction. Invalid replies, missing configuration, and provider failures retain the deterministic decision and use the offline timing selection. |
| CSV messages | Verified payroll, changes and termination, one-time freelance evidence, upcoming bills, pending refunds, and conflicts. Model-only facts are proposals requiring confirmation. Unsupported values and instruction-like messages cannot create or displace verified financial events. |
| CSV images | Verified the 16 shipped image and cache pairs. Added malformed, low-confidence, conflicting-currency and unavailable-evidence checks. An open image-linked obligation with an unverified amount yields the existing CSV no-recommendation shape. |

The planner chooses timing. Financial numbers, eligibility, reserves, and explanations are grounded in deterministic results. External Gmail delivery, Google OAuth sign-in, and live Anthropic extraction were outside live verification because provider credentials were unavailable. The four known D02 grocery reserve breaches remain. The website evaluates full payments from supplied dated cash flows. [Limitations](LIMITATIONS.md)

## Build and benchmark results

| Check | Result |
| --- | --- |
| Python | 228 core tests with one existing D02 expected failure, 32 service tests passed, and six starter cases matched |
| Java | All 148 tests passed, including PostgreSQL, real HTTP integration, Java-to-Python smoke, and packaging. The migration test checks V5 through V9 and still verifies legacy rows. The mailer test captures its own INFO event regardless of Spring test logging. |
| Frontend | 21 unit tests, production build, three existing browser scenarios, and the authenticated browser workflow over real services |
| Benchmark parity | All 355 predictions and explanations matched the cleanup checkpoint. Public normalized error was 7.43%, independent development error was 1.73% with 71/76 exact six-field matches, and all 250 bulk outputs met the contract with zero deadline or protected-spending violations. The frozen holdout remained intact and was excluded from testing. |

## Files modified

- `code/` — `llm_provider.py`, `main.py`, `message_extraction.py`, `vision_extraction.py`, `structured_adapter.py`, `tests/test_message_image_facts.py`, `tests/test_purchase_planner.py`, and `docs/ENGINE_SERVICE.md`.
- `product/backend/src/` — `main/java/com/buyorwait/engine/EngineResponseValidator.java`, `test/java/com/buyorwait/engine/EngineClientTest.java`, `test/java/com/buyorwait/finance/FinancialFactsMigrationTest.java`, and `test/java/com/buyorwait/security/VerificationMailerTest.java`.
- `product/frontend/` — `src/App.tsx`, `src/services/api.ts`, `src/features/finance/FinancialFactsPanel.tsx`, `src/features/finance/ForecastDecisions.tsx`, and `tests/financial-facts.test.mjs`.
- `product/docs/engine-integration.md` and `docs/` — `DEVELOPMENT.md`, `LIMITATIONS.md`, and this report.

## Start the application

Run the PostgreSQL Compose service, then start `code/engine_service.py`, Spring Boot via `.\mvnw.cmd spring-boot:run`, and Vite via `npm run dev` in separate terminals. Set the same private service token for Python and Java. The local preview works with password sign-in and the offline planner. [PowerShell commands](DEVELOPMENT.md#run-and-verify-locally) · [Live planner configuration](../code/docs/ENGINE_SERVICE.md#choose-a-purchase-planning-model)

Find the local verification checkpoint with `git log -1 --format=%H -- docs/APPLICATION_REPORT.md`.
