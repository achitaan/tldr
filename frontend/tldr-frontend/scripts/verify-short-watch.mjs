import { chromium, expect } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const playbackRate = Number(process.env.TLDR_SHORTS_TEST_SPEED ?? 4)
if (![1, 4].includes(playbackRate)) throw new Error('Verification speed must be 1 or 4.')
const output = fileURLToPath(new URL('../../../artifacts/shorts-browser/', import.meta.url))
await mkdir(output, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const context = await browser.newContext({ viewport: { width: 1400, height: 1000 } })
await context.route('**/*', route => /^http:\/\/127\.0\.0\.1:(5174|8766)\//.test(route.request().url()) ? route.continue() : route.abort())
const page = await context.newPage()
const played = []
try {
  await page.goto('http://127.0.0.1:5174/?reader=1&course=8')
  await expect(page.locator('.notes-workspace:visible')).toBeVisible({timeout:20000})
  await page.locator('.workspace-nav').getByRole('button', { name: 'Shorts', exact: true }).click()
  await expect(page.locator('.short-composition')).toBeVisible({timeout:20000})
  for (let i = 0; i < 3 && !(await page.locator('.shorts-meta').innerText()).includes('Part 1 of 3'); i++) await page.getByRole('button', { name: 'Next short', exact: true }).click()
  await page.evaluate(rate => {
    window.__shortEnds = []
    window.__shortStarts = []
    const attach = () => {
      const audio = document.querySelector('.shorts-workspace audio')
      if (!audio || audio.dataset.watchCheck) return
      audio.dataset.watchCheck = '1'
      audio.playbackRate = rate
      audio.addEventListener('loadedmetadata', () => { audio.playbackRate = rate })
      audio.addEventListener('playing', () => { if (!window.__shortStarts.some(item => item.src === audio.currentSrc)) window.__shortStarts.push({src:audio.currentSrc,time:audio.currentTime}) })
      audio.addEventListener('ended', () => window.__shortEnds.push({ src: audio.currentSrc, duration: audio.duration, time: audio.currentTime, playback_rate: audio.playbackRate }))
    }
    new MutationObserver(attach).observe(document.querySelector('.shorts-workspace'), { childList: true, subtree: true })
    attach()
  }, playbackRate)
  await page.getByRole('button', { name: 'Replay', exact: true }).click()
  await expect.poll(() => page.evaluate(() => window.__shortEnds.length), { timeout: Math.ceil(300000 / playbackRate) + 60000, intervals: [1000] }).toBeGreaterThanOrEqual(3)
  played.push(...await page.evaluate(() => window.__shortEnds.slice(0, 3)))
  for (const item of played) expect(Math.abs(item.duration - item.time)).toBeLessThan(.1)
  const starts = await page.evaluate(() => window.__shortStarts)
  expect(starts).toHaveLength(3)
  for (const item of starts) expect(item.time).toBeLessThan(.2)
  const audio = page.locator('.shorts-workspace audio')
  await expect.poll(() => audio.evaluate(element => element.paused)).toBe(true)
  await expect(page.locator('.shorts-meta')).toContainText('Part 3 of 3')
  const session = await (await page.request.get('http://127.0.0.1:8766/api/short-series/1/session/')).json()
  expect(new Set(session.watched_revision_ids)).toEqual(new Set([1, 2, 3]))
  await writeFile(`${output}/uninterrupted-watch${playbackRate === 1 ? '-1x' : ''}.json`, JSON.stringify({ playbackRate, external_requests_blocked: true, starts, played, session, human_listening: 'not_performed' }, null, 2))
  console.log('All three Shorts naturally reached their ends, advanced and persisted watched markers; no provider access or questions.')
} catch (error) {
  await page.screenshot({path:`${output}/watch-failure.png`})
  await writeFile(`${output}/watch-failure.txt`, await page.locator('body').innerText())
  throw error
} finally { await browser.close() }
