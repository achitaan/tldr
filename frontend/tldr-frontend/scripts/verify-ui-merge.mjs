import { chromium, expect as baseExpect } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const expect = baseExpect.configure({ timeout: 20000 })
const output = fileURLToPath(new URL('../../../artifacts/ui-merge-verification/', import.meta.url))
await mkdir(output, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } })
const report = { checks: [], errors: [] }
page.on('pageerror', error => report.errors.push(error.message))
const section = name => page.locator('.workspace-nav').getByRole('button', { name, exact: true })
try {
  await page.goto('http://127.0.0.1:5174/?reader=1&course=8')
  await expect(page.getByRole('heading', { name: 'Notes and live study' })).toBeVisible()
  await expect(section('Study reader')).toHaveAttribute('aria-current', 'page')
  await page.locator('.study-selectors select').nth(1).selectOption('9')
  await page.getByRole('tab', { name: /Live lesson/ }).click()
  const audio = page.locator('.live-player audio')
  await expect(audio).toHaveAttribute('src', /narration.wav/)
  await page.getByRole('button', { name: 'Play narration', exact: true }).click()
  await expect.poll(() => audio.evaluate(element => element.paused)).toBe(false)
  await section('Notes').click()
  await expect.poll(() => audio.evaluate(element => element.paused)).toBe(true)
  const paused = await audio.evaluate(element => element.currentTime)
  await section('Study reader').click()
  await expect(page.getByRole('tab', { name: /Live lesson/ })).toHaveAttribute('aria-selected', 'true')
  await expect.poll(() => audio.evaluate(element => element.currentTime)).toBeCloseTo(paused, 2)
  report.checks.push('Reader URL is retained; switching workspaces pauses hidden narration and preserves its position and inner tab.')

  await page.getByRole('button', { name: 'Attach moment to tutor', exact: true }).click()
  await page.getByRole('button', { name: 'New chat', exact: true }).click()
  await page.getByRole('textbox', { name: 'Question', exact: true }).fill('Unsent merge verification draft')
  await section('Video').click()
  await expect(page.locator('.lesson-pick')).not.toContainText(['ECE224 — setup and hold, one complete example'])
  await section('Notes').click()
  await page.getByRole('button', { name: 'Hide study sidebar', exact: true }).click()
  await expect(page.locator('#study-sidebar')).toBeHidden()
  await page.getByRole('button', { name: 'Show study sidebar', exact: true }).click()
  await expect(page.getByRole('textbox', { name: 'Question', exact: true })).toHaveValue('Unsent merge verification draft')
  await page.getByRole('button', { name: '← Back to chats', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Chats', exact: true })).toBeVisible()
  await section('Study reader').click()
  await page.getByRole('button', { name: 'Attach moment to tutor', exact: true }).click()
  await expect(page.getByRole('textbox', { name: 'Question', exact: true })).toHaveValue('Unsent merge verification draft')
  report.checks.push('Persistent chat draft, back navigation, sidebar toggles and live attachments coexist; live lessons stay out of legacy Video.')

  for (const width of [1600, 1024, 390]) {
    await page.setViewportSize({ width, height: 1000 })
    if (width < 900) await page.getByRole('button', { name: 'Close course sidebar', exact: true }).click()
    await page.screenshot({ path: `${output}/${width}-light.png`, fullPage: true })
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
    if (overflow > 2) throw new Error(`Horizontal page overflow at ${width}px: ${overflow}px`)
  }
  await page.getByRole('button', { name: 'Dark', exact: true }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.screenshot({ path: `${output}/390-dark.png`, fullPage: true })
  report.checks.push('Reader renders at desktop, intermediate and mobile widths without horizontal page overflow; theme control changes the global theme.')

  await page.setViewportSize({ width: 1600, height: 1000 })
  const expand = page.getByRole('button', { name: 'Expand course sidebar', exact: true })
  if (await expand.isVisible()) await expand.click()
  const courses = await (await page.request.get('http://127.0.0.1:8766/api/courses/')).json()
  const calculus = courses.find(course => course.id === 9)
  await page.locator('.outline-course-button').filter({ hasText: calculus.name }).click()
  await expect(page.locator('.topbar-left strong')).toHaveText(calculus.name)
  await page.getByRole('button', { name: 'Tutor', exact: true }).click()
  await page.getByRole('button', { name: 'New chat', exact: true }).click()
  await expect(page.getByRole('textbox', { name: 'Question', exact: true })).toBeEmpty()
  report.checks.push('Course outline switches courses and resets tutor state to the selected course.')
  if (report.errors.length) throw new Error(report.errors.join('\n'))
  report.passed = true
} catch (error) {
  report.passed = false
  report.error = String(error)
  process.exitCode = 1
} finally {
  await writeFile(`${output}/results.json`, JSON.stringify(report, null, 2))
  process.stdout.write(JSON.stringify(report, null, 2) + '\n')
  await browser.close()
}
