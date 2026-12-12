// Verifies the static ?demo=1 preview: every tab renders, no API calls are made, and the page throws no errors.
// Usage: npm run build && npx vite preview --port 4173 & node scripts/verify-demo.mjs [http://127.0.0.1:4173]
import { chromium, expect } from '@playwright/test'

const base = process.argv[2] ?? process.env.TLDR_E2E_URL ?? 'http://127.0.0.1:4173'
const browser = await chromium.launch({ channel: 'chrome' })
const failures = []
try {
  for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
    const page = await browser.newPage({ viewport })
    const errors = [], api = []
    page.on('pageerror', (error) => errors.push(String(error)))
    page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()) })
    page.on('request', (request) => { if (new URL(request.url()).pathname.startsWith('/api/')) api.push(request.method() + ' ' + request.url()) })
    await page.goto(`${base}/?demo=1`)
    const nav = page.locator('.workspace-nav')
    await expect(nav).toBeVisible()

    await nav.getByRole('button', { name: 'Notes', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Choose a source', exact: true })).toHaveCount(0)
    await expect(page.locator('.notes-original-fallback').first()).toContainText(/\w{4}/)
    await expect(page.getByRole('button', { name: /Extract/ })).toHaveCount(0)

    await nav.getByRole('button', { name: 'Lessons', exact: true }).click()
    await expect(page.locator('.video-view')).toBeVisible()
    await expect(page.getByRole('button', { name: 'New blank lesson', exact: true })).toBeDisabled()

    await nav.getByRole('button', { name: 'Study tools', exact: true }).click()
    await expect(page.locator('.study-tools')).toBeVisible()

    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    if (overflow > 1) errors.push(`horizontal overflow ${overflow}px at ${viewport.width}px`)
    if (api.length) errors.push('demo made API calls: ' + api.join(', '))
    if (errors.length) failures.push(`${viewport.width}px: ${errors.join(' | ')}`)
    await page.close()
  }
} finally {
  await browser.close()
}
if (failures.length) { console.error('Demo verification failed:\n' + failures.join('\n')); process.exit(1) }
console.log('Demo verification passed: Notes, Lessons and Study tools render at 1440 and 390px with no API calls or page errors.')
