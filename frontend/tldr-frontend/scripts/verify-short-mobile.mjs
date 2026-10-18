import { chromium, devices, expect } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const output = fileURLToPath(new URL('../../../artifacts/shorts-browser/mobile-touch/', import.meta.url))
await mkdir(output, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const reports = []
const diagnostics = []
let activePage
try {
  for (const device of ['iPhone 13', 'Pixel 7'].filter(name => !process.env.TLDR_SHORTS_MOBILE_DEVICE || name === process.env.TLDR_SHORTS_MOBILE_DEVICE)) {
    const context = await browser.newContext({ ...devices[device] })
    const sessions = new Map()
    await context.route('**/api/short-series/*/session/', async route => {
      const url = route.request().url()
      const saved = sessions.get(url) ?? { short_revision_id: null, time_seconds: 0, watched_revision_ids: [] }
      const next = route.request().method() === 'PUT' ? route.request().postDataJSON() : saved
      sessions.set(url, next)
      await route.fulfill({ json: next })
    })
    await context.addInitScript(() => {
      for (const type of ['pointerdown','pointerup','pointercancel','click']) document.addEventListener(type,event => console.debug('__short_touch__' + JSON.stringify({type,label:event.target.textContent?.slice(0,40),x:event.clientX,y:event.clientY,scale:visualViewport?.scale,offset:visualViewport?.offsetTop})),true)
    })
    const page = await context.newPage()
    page.on('console', message => { if(message.text().startsWith('__short_touch__')) diagnostics.push({device,event:JSON.parse(message.text().slice(15))}) })
    page.on('framenavigated', frame => { if(frame === page.mainFrame()) diagnostics.push({device,navigation:frame.url()}) })
    activePage = page
    page.setDefaultTimeout(20000)
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.goto('http://127.0.0.1:5174/?reader=1&course=8')
    await expect(page.locator('.workspace-nav')).toBeVisible({ timeout: 20000 })
    for (const name of ['Close course sidebar', 'Hide study sidebar']) {
      const close = page.getByRole('button', { name, exact: true })
      if (await close.isVisible()) await close.tap()
    }
    const contrast = async () => page.locator('.notes-view:visible .study-button.primary').first().evaluate(async element => {
      getComputedStyle(element).backgroundColor
      await Promise.all(element.getAnimations().map(animation => animation.finished))
      const style = getComputedStyle(element)
      const rgb = value => value.match(/[\d.]+/g).slice(0,3).map(Number).map(channel => { const s=channel/255; return s<=.04045 ? s/12.92 : ((s+.055)/1.055)**2.4 })
      const luminance = value => { const [r,g,b]=rgb(value); return .2126*r+.7152*g+.0722*b }
      const background = luminance(style.backgroundColor), foreground = luminance(style.color)
      return { background:style.backgroundColor, foreground:style.color, ratio:(Math.max(background,foreground)+.05)/(Math.min(background,foreground)+.05) }
    })
    await expect(page.locator('.notes-workspace:visible')).toBeVisible({ timeout: 20000 })
    const lightContrast = await contrast()
    expect(lightContrast.ratio).toBeGreaterThanOrEqual(4.5)
    await page.locator('.notes-view:visible .study-button.primary').first().scrollIntoViewIfNeeded()
    await page.screenshot({ path: `${output}/${device.replaceAll(' ', '-').toLowerCase()}-notes-light.png` })
    await page.getByRole('button', { name: 'Dark', exact: true }).tap()
    const darkContrast = await contrast()
    expect(darkContrast.ratio).toBeGreaterThanOrEqual(4.5)
    await page.screenshot({ path: `${output}/${device.replaceAll(' ', '-').toLowerCase()}-notes-dark.png` })
    await page.getByRole('button', { name: 'Light', exact: true }).tap()
    await page.locator('.workspace-nav').getByRole('button', { name: 'Shorts', exact: true }).tap()
    await expect(page.locator('.short-composition')).toBeVisible({ timeout: 20000 })
    const audio = page.locator('.shorts-workspace audio')
    await expect.poll(() => audio.evaluate(element => element.paused)).toBe(true)
    await page.getByRole('button', { name: 'Captions on', exact: true }).tap()
    await expect(page.locator('.short-caption')).toHaveCount(0)
    await page.getByRole('button', { name: 'Captions off', exact: true }).tap()
    await expect(page.locator('.short-caption')).toHaveCount(1)
    await page.getByRole('button', { name: 'Sound on', exact: true }).tap()
    await expect.poll(() => audio.evaluate(element => element.muted)).toBe(true)
    await page.getByRole('button', { name: 'Replay', exact: true }).tap()
    await expect.poll(() => audio.evaluate(element => element.currentTime)).toBeGreaterThan(.3)
    await page.locator('.workspace-nav').getByRole('button', { name: 'Notes', exact: true }).tap()
    await expect.poll(() => audio.evaluate(element => element.paused)).toBe(true)
    await page.locator('.workspace-nav').getByRole('button', { name: 'Shorts', exact: true }).tap()
    await expect.poll(() => audio.evaluate(element => element.paused)).toBe(true)
    await page.locator('.shorts-stage').scrollIntoViewIfNeeded()
    const cdp = await context.newCDPSession(page)
    const stage = await page.locator('.shorts-stage').boundingBox()
    const start = { x: stage.x + stage.width / 2, y: Math.max(220, Math.min(stage.y + stage.height / 2, page.viewportSize().height - 180)) }
    const swipe = async direction => {
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [start] })
      for (let step = 1; step <= 6; step++) {
        await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: start.x, y: start.y - direction * step * 20 }] })
        await page.evaluate(() => new Promise(requestAnimationFrame))
      }
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
    }
    await swipe(1)
    await expect(page.locator('.shorts-meta')).toContainText('Part 2 of 3')
    await expect.poll(() => audio.evaluate(element => element.paused)).toBe(true)
    await swipe(-1)
    await expect(page.locator('.shorts-meta')).toContainText('Part 1 of 3')

    const dimensions = await page.evaluate(() => ({ width:innerWidth,height:innerHeight,document_width:document.documentElement.scrollWidth,document_height:document.documentElement.scrollHeight }))
    expect(dimensions.document_width).toBeLessThanOrEqual(dimensions.width)
    expect(dimensions.document_height).toBeLessThanOrEqual(dimensions.height)
    const filename = device.replaceAll(' ', '-').toLowerCase()
    await page.screenshot({ path: `${output}/${filename}.png` })
    expect(errors).toEqual([])
    reports.push({ device, engine: 'Chrome mobile emulation', real_device: false, dimensions, lightContrast, darkContrast, checks: ['explicit play','native touch swipe next/previous','captions toggle','mute','replay','hidden-player pause','fixed viewport'], session_store: 'isolated in-context mock; actual persistence is checked separately by uninterrupted playback', touch_scope:'Controls are tested before native swipe gestures. Immediate post-swipe click synthesis is inconclusive in this Chrome emulation.', errors })
    await context.close()
  }
  await writeFile(`${output}/report.json`, JSON.stringify(reports, null, 2))
  console.log(reports)
} catch (error) {
  if (activePage && !activePage.isClosed()) {
    await activePage.screenshot({ path: `${output}/failure.png` })
    await writeFile(`${output}/failure.txt`, await activePage.locator('body').innerText())
    await writeFile(`${output}/touch-events.json`, JSON.stringify(diagnostics,null,2))
  }
  throw error
} finally { await browser.close() }
