import { chromium, expect } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

// All writes are intercepted. This exercises the real app without contacting
// Google, approving course material, or starting a real export/upload job.
const root = 'http://127.0.0.1:5174'
const source = await fetch(`${root}/api/courses/8/short-series/`).then(response => response.json())
const output = fileURLToPath(new URL('../../../artifacts/shorts-browser/youtube-first/', import.meta.url))
await mkdir(output, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const report = []
const errors = []
let activePage

async function scenario({ configured = true, connected = true, human = true, exported = false, jobFailure = false, delayPreview = false, delayUpload = false } = {}) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const series = structuredClone(source)
  for (const entry of series) for (const short of entry.shorts) {
    if (human) {
      short.review.snapshot.reviewer_type = 'human'
      short.latest_revision.manifest.evidence = structuredClone(short.review.snapshot)
    }
    if (!exported) { short.latest_revision.video_url = null; short.latest_revision.manifest.export = null }
  }
  const exact = structuredClone(source[0].shorts[0].latest_revision)
  if (human) exact.manifest.evidence.reviewer_type = 'human'
  const state = { connected, channelId: 'mock-channel', renders: [], uploads: [], previews: [], jobsComplete: exported, jobsAllowed: false, releasePreview: null, releaseUpload: null, forceRenderId: null }
  await context.route('**/api/**', async route => {
    const req = route.request(), path = new URL(req.url()).pathname
    const json = value => route.fulfill({ json: value })
    if (path === '/api/courses/8/short-series/') return json(series)
    if (/\/short-series\/\d+\/session\/$/.test(path)) return json({ short_revision_id: null, time_seconds: 0, watched_revision_ids: [] })
    if (path === '/api/youtube/status/') return json({ configured, connected: state.connected, channel: state.connected ? { id: state.channelId, title: 'Mock study channel' } : null, setup_message: configured ? 'Connect your channel.' : 'Google OAuth client is not configured.' })
    if (path === '/api/youtube/disconnect/') { state.connected = false; return route.fulfill({ status: 204 }) }
    if (/\/short-revisions\/\d+\/export\/$/.test(path)) {
      state.renders.push(path)
      return json({ job: { id: 9999, course: 8, kind: 'short_export', status: 'queued', progress: 0 } })
    }
    if (path === '/api/jobs/') {
      if (state.jobsAllowed) { state.jobsComplete = !jobFailure; state.forceRenderId = null }
      return json(state.renders.length ? [{ id: 9999, course: 8, kind: 'short_export', status: state.jobsAllowed ? jobFailure ? 'failed' : 'complete' : 'running', progress: state.jobsAllowed ? 100 : 25, error: jobFailure ? 'Synthetic render failure' : null }] : [])
    }
    if (/\/short-revisions\/\d+\/$/.test(path)) {
      const value = structuredClone(source.flatMap(entry => entry.shorts).find(short => short.latest_revision.id === Number(path.split('/')[3])).latest_revision)
      if (human) value.manifest.evidence.reviewer_type = 'human'
      if (!state.jobsComplete || value.id === state.forceRenderId) { value.video_url = null; value.manifest.export = null }
      return json(value)
    }
    if (/\/short-revisions\/\d+\/youtube-preview\/$/.test(path)) {
      state.previews.push(path)
      const selected = source.flatMap(entry => entry.shorts).find(short => short.latest_revision.id === Number(path.split('/')[3])).latest_revision
      if (delayPreview) await new Promise(resolve => { state.releasePreview = resolve })
      return json({ preview_id: 'mock-preview', channel: { id: state.channelId, title: 'Mock study channel' }, title: selected.title, description: 'Required creator attribution', privacy: 'private', media_sha256: 'a'.repeat(64), expires_at: new Date(Date.now() + 3600000).toISOString() })
    }
    if (path === '/api/youtube/uploads/' && req.method() === 'POST') {
      const body = req.postDataJSON()
      state.uploads.push(body)
      if (delayUpload) await new Promise(resolve => { state.releaseUpload = resolve })
      return json({ upload: { id: 'mock-upload', status: 'complete', progress: 100, title: body.title, privacy: body.privacy, video_url: 'https://youtu.be/mock-only', needs_reconciliation: false }, job: { id: 9998, course: 8, kind: 'youtube_upload', status: 'complete', progress: 100 } })
    }
    if (req.method() !== 'GET') return route.fulfill({ status: 409, json: { detail: `Unexpected test write blocked: ${path}` } })
    return route.continue()
  })
  const page = await context.newPage()
  activePage = page
  page.setDefaultTimeout(15000)
  page.on('pageerror', error => errors.push(error.message))
  await page.goto(`${root}/?reader=1&course=8`)
  await page.locator('.workspace-nav').getByRole('button', { name: 'Shorts', exact: true }).click()
  await expect(page.locator('.shorts-stage')).toBeVisible()
  await page.locator('.shorts-meta').getByRole('button', { name: 'Upload to YouTube', exact: true }).click()
  const panel = page.getByRole('region', { name: 'Upload to YouTube', exact: true })
  await expect(panel).toBeVisible()
  await expect(page.locator('.shorts-studio')).toBeHidden()
  await expect(panel).toContainText(exact.title)
  return { context, page, panel, state, exact }
}

try {
  {
    const { context, panel, state } = await scenario({ configured: false, connected: false })
    await expect(panel).toContainText('Google OAuth client is not configured')
    await panel.getByText('One-time Google setup', { exact: true }).click()
    await expect(panel).toContainText('TLDR_YOUTUBE_OAUTH_CLIENT_FILE')
    await expect(panel.getByRole('button', { name: 'Prepare upload', exact: true })).toBeDisabled()
    expect(state.uploads).toHaveLength(0)
    report.push('Account setup is visible from the feed without opening the studio.')
    await context.close()
  }
  {
    const { context, panel, page, state } = await scenario({ human: false })
    await expect(panel.getByRole('button', { name: 'Prepare upload', exact: true })).toBeDisabled()
    await panel.getByRole('button', { name: 'Review this Short', exact: true }).click()
    await expect(page.locator('.shorts-studio')).toBeVisible()
    expect(state.renders).toHaveLength(0)
    expect(state.uploads).toHaveLength(0)
    report.push('Independent reference review cannot silently become human publishing approval.')
    await context.close()
  }
  {
    const { context, panel, page, state, exact } = await scenario()
    await panel.getByRole('button', { name: 'Prepare upload', exact: true }).click()
    await expect(panel).toContainText('Preparing the portrait video')
    expect(state.renders).toHaveLength(1)
    expect(state.uploads).toHaveLength(0)
    await page.getByRole('button', { name: 'Next short', exact: true }).click()
    await expect(page.locator('.shorts-meta')).toContainText('Part 2 of 3')
    state.jobsAllowed = true
    await expect(panel.getByLabel('Visibility', { exact: true })).toHaveValue('unlisted')
    await expect(panel).toContainText(exact.title)
    expect(state.previews).toEqual([`/api/short-revisions/${exact.id}/youtube-preview/`])
    await expect(panel.locator('video')).toHaveAttribute('src', exact.manifest.export?.video_url ?? exact.video_url)
    const uploadButton = panel.getByRole('button', { name: 'Upload unlisted to YouTube', exact: true })
    await expect(uploadButton).toBeDisabled()
    await panel.getByLabel(/I reviewed this video/).check()
    await panel.getByLabel('Title', { exact: true }).fill('Reviewed setup explanation')
    await expect(uploadButton).toBeDisabled()
    await panel.getByLabel(/I reviewed this video/).check()
    await page.screenshot({ path: `${output}/desktop-preview.png` })
    await uploadButton.click()
    await expect(panel.getByRole('link', { name: 'Open on YouTube' })).toHaveAttribute('href', 'https://youtu.be/mock-only')
    expect(state.uploads).toHaveLength(1)
    expect(state.uploads[0]).toMatchObject({ preview_id: 'mock-preview', title: 'Reviewed setup explanation', privacy: 'unlisted', confirmed: true })
    await expect(uploadButton).toBeDisabled()
    report.push('One-step internal rendering, exact revision pinning while browsing, Unlisted preference, confirmation reset, mocked upload/link passed.')
    await context.close()
  }
  {
    const { context, panel, state } = await scenario({ jobFailure: true })
    await panel.getByRole('button', { name: 'Prepare upload', exact: true }).click()
    await expect(panel).toContainText('Preparing the portrait video')
    state.jobsAllowed = true
    await expect(panel.getByRole('alert')).toContainText('Synthetic render failure')
    await expect(panel.getByRole('button', { name: 'Prepare upload', exact: true })).toBeEnabled()
    expect(state.uploads).toHaveLength(0)
    report.push('Failed preparation permits retry and never starts an upload.')
    await context.close()
  }
  {
    const { context, panel, page, state } = await scenario({ exported: true, delayPreview: true })
    await panel.getByRole('button', { name: 'Prepare upload', exact: true }).click()
    await expect.poll(() => Boolean(state.releasePreview)).toBe(true)
    await panel.getByRole('button', { name: 'Close upload', exact: true }).click()
    state.releasePreview()
    await expect(panel).toBeHidden()
    await page.locator('.shorts-meta').getByRole('button', { name: 'Upload to YouTube', exact: true }).click()
    await expect(panel.getByLabel('Visibility', { exact: true })).toHaveCount(0)
    expect(state.renders).toHaveLength(0)
    expect(state.uploads).toHaveLength(0)
    report.push('Closing during an asynchronous preview discards its late response; existing movies skip rendering.')
    await context.close()
  }
  {
    const { context, panel, page, state } = await scenario({ exported: true, delayUpload: true })
    await panel.getByRole('button', { name: 'Prepare upload', exact: true }).click()
    await expect(panel.getByLabel('Visibility', { exact: true })).toHaveValue('unlisted')
    await panel.getByLabel(/I reviewed this video/).check()
    await panel.getByRole('button', { name: 'Upload unlisted to YouTube', exact: true }).click()
    await expect.poll(() => Boolean(state.releaseUpload)).toBe(true)
    await page.getByRole('button', { name: 'Next short', exact: true }).click()
    state.forceRenderId = source[0].shorts[1].latest_revision.id
    await page.locator('.shorts-meta').getByRole('button', { name: 'Upload to YouTube', exact: true }).click()
    await panel.getByRole('button', { name: 'Prepare upload', exact: true }).click()
    await expect(panel).toContainText('Preparing the portrait video')
    state.releaseUpload()
    await expect(panel.getByRole('link', { name: 'Open on YouTube' })).toBeVisible()
    await expect(panel.getByRole('button', { name: 'Preparing video…', exact: true })).toBeDisabled()
    expect(state.renders).toHaveLength(1)
    state.jobsAllowed = true
    await expect(panel.getByLabel('Visibility', { exact: true })).toHaveValue('unlisted')
    await expect(panel.locator('.youtube-confirm')).toContainText(source[0].shorts[1].title)
    expect(state.uploads).toHaveLength(1)
    report.push('Delayed upload A cannot clear rendering B state or stop its polling loop.')
    await context.close()
  }
  {
    const { context, panel, page, state } = await scenario({ exported: true })
    await panel.getByRole('button', { name: 'Prepare upload', exact: true }).click()
    await expect(panel.getByLabel('Visibility', { exact: true })).toHaveValue('unlisted')
    await panel.getByLabel(/I reviewed this video/).check()
    state.channelId = 'different-channel'
    await page.evaluate(() => window.dispatchEvent(new Event('focus')))
    await expect(panel.getByRole('alert')).toContainText('connected channel changed')
    await expect(panel.locator('.youtube-confirm')).toHaveCount(0)
    expect(state.uploads).toHaveLength(0)
    report.push('Changing connected channels invalidates the exact preview and its confirmation.')
    await context.close()
  }
  {
    const { context, panel, page } = await scenario({ exported: true })
    await panel.getByRole('button', { name: 'Prepare upload', exact: true }).click()
    await expect(panel.getByLabel('Visibility', { exact: true })).toHaveValue('unlisted')
    const video = page.locator('.youtube-publisher video')
    await video.evaluate(async element => { element.muted = true; await element.play() })
    await expect.poll(() => video.evaluate(element => element.currentTime)).toBeGreaterThan(.2)
    await page.locator('.workspace-nav').getByRole('button', { name: 'Notes', exact: true }).click()
    await expect.poll(() => video.evaluate(element => element.paused)).toBe(true)
    await page.locator('.workspace-nav').getByRole('button', { name: 'Shorts', exact: true }).click()
    await expect(panel.getByLabel('Visibility', { exact: true })).toHaveValue('unlisted')
    await expect.poll(() => video.evaluate(element => element.paused)).toBe(true)
    report.push('Leaving Shorts pauses the upload-preview video and preserves its form without resuming playback.')
    await context.close()
  }
  {
    const { context, panel, page } = await scenario({ exported: true })
    await page.setViewportSize({ width: 390, height: 844 })
    for (const name of ['Close course sidebar', 'Hide study sidebar']) {
      const close = page.getByRole('button', { name, exact: true })
      if (await close.isVisible()) await close.click()
    }
    await panel.getByRole('button', { name: 'Prepare upload', exact: true }).click()
    await expect(panel.getByLabel('Visibility', { exact: true })).toHaveValue('unlisted')
    await panel.getByLabel(/I reviewed this video/).scrollIntoViewIfNeeded()
    const dimensions = await page.evaluate(() => ({ width: innerWidth, documentWidth: document.documentElement.scrollWidth, height: innerHeight, documentHeight: document.documentElement.scrollHeight }))
    expect(dimensions.documentWidth).toBeLessThanOrEqual(dimensions.width)
    expect(dimensions.documentHeight).toBeLessThanOrEqual(dimensions.height)
    await page.screenshot({ path: `${output}/mobile-preview.png` })
    report.push('Portrait upload form stays within the fixed page with independent centre scrolling.')
    await context.close()
  }
  expect(errors).toEqual([])
  await writeFile(`${output}/report.json`, JSON.stringify({ passed: report, browserErrors: errors, realGoogleCalls: false }, null, 2))
  console.log(JSON.stringify({ passed: report, browserErrors: errors }, null, 2))
} catch (error) {
  console.error(await activePage?.locator('.youtube-publisher').innerText().catch(() => 'No panel'))
  await activePage?.screenshot({ path: `${output}/failure.png` }).catch(() => undefined)
  throw error
} finally { await browser.close() }
