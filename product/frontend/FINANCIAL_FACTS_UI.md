# Financial facts and readiness preview (Task 15)

Task 16 adds an explicit **Evaluate and save forecast** action and separate
forecast history alongside this read-only preview. See
[ENGINE_DECISIONS.md](../backend/ENGINE_DECISIONS.md) for current behavior,
configuration, tests and untested manual browser steps. React calls only Java;
the new evaluation action allows Java to call private Python.

Use `http://127.0.0.1:5173` consistently. Vite proxies relative `/api` calls to
the local Spring Boot backend at port 8080. The backend owns sessions, CSRF,
authorization, validation and PostgreSQL. This UI never calls Python directly.

## Local checks

Node 20.20.2 and npm 10.8.2 were used with the existing lockfile/dependencies.
From `product/frontend`:

```powershell
npm.cmd test
npm.cmd run build
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Do not start a second dev server if port 5173 is occupied. Tests use Node's
built-in runner, the existing TypeScript compiler, React server rendering and
mocked fetch; no test dependency was added. They cover payloads, exact decimal
money, null/stale facts, acknowledgement defaults, conditional income fields,
readiness/errors, and cookie/CSRF request handling. Server rendering is not
browser interaction testing.

## Behavior and boundaries

- Account setup reads/writes `/api/v1/financial-facts/profile`. Unknown legacy
  balance defaults are not filled in as confirmed facts. The only supported
  balance basis is settled cash before unsettled debits are reserved; a bank's
  available balance may require reconciliation first. Every save requires an
  explicit basis acknowledgement and creates a new observation.
- Record creation first uses `/api/records`, then attaches facts with
  `PUT /api/v1/financial-facts/records/{id}`. Base values and their legacy status
  are separate from settlement/cash facts. If the second write fails, the
  editor retains the created ID and retries only the facts write. Closing or
  reloading leaves that record available for review; it is not auto-deleted.
  Existing records' base fields are preserved when reviewing their facts.
- Null facts remain unknown. Stale opening-balance inclusion is unselected,
  even if the old assertion was true/false. Income classification appears only
  for income records. Only confirmed salary counts as supported future income;
  other future credits are excluded until settled.
- Expense coverage is a separate explicit declaration. Its checkbox always
  starts unchecked and financial edits clear it. Saving unchecked withdraws
  confirmation. Coverage must reach request date + 90 days, even with an empty
  ledger; a shorter purchase deadline does not shorten coverage requirements.
- Preview calls only `POST /api/v1/financial-facts/snapshots`. HTTP 422 is shown
  as field-specific missing/unsupported facts, HTTP 400 as validation issues,
  and genuine HTTP 403 remains an access/CSRF failure. “Financial details
  complete” is readiness, never an affordability result. No snapshot/decision
  history write occurs. Request/financial edits clear the displayed preview;
  a completed preview describes saved facts at that time, not live bank data.
- Money stays decimal text in forms and API payloads. Summary arithmetic uses
  integer cents (`bigint`). Existing legacy decision history still comes from
  the old numeric-response API; its calculation and history contracts are
  unchanged. The old purchase check is separate from snapshot preview.
- Unsaved profile/record edits block preview and coverage submission. No
  acknowledgement or financial confirmation is submitted automatically.

## Manual browser verification — not executed in this session

Automation reported no available apps or browsers. The following clicks remain
untested; the automated component/helper checks do not replace them.

1. Open **http://127.0.0.1:5173**. Use a dedicated test inbox/account; complete
   registration verification and password + login OTP normally. Do not share
   codes or credentials. With an old account, verify null facts appear unknown.
2. In **Balance & reserve**, enter INR, balance `50000.00`, reserve `10000.00`,
   observation date `2026-10-19`. Choose settled cash before pending debits,
   read the explanation, tick the basis acknowledgement and save. It must clear
   the acknowledgement afterward and request record/coverage review.
3. Choose **Add record**. Enter BILL, description `Synthetic Task15 bill`,
   amount `20000.00`, due date `2026-10-20`, ledger status Upcoming. Enter
   settlement date `2026-10-20`, INR, cash state scheduled, confirmation
   confirmed, opening-balance inclusion **No**. Save. Review its record number
   and persisted facts. Income type must be absent for a bill; an income record
   editor must show it. Do not invent confirmed salary just to complete setup.
4. In **Purchase snapshot preview**, enter item `Synthetic Task15 purchase`,
   amount `15000.00`, request `2026-10-19`, deadline `2026-11-18`. Keep the
   conservative ordering option. Preview before coverage is confirmed: expect
   actionable coverage issues (HTTP 422), not “not affordable”.
5. In **Expense coverage confirmation**, review all essential/expected expenses,
   including pending debits. Set complete-through date `2027-01-17`, explicitly
   tick the declaration and save. Preview again: expect **Financial details
   complete**, plus the statement that readiness is not affordability. An old
   account may need additional records reconciled first; follow its field paths.
6. Change the preview amount to `999999.99`. The prior result must disappear.
   Previewing can still be ready: this endpoint does not decide affordability.
   Opting into daily netting must require selecting the explicit option.
7. Try `1.001` in a money field and a deadline beyond `2027-01-17`: expect form
   validation before submission, or a field-specific Java validation error.
   A short expense-coverage date should save but prevent readiness.
8. Save the same balance observation again. Verify record inclusion becomes
   unknown/stale and coverage needs reconfirmation. Review the bill against the
   new balance, explicitly select **No**, save facts, then explicitly reconfirm
   coverage. Neither assertion should be silently restored by the UI.
9. Refresh. Saved financial data should persist; acknowledgement checkboxes
   should remain unchecked and no old ready result should be shown. In DevTools,
   inspect only statuses/paths (never copy cookies/tokens): facts GET/PUTs and
   Java snapshot POST should be present; no Python request or purchase-decision
   POST should occur from preview. Check console/network for errors.
10. Log out. Protected forms/data should disappear. Re-entering must follow the
    existing session/OTP login flow. Test records remain in that test account;
    remove only the records you created if cleanup is wanted, then reconfirm
    coverage if continuing to use that account.

## Backend startup evidence

Task 15 restarted only the verified local backend via its existing
`start-local.ps1`, reusing Windows-encrypted settings. PostgreSQL remained on its
existing volume. Startup applied V5 and V6 successfully; all six Flyway entries
report success. Hikari connectivity, Hibernate initialization with validation
still enabled, Tomcat port 8080 and `/actuator/health` HTTP 200 / `UP` were
observed. The running OpenAPI document contains the V1 snapshot route.
Startup evidence is in ignored `product/backend/.local/task15-startup.log`.
No synthetic financial rows were created during these checks.

Use Ctrl+C in the relevant terminal to stop a normally launched process. This
session's backend was launched in a hidden PowerShell process; its Java PID is
reported in the completion message. Stop that exact Java PID with
`Stop-Process -Id <reported-backend-pid>` if it still owns port 8080. Stop the
existing Vite process only if desired. From `product`, `docker compose -f
compose.yaml -f compose.local.yaml stop db` safely stops PostgreSQL and preserves
its volume. Never use `down -v` for this development database.
