/** Local integration checks against copied authored data; no provider requests. */
import { chromium, expect as baseExpect } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
const expect = baseExpect.configure({ timeout: 30000 })

const artifacts = fileURLToPath(new URL('../../../artifacts/browser-verification/', import.meta.url))
await mkdir(artifacts, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } })
const errors = []
page.on('pageerror', error => errors.push(error.message))
page.on('response', async response => {
  if (!response.url().includes('/api/') || !response.ok() || response.status() === 204) return
  try { JSON.parse(await response.text()) } catch { errors.push(`Invalid JSON response: ${response.url()}`) }
})
const report = { checked_at: new Date().toISOString(), checks: [], page_errors: errors }
const check = text => { report.checks.push(text); process.stdout.write(text + '\n') }
const seek = async value => {
  await page.getByRole('slider', { name: 'Lesson position' }).evaluate((el, value) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, String(value))
    el.dispatchEvent(new Event('input', { bubbles: true }))
    el.dispatchEvent(new Event('change', { bubbles: true }))
  }, value)
  await expect.poll(() => page.locator('.live-player audio').evaluate(el => el.currentTime)).toBeCloseTo(value, 2)
}
try {
  await page.goto('http://127.0.0.1:5174/?reader=1&course=8')
  await expect(page.getByRole('heading', { name: 'Notes and live study' })).toBeVisible()
  await page.locator('.study-selectors select').nth(1).selectOption('9')
  await expect(page.locator('#note-ece-arrival-text .katex')).toHaveCount(1)
  await expect(page.locator('#note-ece-arrival-text')).not.toContainText('{{')
  await expect(page.locator('#note-ece-figure22 image')).toHaveAttribute('href', /12-22/)
  const bound = page.locator('#note-ece-setup-text .bound-visual')
  await expect(bound).toBeVisible()
  await bound.getByRole('textbox', { name: 'Valid from (ns)', exact: true }).fill('8.5')
  await expect(bound.locator('[data-object-id="margins"]')).toContainText('-0.5 ns')
  await bound.getByRole('button', { name: 'Restore example', exact: true }).click()
  await expect(bound.getByRole('textbox', { name: 'Valid from (ns)', exact: true })).toHaveValue('6')
  await bound.getByRole('button', { name: 'Go to explanation', exact: true }).click()
  await expect.poll(() => page.locator('.live-player audio').evaluate(el => el.currentTime)).toBeCloseTo(0, 2)
  await page.getByRole('tab', { name: 'Notes', exact: true }).click()
  await page.screenshot({ path: resolve(artifacts, 'notes.png') })
  check('Original images and canonical inline equations render in Notes.')
  check('Notes model controls share the evaluator, restore their inputs, and navigate only through an explicit source binding.')
  await page.getByRole('tab', { name: /Live lesson/ }).click()
  await expect(page.locator('.live-player')).toBeVisible()
  await expect.poll(() => page.locator('.live-player audio').evaluate(el => el.readyState)).toBeGreaterThan(0)
  await seek(0.15)
  await page.getByRole('button', { name: 'Explore values', exact: true }).click()
  await expect(page.locator('.exploration-panel')).toBeVisible()
  const canonical = await page.locator('.live-player audio').evaluate(el => el.currentTime)
  await page.getByRole('textbox', { name: 'Valid from (ns)', exact: true }).fill('8.001')
  await page.keyboard.press('Tab')
  await expect(page.locator('.live-player [data-object-id="margins"]').first()).toContainText('-0.001 ns')
  await expect(page.locator('.live-player [data-object-id="status"]').first()).toContainText('violation')
  const after = await page.locator('.live-player audio').evaluate(el => el.currentTime)
  if (after !== canonical) throw new Error('Exploration moved canonical playback time.')
  await page.getByRole('textbox', { name: 'Clock edge (ns)', exact: true }).fill('1')
  await page.keyboard.press('Tab')
  await expect(page.locator('.field-error').first()).toBeVisible()
  check('Transition exploration preserves exact canonical time; one-picosecond failure and invalid input checked.')
  await page.screenshot({ path: resolve(artifacts, 'exploration.png') })
  await page.getByRole('button', { name: 'Play narration', exact: true }).click()
  await expect(page.locator('.exploration-panel')).toHaveCount(0)
  await expect(page.locator('.live-player [data-object-id="margins"]').first()).toContainText('Setup margin 2 ns')
  await page.getByRole('button', { name: 'Pause narration', exact: true }).click()
  await seek(66)
  await expect(page.locator('.live-player [data-object-id="status"]').first()).toContainText('violation')
  await page.getByRole('button', { name: 'Explore values', exact: true }).click()
  await seek(30)
  await expect(page.locator('.exploration-panel')).toHaveCount(0)
  await expect(page.locator('.live-player [data-object-id="status"]').first()).toContainText('PASS')
  check('Resume restores canonical values before play; arbitrary seeks reconstruct both scenes and discard exploration.')
  await page.getByRole('combobox', { name: 'Narration speed' }).selectOption('2')
  await expect.poll(() => page.locator('.live-player audio').evaluate(el => el.playbackRate)).toBe(2)
  await page.getByRole('combobox', { name: 'Narration speed' }).selectOption('1')
  await page.setViewportSize({ width: 1280, height: 800 })
  await page.screenshot({ path: resolve(artifacts, 'player-1280.png') })
  await seek(0)
  await page.evaluate(() => {
    window.__liveSamples = []
    window.__liveTimer = setInterval(() => {
      const stage = document.querySelector('.live-player'), audio = stage?.querySelector('audio')
      if (audio && !audio.paused) window.__liveSamples.push(Math.abs(audio.currentTime - Number(stage.dataset.visualTime)))
    }, 20)
  })
  await page.getByRole('button', { name: 'Play narration', exact: true }).click()
  check('Started full uninterrupted 1× playback with provider disabled; sampling foreground clock discrepancy.')
  await expect(page.getByRole('button', { name: 'Replay narration', exact: true })).toBeVisible({ timeout: 125000 })
  const samples = await page.evaluate(() => { clearInterval(window.__liveTimer); return window.__liveSamples })
  samples.sort((a,b) => a-b)
  report.clock_discrepancy = { samples: samples.length, max_ms: 1000 * samples.at(-1), p95_ms: 1000 * samples[Math.floor(samples.length * .95)], measurement: 'audio.currentTime versus committed evaluator timestamp; headless foreground Chrome, 1x playback' }
  if (!samples.length || report.clock_discrepancy.max_ms > 100) throw new Error('Foreground timestamp discrepancy exceeded 100ms: ' + JSON.stringify(report.clock_discrepancy))
  check('Complete watch-only narration reached end without questions; measured timestamp discrepancy <=100ms.')
  await page.getByRole('button', { name: 'Replay narration', exact: true }).click()
  await expect.poll(() => page.locator('.live-player audio').evaluate(el => el.currentTime)).toBeLessThan(3)
  await page.getByRole('button', { name: 'Pause narration', exact: true }).click()
  check('Replay restarts from zero.')
  if (errors.length) throw new Error(errors.join('\n'))
  report.passed = true
} catch (error) {
  report.passed = false
  report.error = String(error)
  await page.screenshot({ path: resolve(artifacts, 'failure.png') }).catch(() => {})
  process.exitCode = 1
} finally {
  await writeFile(resolve(artifacts, 'results.json'), JSON.stringify(report, null, 2))
  process.stdout.write(JSON.stringify(report, null, 2) + '\n')
  await browser.close()
}
