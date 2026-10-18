import { chromium, expect } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const output = fileURLToPath(new URL('../../../artifacts/short-frame-checks/', import.meta.url))
await mkdir(output, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1080, height: 1920 } })
const report = []
try {
  const revision = await (await page.request.get('http://127.0.0.1:8766/api/short-revisions/1/')).json()
  await page.goto('http://127.0.0.1:5174/?render=short')
  await page.waitForFunction(() => typeof window.tldrRenderShort === 'function')
  for (const time of [0, 1, 3.6, 10, 60, revision.manifest.duration_seconds - .1]) {
    const started = Date.now()
    const result = await page.evaluate(payload => window.tldrRenderShort(payload), { definition: revision.definition, manifest: revision.manifest, time })
    const expected = (revision.manifest.background.offset_seconds + time) % revision.manifest.background.duration_seconds
    expect(Math.abs(result.background_time - expected)).toBeLessThanOrEqual(1 / 30)
    await page.screenshot({ path: `${output}/time-${time.toFixed(2)}.png` })
    report.push({ time, expected, actual: result.background_time, state: result.state, render_ms: Date.now() - started })
  }
  await writeFile(`${output}/report.json`, JSON.stringify(report, null, 2))
  console.log(report.map(({ time, render_ms }) => ({ time, render_ms })))
} finally { await browser.close() }
