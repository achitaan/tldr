import { chromium, expect as baseExpect } from '@playwright/test'
import { writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
const expect = baseExpect.configure({ timeout: 30000 })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } })
const report = { checks: [], errors: [] }
page.on('pageerror', error => report.errors.push(error.message))
try {
  const status = await (await page.request.get('http://127.0.0.1:8766/api/status/')).json()
  if (status.generation_enabled) throw new Error('This test requires provider-disabled local mode.')
  await page.goto('http://127.0.0.1:5174/?reader=1&course=8')
  await expect(page.getByRole('heading', { name: 'Notes and live study' })).toBeVisible()
  await page.locator('.study-selectors select').nth(1).selectOption('9')
  await page.getByRole('tab', { name: /Live lesson/ }).click()
  await page.getByRole('button', { name: 'Explore values', exact: true }).click()
  await page.getByRole('textbox', { name: 'Valid from (ns)', exact: true }).fill('8.5')
  const canonicalTime = await page.locator('.live-player audio').evaluate(el => el.currentTime)
  await page.getByRole('button', { name: 'Attach moment to tutor', exact: true }).click()
  await page.getByRole('textbox', { name: 'Question', exact: true }).fill('Local verification: explain the changed setup margin using this displayed state.')
  const responsePromise = page.waitForResponse(response => response.url().includes('/messages/') && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Save question', exact: true }).click()
  const response = await responsePromise
  const sent = response.request().postDataJSON()
  const received = await response.json()
  if (response.status() >= 400) throw new Error(JSON.stringify(received))
  if (sent.context.version !== 1 || sent.context.overrides.valid_from_ps !== 8500 || sent.context.time_seconds !== canonicalTime) throw new Error('Attached tutor state does not match displayed exploration.')
  report.context = sent.context
  report.saved_job = { id: received.job.id, status: received.job.status }
  report.checks.push('Actual exploratory overrides and canonical paused time pass server validation and are saved locally while provider access is disabled.')
  await page.getByRole('button', { name: 'Full screen', exact: true }).click()
  await expect.poll(() => page.evaluate(() => Boolean(document.fullscreenElement))).toBe(true)
  await page.evaluate(() => document.exitFullscreen())
  report.checks.push('Fullscreen entered and exited through the player control.')
  const audioUrl = await page.locator('.live-player audio').getAttribute('src')
  await page.route('**' + audioUrl, route => route.abort())
  await page.locator('.live-player audio').evaluate(el => el.load())
  await expect(page.locator('.media-status.error')).toBeVisible()
  await page.unroute('**' + audioUrl)
  await page.getByRole('button', { name: 'Retry audio', exact: true }).click()
  await expect(page.locator('.media-status')).toHaveCount(0)
  report.checks.push('Unavailable narration shows an error; Retry audio recovers when the asset returns.')
  if (report.errors.length) throw new Error(report.errors.join('\n'))
  report.passed = true
} catch (error) { report.passed = false; report.error = String(error); process.exitCode = 1 }
finally {
  await writeFile(fileURLToPath(new URL('../../../artifacts/tutor-verification.json', import.meta.url)), JSON.stringify(report, null, 2))
  process.stdout.write(JSON.stringify(report, null, 2) + '\n')
  await browser.close()
}
