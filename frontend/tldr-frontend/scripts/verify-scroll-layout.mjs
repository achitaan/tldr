import { chromium, expect } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'

const output = new URL('../../../artifacts/scroll-layout/', import.meta.url)
await mkdir(output, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const report = []
try {
  for (const width of [1600, 1024, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 800 } })
    await page.goto('http://127.0.0.1:5174/?reader=1&course=8')
    await expect(page.getByRole('heading', { name: 'Notes and live study' })).toBeVisible()
    const drawerClose = page.getByRole('button', { name: 'Close course sidebar', exact: true })
    if (width < 900 && await drawerClose.isVisible()) await drawerClose.click()
    if (width < 900) {
      await page.getByRole('button', { name: 'Expand course sidebar', exact: true }).click()
      await expect(page.getByRole('dialog', { name: /Course/ })).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(page.getByRole('button', { name: 'Expand course sidebar', exact: true })).toBeFocused()
    } else {
      const outline = page.locator('.shared-course-sidebar')
      await outline.hover()
      await page.mouse.wheel(0, 1900)
      await expect.poll(() => outline.evaluate(e => e.scrollTop)).toBeGreaterThan(0)
      await outline.evaluate(e => { e.scrollTop = 0 })
    }
    const assertOwners = async () => {
      const state = await page.evaluate(() => ({
        document: [document.documentElement.scrollWidth, document.documentElement.scrollHeight],
        owners: [...document.querySelectorAll('.app-shell *')].filter(e => e.getClientRects().length && /auto|scroll/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 2).map(e => e.className),
      }))
      expect(state.document[0]).toBeLessThanOrEqual(width + 1)
      expect(state.document[1]).toBeLessThanOrEqual(801)
      for (const owner of state.owners) expect(owner).toMatch(/shared-course-sidebar|workspace-view|study-sidebar/)
      return state
    }
    await assertOwners()
    const header = await page.locator('.topbar').boundingBox()
    const center = page.locator('.workspace-view.reader-view')
    await center.hover()
    await page.mouse.wheel(0, 1200)
    await expect.poll(() => center.evaluate(e => e.scrollTop)).toBeGreaterThan(0)
    expect(await page.locator('.topbar').boundingBox()).toEqual(header)
    await page.getByRole('button', { name: 'Dark', exact: true }).click()
    await page.screenshot({ path: new URL(`${width}-reading-dark.png`, output).pathname.replace(/^\/(\w:)/, '$1') })
    if (width < 900) await page.getByRole('button', { name: 'Show study sidebar', exact: true }).click()
    await page.locator('.notes-margin-tabs').getByRole('button', { name: 'Tutor', exact: true }).click()
    await page.getByRole('button', { name: 'New chat', exact: true }).click()
    await page.getByRole('textbox', { name: 'Question', exact: true }).fill('Unsent layout verification')
    // A DOM-only long conversation exercises geometry without provider/data writes.
    await page.locator('.message-list').evaluate(e => {
      for (let i = 0; i < 50; i++) { const p = document.createElement('p'); p.textContent = `Layout fixture ${i}: long answers expand within the study panel.`; e.append(p) }
    })
    const state = await assertOwners()
    const sidebarSize = await page.locator('#study-sidebar').evaluate(e => [e.clientWidth, e.scrollWidth])
    expect(sidebarSize[1]).toBeLessThanOrEqual(sidebarSize[0] + 1)
    await page.locator('#study-sidebar').evaluate(e => { e.scrollTop = e.scrollHeight })
    await expect(page.getByRole('textbox', { name: 'Question', exact: true })).toBeInViewport()
    expect(await page.locator('.topbar').boundingBox()).toEqual(header)
    await page.getByRole('button', { name: 'Light', exact: true }).click()
    await page.screenshot({ path: new URL(`${width}-chat-light.png`, output).pathname.replace(/^\/(\w:)/, '$1') })
    await page.locator('.workspace-nav').getByRole('button', { name: 'Notes', exact: true }).click()
    await expect(page.locator('.workspace-view.notes-view')).toBeVisible()
    await assertOwners()
    report.push({ width, longChat: state, fixedHeaders: true, composerReachable: true })
    await page.close()
  }
  await writeFile(new URL('report.json', output), JSON.stringify(report, null, 2))
  console.log(JSON.stringify(report, null, 2))
} finally { await browser.close() }
