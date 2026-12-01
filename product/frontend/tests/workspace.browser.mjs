import assert from 'node:assert/strict'
import { randomBytes } from 'node:crypto'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { test } from 'node:test'
import { chromium } from 'playwright-core'

const origin = process.env.BOW_WORKSPACE_URL
const facts = '/api/v1/financial-facts'
const decisions = '/api/v1/engine-decisions'
const date = '2026-11-30'
const due = '2026-12-05'
const basis = 'settled_cash_excluding_unsettled_debits'
const screenshotDir = process.env.BOW_WORKSPACE_SCREENSHOTS

async function signup(page) {
  const email = 'workspace-' + randomBytes(8).toString('hex') + '@example.invalid'
  const password = 'Synthetic!' + randomBytes(16).toString('base64url')
  await page.goto(origin)
  const signOut = page.locator('button[title="Sign out"]:visible')
  await page.getByRole('button', { name: 'Start planning', exact: true }).first().or(signOut).first().waitFor()
  if (await signOut.count()) await signOut.click()
  await page.getByRole('button', { name: 'Start planning', exact: true }).first().click()
  await page.getByLabel('Your name').fill('Workspace Test')
  await page.getByLabel('Email address').fill(email)
  await page.locator('input[autocomplete="new-password"]').fill(password)
  await page.getByRole('button', { name: 'Create account', exact: true }).click()
  await page.getByRole('heading', { name: 'Welcome back' }).waitFor()
  await page.getByLabel('Email address').fill(email)
  await page.locator('input[autocomplete="current-password"]').fill(password)
  await page.locator('form').getByRole('button', { name: 'Log in', exact: true }).click()
  await page.getByRole('heading', { name: 'Good to see you, Workspace.' }).waitFor()
}

async function write(page, method, path, data, expected) {
  const csrf = await page.request.get(origin + '/api/auth/csrf')
  assert.equal(csrf.status(), 200)
  const reply = await page.request.fetch(origin + path, { method, data, headers: { 'X-XSRF-TOKEN': (await csrf.json()).token } })
  assert.equal(reply.status(), expected, method + ' ' + path)
  return reply
}

async function observed(page, method, path, action, expected) {
  const [reply] = await Promise.all([
    page.waitForResponse(r => r.request().method() === method && new URL(r.url()).pathname === path),
    action(),
  ])
  assert.equal(reply.status(), expected, method + ' ' + path)
  return reply
}

function entry(index, kind) {
  const label = index === 25 ? 'Synthetic last-page income' : 'Synthetic ledger item ' + index
  return { record: { kind, label, amount: '10.00', dueDate: due, status: 'UPCOMING', flexible: false, protectedExpense: kind !== 'INCOME' },
    facts: { settlementDate: due, currency: 'INR', cashState: 'scheduled', confirmation: 'confirmed',
      includedInOpeningBalance: false, ...(kind === 'INCOME' ? { incomeKind: 'salary' } : {}) } }
}

test('consumer workspace uses real Docker services and owner-scoped pages', { skip: !origin, timeout: 240000 }, async () => {
  const cdp = process.env.BOW_WORKSPACE_CDP
  const browser = cdp ? await chromium.connectOverCDP(cdp)
    : await chromium.launch({ channel: process.env.BROWSER_CHANNEL || 'msedge', headless: process.env.BOW_HEADED !== 'true' })
  const context = cdp ? browser.contexts()[0] : await browser.newContext()
  const page = cdp ? context.pages().find(tab => tab.url().startsWith(origin)) ?? await context.newPage() : await context.newPage()
  await page.setViewportSize({ width: 1490, height: 1040 })
  await page.bringToFront()
  page.setDefaultTimeout(18000)
  if (screenshotDir) mkdirSync(screenshotDir, { recursive: true })
  const shot = async (name, locator = page.locator('main')) => {
    if (screenshotDir) await locator.screenshot({ path: resolve(screenshotDir, name + '.png'), animations: 'disabled' })
  }
  const tiles = page.locator('.action-tiles')
  const dialog = page.getByRole('dialog')
  const coverageTile = tiles.getByRole('button', { name: /Expense coverage/ })
  const balanceTile = tiles.getByRole('button', { name: /Balance & reserve/ })
  const purchaseTile = tiles.getByRole('button', { name: /Can I buy this/ })
  const pagers = () => page.getByRole('navigation', { name: 'Pagination' })
  const openCoverage = () => coverageTile.click()
  async function confirmCoverage(takeScreenshot = false) {
    await openCoverage()
    await dialog.getByLabel('Expenses complete through').fill('2027-02-28')
    await dialog.getByRole('textbox', { name: /Weekly allowance/ }).fill('0')
    await dialog.getByRole('checkbox').check()
    if (takeScreenshot) await shot('03-expense-coverage', dialog)
    await observed(page, 'PUT', facts + '/coverage', () => dialog.getByRole('button', { name: 'Confirm expenses' }).click(), 200)
    await dialog.waitFor({ state: 'hidden' })
    await coverageTile.getByText('Confirmed', { exact: true }).waitFor()
  }

  async function checkPurchase(item, goal, takeScreenshot = false) {
    await purchaseTile.click()
    assert.equal(await dialog.getByRole('button', { name: 'Check affordability' }).isDisabled(), true)
    await dialog.getByLabel('Item name').fill(item)
    await dialog.getByLabel('Purchase amount').fill('3000')
    await dialog.getByLabel('Completion deadline').fill('2026-12-25')
    await dialog.getByLabel('Purchase preference').selectOption(goal)
    if (takeScreenshot) await shot('04-purchase', dialog)
    const review = await observed(page, 'POST', facts + '/snapshots', () =>
      dialog.getByRole('button', { name: 'Review purchase details' }).click(), 200)
    const prepared = await review.json()
    assert.equal(prepared.outcome, 'ready')
    assert.equal(prepared.snapshot.purchase.request_date, date)
    assert.equal(prepared.snapshot.purchase.planning_goal, goal)
    await dialog.getByText('Financial details complete').waitFor()
    const checked = await observed(page, 'POST', decisions, () =>
      dialog.getByRole('button', { name: 'Check affordability' }).click(), 201)
    await dialog.waitFor({ state: 'hidden' })
    const detail = (await checked.json()).decision
    await page.getByRole('heading', { name: item, exact: true }).waitFor()
    return detail
  }

  try {
    await signup(page)
    assert.equal(await tiles.locator('.action-tile').count(), 5)
    await page.getByText('No purchase assessments yet', { exact: true }).waitFor()
    await shot('01-home')
    await balanceTile.click()
    assert.equal(await dialog.getByLabel('Current balance').evaluate(el => el === document.activeElement), true)
    await page.keyboard.press('Tab')
    assert.equal(await dialog.evaluate(el => el.contains(document.activeElement)), true)
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })
    assert.equal(await balanceTile.evaluate(el => el === document.activeElement), true)
    await balanceTile.click()
    await dialog.getByLabel('Current balance').fill('99')
    await dialog.getByRole('button', { name: 'Cancel', exact: true }).click()
    await dialog.getByRole('button', { name: 'Discard changes' }).click()
    await dialog.waitFor({ state: 'hidden' })
    await balanceTile.click()
    assert.equal(await dialog.getByLabel('Current balance').inputValue(), '')
    await dialog.getByRole('combobox', { name: 'Currency', exact: true }).selectOption('INR')
    await dialog.getByLabel('Current balance').fill('52000')
    await dialog.getByLabel('Protected reserve').fill('12000')
    await dialog.getByLabel('Last balance update').fill(date)
    await dialog.getByLabel('What does this balance represent?').selectOption(basis)
    await dialog.getByRole('checkbox').check()
    await shot('02-balance-reserve', dialog)
    await observed(page, 'PUT', facts + '/profile', () => dialog.getByRole('button', { name: 'Save account settings' }).click(), 200)
    await page.getByText('INR 52,000.00', { exact: true }).waitFor()
    await confirmCoverage(true)
    await openCoverage()
    await observed(page, 'PUT', facts + '/coverage', () => dialog.getByRole('button', { name: 'Withdraw confirmation' }).click(), 200)
    await tiles.getByRole('button', { name: /Expense coverage.*Needs review/i }).waitFor()

    await tiles.getByRole('link', { name: /Financial records/ }).click()
    await page.waitForURL('**/records')
    await page.getByRole('button', { name: 'Add record' }).click()
    await dialog.getByLabel('Description').fill('Synthetic UI invoice')
    await dialog.getByLabel('Amount', { exact: true }).fill('100')
    await dialog.getByRole('combobox', { name: 'Currency', exact: true }).selectOption('INR')
    await dialog.getByLabel('Due date').fill(due)
    await dialog.getByLabel('Settlement date').fill(due)
    await dialog.getByRole('combobox', { name: 'Cash state', exact: true }).selectOption('scheduled')
    await dialog.getByRole('combobox', { name: 'Confirmation', exact: true }).selectOption('confirmed')
    await dialog.getByLabel('Included in the latest balance?').selectOption('false')
    await dialog.getByText('Advanced details', { exact: true }).click()
    await dialog.getByRole('checkbox', { name: 'Protected expense' }).check()
    await shot('05-add-record', dialog)
    const created = (await (await observed(page, 'POST', facts + '/records', () => dialog.getByRole('button', { name: 'Save record' }).click(), 201)).json())
    await page.getByRole('button', { name: 'View or edit Synthetic UI invoice' }).click()
    assert.equal(await dialog.getByLabel('Amount', { exact: true }).inputValue(), '100.00')
    await dialog.getByLabel('Description').fill('Synthetic edited invoice')
    await shot('06-edit-record', dialog)
    const updated = await observed(page, 'PUT', facts + '/records/' + created.id + '/entry', () => dialog.getByRole('button', { name: 'Save record' }).click(), 200)
    assert.equal((await updated.json()).protectedExpense, true)
    await page.getByRole('button', { name: 'Delete Synthetic edited invoice' }).click()
    await dialog.getByRole('button', { name: 'Cancel', exact: true }).click()
    await page.getByRole('heading', { name: 'Synthetic edited invoice' }).waitFor()
    await page.getByRole('button', { name: 'Delete Synthetic edited invoice' }).click()
    await shot('07-delete-confirmation', dialog)
    await observed(page, 'DELETE', '/api/records/' + created.id, () => dialog.getByRole('button', { name: 'Delete record', exact: true }).click(), 200)
    await page.getByText('No financial records yet', { exact: true }).waitFor()
    let tailId
    for (let i = 1; i <= 25; i++) {
      const reply = await write(page, 'POST', facts + '/records', entry(i, i % 5 === 0 ? 'INCOME' : 'BILL'), 201)
      tailId = (await reply.json()).id
    }
    await page.reload()
    await page.getByText('Showing 1–12 of 25', { exact: true }).waitFor()
    assert.equal(await page.locator('.record-tile').count(), 12)
    const columns = await page.locator('.record-tiles').evaluate(el => getComputedStyle(el).gridTemplateColumns.split(' ').length)
    assert.equal(columns, 4)
    await shot('08-records-four-columns')
    await pagers().getByRole('button', { name: 'Page 3' }).click()
    await page.getByText('Showing 25–25 of 25', { exact: true }).waitFor()
    await page.getByRole('heading', { name: 'Synthetic last-page income' }).waitFor()
    await shot('09-record-pagination')
    await pagers().getByRole('button', { name: 'Page 1' }).click()
    await page.getByText('Showing 1–12 of 25', { exact: true }).waitFor()
    await page.getByLabel('Search records').fill('last-page')
    await page.getByText('Showing 1–1 of 1', { exact: true }).waitFor()
    await page.getByRole('combobox', { name: /^Type/ }).selectOption('BILL')
    await page.getByText('No matching records', { exact: true }).waitFor()
    await page.getByRole('combobox', { name: /^Type/ }).selectOption('INCOME')
    await page.getByRole('combobox', { name: /^Status/ }).selectOption('UPCOMING')
    await page.getByRole('heading', { name: 'Synthetic last-page income' }).waitFor()
    await page.getByRole('combobox', { name: /^Status/ }).selectOption('SETTLED')
    await page.getByText('No matching records', { exact: true }).waitFor()
    await page.getByLabel('Search records').fill('')
    await page.getByRole('combobox', { name: /^Type/ }).selectOption('')
    await page.getByRole('combobox', { name: /^Status/ }).selectOption('')
    await page.getByLabel('Sort by').selectOption('newest')
    await page.getByText('Showing 1–12 of 25', { exact: true }).waitFor()
    await page.locator('.record-tile h2').first().filter({ hasText: 'Synthetic last-page income' }).waitFor()
    const totals = page.getByRole('region', { name: 'Record totals' })
    await totals.getByText('INR 50.00', { exact: true }).waitFor()
    await totals.getByText('INR 200.00', { exact: true }).waitFor()
    await page.locator('main').getByRole('link', { name: 'Dashboard', exact: true }).click()
    await tiles.getByRole('button', { name: /Expense coverage.*Needs review/i }).waitFor()
    await confirmCoverage()

    const earliest = await checkPurchase('Synthetic verified purchase', 'earliest', true)
    assert.equal(earliest.summary.result.planner.choice, 'earliest')
    await page.getByText(/Pay .* on the balance date/).waitFor()
    if (process.env.BOW_WORKSPACE_REQUIRE_LIVE === 'true') {
      assert.equal(earliest.summary.result.planner.source, 'llm')
      await page.getByText('AI-assisted recommendation', { exact: true }).waitFor()
    }
    await shot('10-latest-assessment')
    const flex = await checkPurchase('Synthetic flexible purchase', 'flexibility')
    assert.equal(flex.summary.result.planner.choice, 'deadline')
    if (flex.summary.result.warnings.includes('ai_plan_unavailable')) {
      await page.getByText('Rule-based recommendation', { exact: true }).waitFor()
      await page.getByText(/AI fallback/).waitFor()
      await shot('11-ai-fallback')
    }

    for (let i = 1; i <= 19; i++) {
      await write(page, 'POST', decisions, { itemName: 'Synthetic batch ' + i,
        amount: '999999.00', requestDate: date, desiredCompletionDate: '2026-12-25', planningGoal: 'earliest' }, 201)
    }
    await tiles.getByRole('link', { name: /Forecast history/ }).click()
    await page.waitForURL('**/forecasts')
    await page.getByText('Showing 1–10 of 21', { exact: true }).waitFor()
    await shot('12-forecast-history')
    await pagers().getByRole('button', { name: 'Next' }).click()
    await page.getByText('Showing 11–20 of 21', { exact: true }).waitFor()
    await shot('13-forecast-pagination')
    await pagers().getByRole('button', { name: 'Next' }).click()
    await page.getByText('Showing 21–21 of 21', { exact: true }).waitFor()
    await page.getByLabel('Search assessments').fill('verified purchase')
    await page.getByLabel('Affordability').selectOption('affordable_now')
    await page.getByText('Showing 1–1 of 1', { exact: true }).waitFor()
    await page.getByRole('link', { name: 'View assessment for Synthetic verified purchase' }).click()
    await page.waitForURL('**/forecasts/' + earliest.summary.id)
    await page.getByText('Original recommended payment date:', { exact: false }).waitFor()
    await page.getByRole('heading', { name: 'Financial information used' }).waitFor()
    await page.getByText('INR 52,000.00', { exact: true }).waitFor()
    await shot('14-historical-assessment')

    const other = await browser.newContext()
    try {
      const outsider = await other.newPage()
      await signup(outsider)
      const outside = await outsider.request.get(origin + facts + '/records/page')
      assert.equal((await outside.json()).totalElements, 0)
      assert.equal((await outsider.request.get(origin + facts + '/records/' + tailId)).status(), 404)
      assert.equal((await outsider.request.get(origin + decisions + '/' + earliest.summary.id)).status(), 404)
      assert.equal((await (await outsider.request.get(origin + decisions + '/page')).json()).totalElements, 0)
    } finally { await other.close() }

    let failOnce = true
    const routeKey = '**/api/v1/financial-facts/records/page?*'
    await page.route(routeKey, route => {
      if (!failOnce) return route.continue()
      failOnce = false
      return route.fulfill({ status: 503, json: { message: 'Synthetic list outage' } })
    })
    await page.goto(origin + '/records')
    await page.getByRole('alert').filter({ hasText: 'Synthetic list outage' }).waitFor()
    await page.getByRole('button', { name: 'Try again' }).click()
    await page.getByText('Showing 1–12 of 25', { exact: true }).waitFor()
    await page.unroute(routeKey)
    await page.setViewportSize({ width: 390, height: 844 })
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
    await shot('15-mobile-records')
    await page.goto(origin)
    await tiles.waitFor()
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
    await shot('16-mobile-dashboard')
    await page.setViewportSize({ width: 1490, height: 1040 })
    await page.bringToFront()
    console.log('Verified dialogs, 25 records, 21 saved forecasts, user isolation and mobile. Planner sources ' + earliest.summary.result.planner.source + ' / ' + flex.summary.result.planner.source)
  } finally {
    await browser.close()
  }
})
