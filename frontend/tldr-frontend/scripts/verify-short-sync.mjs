import { chromium, expect } from '@playwright/test'
import { writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } })
  await page.goto('http://127.0.0.1:5174/?reader=1&course=8')
  await expect(page.locator('.notes-workspace:visible')).toBeVisible()
  await page.locator('.workspace-nav').getByRole('button', { name: 'Shorts', exact: true }).click()
  await expect(page.locator('.short-composition')).toBeVisible()
  const revision = await (await page.request.get('http://127.0.0.1:8766/api/short-revisions/1/')).json()
  while (!await page.locator('.shorts-meta').textContent().then(text => text.includes('Part 1 of 3'))) {
    await page.getByRole('button', { name: 'Previous short', exact: true }).click()
  }
  await page.getByRole('button', { name: 'Replay', exact: true }).click()
  const result = await page.evaluate(async phrases => {
    const audio = document.querySelector('.shorts-workspace audio')
    audio.playbackRate = 1
    const observations = []
    let previous = ''
    const started = performance.now()
    while (performance.now() - started < 20000) {
      await new Promise(requestAnimationFrame)
      const text = document.querySelector('.short-caption span')?.textContent || ''
      if (text && text !== previous) {
        const phrase = phrases.find(item => item.text === text)
        if (phrase) observations.push({ text, audio_seconds: audio.currentTime, expected_seconds: phrase.start_seconds, discrepancy_seconds: Math.abs(audio.currentTime - phrase.start_seconds) })
      }
      previous = text
    }
    audio.pause()
    return { playback_rate: 1, observation_window_seconds: 20, observations }
  }, revision.manifest.caption_phrases)
  // The first phrase was already visible when observation began; measure transitions.
  const transitions = result.observations.slice(1)
  expect(transitions.length).toBeGreaterThanOrEqual(2)
  const max = Math.max(...transitions.map(item => item.discrepancy_seconds))
  expect(max).toBeLessThanOrEqual(.1)
  const report = { ...result, max_transition_discrepancy_ms: max * 1000, scope: 'Headless foreground Chrome, caption transitions only; no physical audio-output or background-tab latency measurement.' }
  await writeFile(fileURLToPath(new URL('../../../artifacts/shorts-browser/caption-sync.json', import.meta.url)), JSON.stringify(report, null, 2))
  console.log({ measured_transitions: transitions.length, max_transition_discrepancy_ms: max * 1000 })
} finally { await browser.close() }
