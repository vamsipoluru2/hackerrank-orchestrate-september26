import assert from 'node:assert/strict'
import { test } from 'node:test'
import { chromium } from 'playwright-core'
import { preview } from 'vite'

function deferred() {
  let resolve
  const promise = new Promise(done => { resolve = done })
  return { promise, resolve }
}

test('landing demo and authentication entry points', async t => {
  const server = await preview({ preview: { host: '127.0.0.1', port: 0 } })
  t.after(() => server.close())
  const origin = 'http://127.0.0.1:' + server.httpServer.address().port
  const channel = process.env.BROWSER_CHANNEL || (process.platform === 'win32' ? 'msedge' : 'chrome')
  const browser = await chromium.launch({ channel })
  t.after(() => browser.close())
  for (const fallback of [false, true]) {
    await t.test(fallback ? 'mobile WebGL fallback and sign-in' : 'desktop Three.js and registration', async () => {
      const page = await browser.newPage({ viewport: fallback ? { width: 390, height: 844 } : { width: 1280, height: 800 } })
      try {
        // Provide only the signed-out state. Java integration tests exercise authentication.
        await page.route('**/api/auth/me', route => route.fulfill({ status: 403 }))
        await page.route('**/api/auth/options', route => route.fulfill({ json: { googleEnabled: false, emailCodesEnabled: false } }))
        if (fallback) {
          await page.addInitScript(() => {
            const getContext = HTMLCanvasElement.prototype.getContext
            HTMLCanvasElement.prototype.getContext = function (type, ...args) {
              return type.includes('webgl') ? null : getContext.call(this, type, ...args)
            }
          })
        }
        await page.goto(origin)
        if (fallback) {
          await page.locator('.plot-bars').waitFor()
          assert.equal(await page.locator('.plot-bars i').count(), 7)
        } else {
          await page.locator('canvas[data-engine^="three.js"]').waitFor()
        }
        const summary = page.locator('.demo-summary')
        assert.match(await summary.innerText(), /\$140/)
        assert.match(await summary.innerText(), /Falls below reserve/)
        await page.getByRole('button', { name: 'Wait for payday' }).click()
        assert.match(await summary.innerText(), /\$540/)
        assert.match(await summary.innerText(), /Reserve stays intact/)
        await page.getByRole('slider', { name: 'Explore the timeline' }).press('End')
        await page.getByRole('slider', { name: 'Purchase price' }).press('End')
        assert.match(await summary.innerText(), /\$130/)
        assert.match(await summary.innerText(), /Falls below reserve/)
        await page.getByRole('button', { name: fallback ? 'Sign in' : 'Start planning', exact: true }).first().click()
        const password = page.locator('input[type="password"]')
        await password.waitFor()
        assert.equal(await password.getAttribute('autocomplete'), fallback ? 'current-password' : 'new-password')
      } finally {
        await page.close()
      }
    })
  }
  await t.test('slow auth options and password login keep the password form visible', { timeout: 15000 }, async () => {
    const page = await browser.newPage()
    const options = deferred()
    const login = deferred()
    try {
      await page.route('**/api/auth/me', route => route.fulfill({ status: 403 }))
      await page.route('**/api/auth/options', async route => {
        await options.promise
        await route.fulfill({ json: { googleEnabled: false, otpPending: false, emailCodesEnabled: false } })
      })
      await page.route('**/api/auth/csrf', route => route.fulfill({ json: { token: 'preview-test' } }))
      await page.route('**/api/auth/login', async route => {
        await login.promise
        await route.fulfill({ status: 401, json: { message: 'Incorrect password.' } })
      })
      await page.goto(origin)
      await page.getByRole('button', { name: 'Sign in', exact: true }).first().click()
      await page.getByLabel('Email address').fill('demo@example.invalid')
      await page.locator('input[type="password"]').fill('Synthetic-password')
      const loginStarted = page.waitForRequest('**/api/auth/login')
      await page.getByRole('button', { name: 'Log in', exact: true }).click()
      await loginStarted
      await page.getByRole('button', { name: 'Please wait…', exact: true }).waitFor()
      assert.equal(await page.getByLabel('Email login code').count(), 0)
      login.resolve()
      await page.getByRole('alert').getByText('Incorrect password.').waitFor()
      options.resolve()
      await page.getByRole('heading', { name: 'Welcome back' }).waitFor()
    } finally {
      login.resolve()
      options.resolve()
      await page.close()
    }
  })
})
