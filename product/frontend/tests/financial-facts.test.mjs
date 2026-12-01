import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { pathToFileURL } from 'node:url'
import ts from 'typescript'
import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'

// Run the actual TS helpers/components with the already installed compiler and Node's test runner.
const require = createRequire(import.meta.url)
function moduleUrl(file, replacements = {}) {
  let code = ts.transpileModule(readFileSync(new URL(file, import.meta.url), 'utf8'), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext, jsx: ts.JsxEmit.ReactJSX },
  }).outputText
  for (const [specifier, target] of Object.entries(replacements)) code = code.replaceAll(`from "${specifier}"`, `from "${target}"`).replaceAll(`from '${specifier}'`, `from '${target}'`)
  return `data:text/javascript;base64,${Buffer.from(code).toString('base64')}`
}
const helpersUrl = moduleUrl('../src/features/finance/financialFacts.ts')
const facts = await import(helpersUrl)
const { api, SESSION_EXPIRED } = await import(moduleUrl('../src/services/api.ts', { '../features/finance/financialFacts': helpersUrl }))
const reactImports = {
  './financialFacts': helpersUrl,
  react: pathToFileURL(require.resolve('react')).href,
  'react/jsx-runtime': pathToFileURL(require.resolve('react/jsx-runtime')).href,
  'lucide-react': pathToFileURL(require.resolve('lucide-react')).href,
}
const controlsUrl = moduleUrl('../src/features/finance/WorkspaceControls.tsx', reactImports)
const forecastUrl = moduleUrl('../src/features/finance/ForecastDecisions.tsx', {
  ...reactImports, './WorkspaceControls': controlsUrl,
})
const { ForecastResult, ForecastFailure } = await import(forecastUrl)
const { BalanceDialog, CoverageDialog, PurchaseDialog, RecordEditor, SnapshotReadiness } = await import(moduleUrl('../src/features/finance/FinancialFactsPanel.tsx', {
  ...reactImports, './ForecastDecisions': forecastUrl, './WorkspaceControls': controlsUrl,
}))
const dialogProps = { api: async () => null, onClose: () => {}, onSave: () => {}, onCorrect: () => {} }
test('forecast results render all three financial statuses, exact money, dates and historical assumptions', () => {
  for (const affordability_status of ['affordable_now', 'affordable_later', 'not_affordable']) {
    const summary = { id: 'synthetic', evaluatedAt: '2026-10-20T10:00:00Z', contractVersion: '1.0', engineVersion: 'structured-v1.1.0',
      purchase: { item_name: 'Synthetic forecast', requested_amount: '9007199254740993.01', request_date: '2026-10-20', desired_completion_date: '2026-11-20' },
      result: { forecast_end_date: '2027-01-18', limitations: ['full_payment_only'], warnings: ['same_day_debits_before_credits'],
        decision: { currency: 'INR', amount_safe_to_pay: '12345.67', affordability_status, earliest_date_for_full_payment: affordability_status === 'not_affordable' ? null : '2026-10-21', completes_by_deadline: affordability_status !== 'not_affordable', decision_explanation: 'This amount is available today.' } } }
    const html = renderToStaticMarkup(React.createElement(ForecastResult, { summary }))
    assert.match(html, /Saved assessment/); assert.match(html, /Balance dated/); assert.match(html, /12,345.67/)
    assert.match(html.replaceAll(',', ''), /9007199254740993\.01/); assert.match(html, /This amount is available on the balance date/); assert.match(html, /Same-day debits/)
    assert.match(html, affordability_status === 'not_affordable' ? /None in this planning period/ : /2026-10-21/)
  }
})
test('forecast service errors are explicitly distinct from input issues and negative decisions', () => {
  const html = renderToStaticMarkup(React.createElement(ForecastFailure, { message: 'The forecast engine timed out.' }))
  assert.match(html, /Forecast unavailable/); assert.match(html, /timed out/); assert.match(html, /Affordability is still unknown/)
  assert.match(html, /Check forecast history/)
})
const profile = { homeCurrency: 'INR', currentBalance: '50000.00', minimumReserve: '10000.00', balanceAsOfDate: '2026-10-19', balanceBasis: facts.BASIS, financialProfileConfirmed: true, expenseCoverageConfirmed: true, expectedDebitsCompleteThrough: '2027-01-17', weeklyEssentialAllowance: '0.00' }
const record = { id: 7, kind: 'BILL', label: 'Synthetic bill', amount: '20000.00', dueDate: '2026-10-20', status: 'UPCOMING', settlementDate: null, currency: null, cashState: null, confirmation: null, incomeKind: null, includedInOpeningBalance: null, balanceInclusionCurrent: false }
test('decimal text preserves cents beyond binary floating-point precision', () => {
  assert.equal(facts.decimal('99999999999999999.99'), '99999999999999999.99')
  assert.equal(facts.cents('99999999999999999.99'), 9999999999999999999n)
  assert.equal(facts.fromCents(facts.cents('0.10') + facts.cents('0.20')), '0.30')
  assert.match(facts.displayMoney('9007199254740993.01', 'INR'), /\.01$/)
})
test('invalid money is rejected instead of rounded or coerced', () => {
  for (const value of ['1.001', '-1', '1e3', 'NaN', '', '100000000000000000', '.5', ' 1']) assert.throws(() => facts.decimal(value))
  assert.throws(() => facts.decimal('0.00', true)); assert.equal(facts.decimal('0'), '0')
})
test('profile payload requires explicit acknowledgement and keeps balance and reserve as strings', () => {
  const form = { homeCurrency: 'INR', currentBalance: '9007199254740993.01', minimumReserve: '0.00', balanceAsOfDate: '2026-10-19', balanceBasis: facts.BASIS }
  assert.throws(() => facts.profilePayload(form, false), /Confirm/)
  assert.deepEqual(facts.profilePayload(form, true), form)
  assert.throws(() => facts.profilePayload({ ...form, balanceBasis: '' }, true), /Confirm/)
})
test('legacy unknown facts and stale inclusion remain unselected', () => {
  const draft = facts.recordDraft(record)
  assert.equal(draft.confirmation, ''); assert.equal(draft.inclusion, ''); assert.equal(draft.settlementDate, '')
  assert.equal(facts.recordDraft({ ...record, includedInOpeningBalance: false }).inclusion, '')
  assert.equal(facts.recordDraft({ ...record, includedInOpeningBalance: false, balanceInclusionCurrent: true }).inclusion, 'false')
  assert.throws(() => facts.recordPayload(draft), /Unknown saved values/)
})
test('record payload requires explicit matching balance inclusion and preserves income classification', () => {
  const draft = { ...facts.recordDraft(), settlementDate: '2026-10-20', currency: 'INR', cashState: 'scheduled', confirmation: 'confirmed', inclusion: 'false' }
  assert.equal(facts.recordPayload(draft).includedInOpeningBalance, false)
  assert.equal(facts.recordPayload({ ...draft, incomeKind: 'salary' }).incomeKind, null)
  assert.throws(() => facts.recordPayload({ ...draft, inclusion: 'true' }), /Settled cash/)
  assert.throws(() => facts.recordPayload({ ...draft, kind: 'INCOME' }), /income/)
  assert.equal(facts.recordPayload({ ...draft, kind: 'INCOME', incomeKind: 'salary' }).incomeKind, 'salary')
})
test('snapshot payload uses decimal strings, dates and conservative default; netting is explicit', () => {
  const input = { itemName: 'Synthetic purchase', amount: '15000.01', requestDate: '2026-10-19', desiredCompletionDate: '2027-01-17', sameDayCashFlowOrdering: '' }
  assert.deepEqual(facts.snapshotPayload(input), { ...input, sameDayCashFlowOrdering: null })
  assert.equal(facts.snapshotPayload({ ...input, sameDayCashFlowOrdering: 'daily_netting_confirmed' }).sameDayCashFlowOrdering, 'daily_netting_confirmed')
  assert.throws(() => facts.snapshotPayload({ ...input, desiredCompletionDate: '2027-01-18' }))
  assert.throws(() => facts.snapshotPayload({ ...input, desiredCompletionDate: '2026-10-18' }))
  assert.equal(facts.horizonDate('2026-02-30'), '')
})
test('coverage distinguishes unknown, invalidated, short and confirmed declarations', () => {
  assert.match(facts.coverageState(null, '2026-10-19'), /Unknown/)
  assert.match(facts.coverageState({ ...profile, expenseCoverageConfirmed: false }, '2026-10-19'), /financial edits/)
  assert.match(facts.coverageState({ ...profile, expectedDebitsCompleteThrough: '2027-01-16' }, '2026-10-19'), /reconfirmation/)
  assert.match(facts.coverageState(profile, '2026-10-19'), /Confirmed through/)
})
test('essential allowance is explicit and older confirmations cannot unlock purchase evaluation', () => {
  const incomplete = { ...profile, weeklyEssentialAllowance: null }
  assert.equal(facts.hasEssentialCoverage(incomplete, '2026-10-19'), false)
  assert.equal(facts.hasEssentialCoverage(profile, '2026-10-19'), true)
  assert.equal(facts.hasEssentialCoverage(profile, '2026-10-20'), false)
  assert.throws(() => facts.coveragePayload('2027-01-17', true, ''), /explicitly enter 0/)
  assert.equal(facts.coveragePayload('2027-01-17', true, '0').weeklyEssentialAllowance, '0')
  assert.equal(facts.coveragePayload('2027-01-17', false, '').weeklyEssentialAllowance, null)
  const markup = renderToStaticMarkup(React.createElement(PurchaseDialog, { ...dialogProps, profile: incomplete }))
  assert.match(markup, /Confirm upcoming expenses/)
  assert.match(markup, /<button[^>]*disabled=""[^>]*>Check affordability/)
})
test('a late or archived date is shown as informational without payment instructions', () => {
  const summary = {
    id: 'synthetic', evaluatedAt: '2026-10-20T10:00:00Z', contractVersion: '1.0', engineVersion: 'structured-v1.1.0',
    purchase: { item_name: 'Equipment', requested_amount: '15000.00', request_date: '2026-10-20', desired_completion_date: '2026-10-25' },
    result: { forecast_end_date: '2027-01-18', warnings: [], limitations: [],
      planner: { choice: 'earliest', payment_date: '2026-10-30', source: 'offline' },
      decision: { currency: 'INR', amount_safe_to_pay: '3000.00', affordability_status: 'affordable_later',
        earliest_date_for_full_payment: '2026-10-30', completes_by_deadline: false, decision_explanation: 'Pay on October 30.' } },
  }
  const late = renderToStaticMarkup(React.createElement(ForecastResult, { summary }))
  assert.match(late, /conditional estimate/); assert.match(late, /2026-10-30/)
  assert.doesNotMatch(late, /Pay on October 30|Recommended payment date/)
  summary.result.decision.completes_by_deadline = true
  const archived = renderToStaticMarkup(React.createElement(ForecastResult, { summary, archived: true }))
  assert.match(archived, /run a new forecast/)
  assert.match(archived, /Original recommended payment date: 2026-10-30/)
})
test('verified planner timing and deferral suppress conflicting payment instructions', () => {
  const decision = { currency: 'INR', amount_safe_to_pay: '5000.00', affordability_status: 'affordable_now',
    earliest_date_for_full_payment: '2026-10-20', completes_by_deadline: true, decision_explanation: 'Pay today.' }
  const base = { evaluatedAt: '2026-10-20T10:00:00Z', purchase: { item_name: 'Synthetic purchase',
    requested_amount: '5000.00', request_date: '2026-10-20', desired_completion_date: '2026-10-25' } }
  for (const [planner, expected] of [
    [{ choice: 'deadline', payment_date: '2026-10-25', source: 'offline' }, /Recommended payment date: 2026-10-25/],
    [{ choice: 'defer', payment_date: null, source: 'llm' }, /Defer this purchase. No payment date is recommended/],
  ]) {
    const warnings = planner.source === 'offline' ? ['ai_plan_unavailable'] : []
    const summary = { ...base, result: { decision, planner, warnings, limitations: [] } }
    const html = renderToStaticMarkup(React.createElement(ForecastResult, { summary }))
    assert.match(html, expected)
    assert.match(html, /Full payment feasible by deadline<\/dt><dd>Yes/)
    if (planner.source === 'offline') assert.match(html, /Rule-based recommendation.*AI fallback/)
    else assert.doesNotMatch(html, /Recommended payment date:/)
    assert.doesNotMatch(html, /Pay today|Met by the forecast plan/)
  }
})
test('ready requires complete saved snapshot, not merely a ready label', () => {
  assert.equal(facts.readinessText({ outcome: 'ready', snapshot: {}, missingInputs: [] }), 'Financial details complete')
  assert.notEqual(facts.readinessText({ outcome: 'ready', snapshot: null, missingInputs: [] }), 'Financial details complete')
  assert.notEqual(facts.readinessText({ outcome: 'inputs_incomplete', snapshot: null, missingInputs: [{ path: 'coverage', reason: 'required' }] }), 'Financial details complete')
  assert.match(facts.issueText({ path: 'records[7].included_in_opening_balance', reason: 'confirm_for_current_balance_observation' }), /latest saved balance/)
})
test('rendered readiness and field-specific failures remain distinct from affordability', () => {
  const ready = renderToStaticMarkup(React.createElement(SnapshotReadiness, { preview: { outcome: 'ready', snapshot: {}, missingInputs: [] } }))
  assert.match(ready, /Financial details complete/); assert.match(ready, /review checks completeness/)
  const incomplete = renderToStaticMarkup(React.createElement(SnapshotReadiness, { preview: { outcome: 'inputs_incomplete', snapshot: null, missingInputs: [{ path: 'records[7].included_in_opening_balance', reason: 'confirm_for_current_balance_observation' }] } }))
  assert.match(incomplete, /Review record #7/); assert.match(incomplete, /latest saved balance/)
  assert.doesNotMatch(incomplete, /Financial details complete/)
  const unsupported = renderToStaticMarkup(React.createElement(SnapshotReadiness, { preview: { outcome: 'unsupported_capability', snapshot: null, missingInputs: [{ path: 'records[7].currency', reason: 'fx_not_supported' }] } }))
  assert.match(unsupported, /Unsupported/); assert.match(unsupported, /do not merely relabel/)
})
test('rendered setup never prechecks acknowledgements, and explains readiness boundary', () => {
  const balance = renderToStaticMarkup(React.createElement(BalanceDialog, { ...dialogProps, profile }))
  const coverage = renderToStaticMarkup(React.createElement(CoverageDialog, { ...dialogProps, profile }))
  assert.doesNotMatch(balance + coverage, /checked=""/)
  assert.match(balance, /Review which records it includes/)
  assert.match(coverage, /Withdraw confirmation/)
})
test('legacy profile defaults are not shown as confirmed balances', () => {
  const html = renderToStaticMarkup(React.createElement(BalanceDialog, { ...dialogProps, profile: { ...profile, financialProfileConfirmed: null } }))
  assert.doesNotMatch(html, /value="50000.00"/)
})
test('record editor conditionally shows income type, preserving unknown facts', () => {
  const props = { ...dialogProps, record, profile }
  const debit = renderToStaticMarkup(React.createElement(RecordEditor, props))
  const credit = renderToStaticMarkup(React.createElement(RecordEditor, { ...props, record: { ...record, kind: 'INCOME' } }))
  assert.doesNotMatch(debit, /Income type/); assert.match(credit, /Income type/)
  assert.match(debit, /Unknown or out of date/); assert.doesNotMatch(debit, /checked=""/)
})
test('account setup explains its blockers and permits a reviewed zero balance or reserve', () => {
  const draft = { ...facts.profileDraft(profile), currentBalance: '0', minimumReserve: '0' }
  assert.match(facts.profileFormIssues(draft, false).join(' '), /reviewed this balance/)
  assert.deepEqual(facts.profileFormIssues(draft, true), [])
  assert.match(facts.profileFormIssues({ ...draft, currentBalance: '1.001', balanceAsOfDate: '9999-10-03' }, true).join(' '), /current balance.*90 days/)
  const html = renderToStaticMarkup(React.createElement(BalanceDialog, {
    ...dialogProps, profile: { ...profile, financialProfileConfirmed: null },
  }))
  assert.match(html, /<button[^>]*disabled=""[^>]*aria-describedby="balance-help"[^>]*>Save account settings/)
  const editor = renderToStaticMarkup(React.createElement(RecordEditor, { ...dialogProps, profile: null }))
  assert.match(editor, /<button[^>]*disabled=""[^>]*aria-describedby="record-help"[^>]*>Save record/)
  assert.match(editor, /Save your balance in Balance/)
})
test('financial form feedback clears for valid drafts and preserves income and coverage requirements', () => {
  const income = { ...facts.recordDraft(), kind: 'INCOME', label: 'Salary', amount: '500.01',
    dueDate: '2026-10-21', settlementDate: '2026-10-21', currency: 'INR', cashState: 'scheduled',
    confirmation: 'confirmed', inclusion: 'false' }
  assert.match(facts.recordFormIssues(income, profile, false).join(' '), /income type/)
  assert.deepEqual(facts.recordFormIssues({ ...income, incomeKind: 'salary' }, profile, false), [])
  assert.match(facts.recordFormIssues({ ...income, amount: '0', inclusion: 'true', currency: 'USD' }, profile, false).join(' '), /positive amount.*account currency.*Choose No/)
  assert.match(facts.coverageFormIssues('2027-01-17', true, '').join(' '), /explicitly enter 0/)
  assert.deepEqual(facts.coverageFormIssues('2027-01-17', true, '0'), [])
  const purchase = { itemName: 'Purchase', amount: '100.50', requestDate: '2026-10-19', desiredCompletionDate: '2027-01-17', sameDayCashFlowOrdering: '' }
  assert.deepEqual(facts.purchaseFormIssues(purchase), [])
  assert.match(facts.purchaseFormIssues({ ...purchase, desiredCompletionDate: '2027-01-18' }).join(' '), /90 days/)
})
test('actual API helper preserves cookies, fresh CSRF and 422 readiness response', async () => {
  const original = globalThis.fetch; const calls = []
  globalThis.fetch = async (path, init) => {
    calls.push({ path, init })
    return new Response(JSON.stringify(path.endsWith('/csrf') ? { token: 'synthetic-test-only' } : { outcome: 'inputs_incomplete', missingInputs: [] }), { status: path.endsWith('/csrf') ? 200 : 422 })
  }
  try {
    const result = await api(`${facts.FACTS}/snapshots`, { method: 'POST', body: JSON.stringify({ amount: '9007199254740993.01' }) }, [422])
    assert.equal(result.outcome, 'inputs_incomplete'); assert.equal(calls[0].path, '/api/auth/csrf')
    assert.equal(calls[1].init.credentials, 'include'); assert.equal(calls[1].init.headers.has('X-XSRF-TOKEN'), true)
    assert.equal(JSON.parse(calls[1].init.body).amount, '9007199254740993.01')
  } finally { globalThis.fetch = original }
})
test('actual API helper exposes structured field errors and keeps genuine 403 distinct', async () => {
  const original = globalThis.fetch
  try {
    globalThis.fetch = async () => new Response(JSON.stringify({ fields: [{ path: 'settlementDate', reason: 'required' }] }), { status: 400 })
    await assert.rejects(api('/test'), error => error instanceof facts.FactsError && error.fields[0].path === 'settlementDate')
    globalThis.fetch = async () => new Response('', { status: 403 })
    await assert.rejects(api('/test'), /403/)
  } finally { globalThis.fetch = original }
})

test('parallel expired requests share one refresh and retry their original requests', async () => {
  const original = globalThis.fetch
  const calls = []
  let active = false
  globalThis.fetch = async (path, init) => {
    calls.push(path)
    if (path === '/api/auth/csrf') return Response.json({ token: 'csrf-fixture' })
    if (path === '/api/auth/refresh') {
      assert.equal(init.method, 'POST')
      assert.equal(init.headers['X-XSRF-TOKEN'], 'csrf-fixture')
      active = true
      return new Response(null, { status: 204 })
    }
    return active ? Response.json({ path })
      : new Response(null, { status: 401, headers: { 'X-BOW-Refresh': 'required' } })
  }
  try {
    const results = await Promise.all([api('/api/profile'), api('/api/records')])
    assert.deepEqual(results, [{ path: '/api/profile' }, { path: '/api/records' }])
    assert.equal(calls.filter(path => path === '/api/auth/refresh').length, 1)
  } finally { globalThis.fetch = original }
})

test('a denied request prompts sign-in only when the session is gone', async () => {
  const original = globalThis.fetch
  const previousWindow = globalThis.window
  let expired = 0
  globalThis.window = new EventTarget()
  window.addEventListener(SESSION_EXPIRED, () => { expired++ })
  try {
    let meStatus = 200
    globalThis.fetch = async path => new Response(null, { status: path === '/api/auth/me' ? meStatus : 403 })
    await assert.rejects(api('/api/v1/engine-decisions'), /403/)
    assert.equal(expired, 0)
    meStatus = 403
    await assert.rejects(api('/api/v1/engine-decisions'), /session expired/)
    assert.equal(expired, 1)
  } finally {
    globalThis.fetch = original
    if (previousWindow === undefined) delete globalThis.window
    else globalThis.window = previousWindow
  }
})
