import { chromium, expect } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
import path from 'node:path'

const rootUrl = process.env.TLDR_E2E_URL || 'http://127.0.0.1:5174'
const courseId = process.env.TLDR_E2E_COURSE_ID || '1'
const lecture1Title = process.env.TLDR_E2E_LECTURE1_TITLE || 'Lecture 1: Synchronous Signals and Timing Margins'
const lecture2Title = process.env.TLDR_E2E_LECTURE2_TITLE || 'Lecture 2: Bus Arbitration'
const outputDir = process.env.TLDR_E2E_OUTPUT_DIR || path.resolve('../../artifacts/chapter-video-e2e')
const reportPath = process.env.TLDR_E2E_REPORT_PATH || path.join(outputDir, 'browser-report.json')
const providerMode = process.env.TLDR_E2E_PROVIDER_MODE || 'mocked'
const screenshotsDir = path.join(outputDir, 'screenshots')

await mkdir(screenshotsDir, { recursive: true })

const browser = await chromium.launch({
  channel: 'chrome',
  headless: true,
  args: ['--autoplay-policy=no-user-gesture-required'],
})

const pageErrors = []
const checks = []
const screenshots = {}
let page

try {
  const context = await browser.newContext({ viewport: { width: 1600, height: 1000 } })
  page = await context.newPage()
  page.on('pageerror', (error) => pageErrors.push(error.message))
  page.setDefaultTimeout(20000)

  await page.goto(`${rootUrl}/?course=${courseId}`)
  await expect(page.locator('.workspace-nav')).toBeVisible()

  // Step 1: Open Lessons and select Lecture 1, Chapter / page range, Pages 3-4.
  await page.locator('.workspace-nav').getByRole('button', { name: 'Lessons', exact: true }).click()
  const lessonsView = page.locator('.video-view')
  await expect(lessonsView).toBeVisible()

  await lessonsView.getByRole('combobox', { name: 'Source', exact: true }).selectOption({ label: lecture1Title })
  await lessonsView.getByRole('combobox', { name: 'Study selection', exact: true }).selectOption('chapter')
  // Switching from whole-document mode must not silently narrow to page 1: the full range stays selected until applied.
  await expect(lessonsView.getByLabel('From page', { exact: true })).toHaveValue('1')
  await expect(lessonsView.getByLabel('To page', { exact: true })).toHaveValue('5')
  await lessonsView.getByLabel('From page', { exact: true }).fill('3')
  await lessonsView.getByLabel('To page', { exact: true }).fill('4')
  await lessonsView.getByLabel('Chapter title', { exact: true }).fill('Setup and Hold Windows')
  await expect(lessonsView.locator('.scope-unapplied-hint')).toBeVisible()
  await lessonsView.getByRole('button', { name: 'Apply range', exact: true }).click()
  await expect(lessonsView.locator('.scope-unapplied-hint')).toHaveCount(0)

  // Step 2: Generate video draft on Pages 3-4.
  await lessonsView.getByRole('button', { name: 'Generate video', exact: true }).click()
  const genPanel = lessonsView.locator('.lesson-generation-panel')
  await expect(genPanel).toBeVisible()
  await expect(genPanel).toContainText(lecture1Title)
  await expect(genPanel).toContainText('Setup and Hold Windows · Pages 3–4')
  await genPanel.getByLabel('Lesson title', { exact: true }).fill('Setup and Hold Windows')
  await genPanel.getByLabel(/Send only this selection/).check()
  await genPanel.getByRole('button', { name: 'Generate video draft', exact: true }).click()
  await expect(genPanel).toHaveCount(0)

  const workflowBar = lessonsView.locator('.lesson-workflow-bar')
  await expect(workflowBar).toBeVisible()
  await expect(workflowBar).toContainText(lecture1Title)
  await expect(workflowBar).toContainText('Pages 3–4')
  await expect(workflowBar).toContainText('Separate lesson')

  if (providerMode === 'mocked') {
    // Verify controlled out-of-scope rejection surfaces clearly in Step 2 with inline Retry generation.
    const recovery = workflowBar.locator('.workflow-recovery-card')
    await expect(recovery).toBeVisible({ timeout: 25000 })
    await expect(recovery).toContainText('Draft generation failed')
    await expect(recovery).toContainText(/exactly|selected/i)
    await expect(workflowBar.locator('.workflow-step.error')).toContainText('Generate draft')
    const shot1 = path.join(screenshotsDir, '01-generation-failure-recovery.png')
    await page.screenshot({ path: shot1 })
    screenshots.generation_failure_recovery = shot1
    checks.push('Out-of-scope draft rejection surfaced cleanly in LessonWorkflowBar with step 2 error state and inline Retry generation action.')

    await recovery.getByRole('button', { name: 'Retry generation', exact: true }).click()
  }

  // Step 3: Draft revision arrives automatically; verify citations are strictly in Pages 3-4.
  const citationReview = lessonsView.locator('section.lesson-citations-review')
  await expect(citationReview).toBeVisible({ timeout: 30000 })
  await expect(workflowBar.locator('.workflow-step[aria-current="step"]')).toContainText('Review citations')
  await expect(citationReview.locator('.citation-audit-banner.ok')).toContainText('Verified scope')
  await expect(citationReview.locator('.citation-audit-banner.ok')).toContainText('Pages 3–4')
  await expect(citationReview.locator('.citation-review-item.out-of-scope')).toHaveCount(0)
  const citedItems = await citationReview.locator('.citation-review-meta strong').allInnerTexts()
  expect(citedItems.length).toBeGreaterThanOrEqual(2)
  for (const label of citedItems) {
    expect(label).toContain(lecture1Title)
    expect(label).toMatch(/Page [34]\b/)
    expect(label).not.toMatch(/Page [125]\b/)
    expect(label).not.toContain(lecture2Title)
  }
  const shot2 = path.join(screenshotsDir, '02-draft-citation-review.png')
  await citationReview.scrollIntoViewIfNeeded()
  await page.screenshot({ path: shot2 })
  screenshots.draft_citation_review = shot2
  checks.push(`Draft citation review verified ${citedItems.length} citations strictly within Pages 3–4 of Lecture 1.`)

  // Verify clicking "Inspect page 3" navigates to Original Page 3 and returning keeps the lesson selected.
  await citationReview.getByRole('button', { name: 'Inspect page 3', exact: true }).first().click()
  await expect(page.locator('.notes-view .source-workspace')).toBeVisible()
  await expect(page.locator('.notes-view .page-stepper')).toContainText('Page 3 of 5')
  await page.locator('.workspace-nav').getByRole('button', { name: 'Lessons', exact: true }).click()
  await expect(lessonsView.getByRole('combobox', { name: 'Lesson revision', exact: true })).toContainText('Setup and Hold Windows')
  // Re-apply full Pages 3-4 chapter scope cleanly before continuing.
  await lessonsView.getByRole('combobox', { name: 'Study selection', exact: true }).selectOption('chapter')
  await lessonsView.getByLabel('From page', { exact: true }).fill('3')
  await lessonsView.getByLabel('To page', { exact: true }).fill('4')
  await lessonsView.getByLabel('Chapter title', { exact: true }).fill('Setup and Hold Windows')
  await lessonsView.getByRole('button', { name: 'Apply range', exact: true }).click()
  checks.push('Clicking Inspect page 3 opened Original Page 3 and switching back preserved the selected lesson.')

  // Step 4: Trigger render -> verify controlled RenderError recovery -> click Retry render -> real Manim+speech+FFmpeg render.
  await lessonsView.getByRole('button', { name: 'Render video', exact: true }).click()
  const renderRecovery = workflowBar.locator('.workflow-recovery-card')
  await expect(renderRecovery).toBeVisible({ timeout: 25000 })
  await expect(renderRecovery).toContainText('Video render failed')
  await expect(renderRecovery).toContainText('Retry render')
  await expect(workflowBar.locator('.workflow-step.error')).toContainText('Render video')
  await workflowBar.scrollIntoViewIfNeeded()
  const shot3 = path.join(screenshotsDir, '03-render-failure-recovery.png')
  await page.screenshot({ path: shot3 })
  screenshots.render_failure_recovery = shot3
  checks.push('Render failure surfaced cleanly in LessonWorkflowBar with step 4 error state and inline Retry render action.')

  await renderRecovery.getByRole('button', { name: 'Retry render', exact: true }).click()

  // Wait for REAL Manim + speech + FFmpeg render to complete and video player to mount.
  const video = lessonsView.locator('video')
  await expect(video).toBeVisible({ timeout: 180000 })
  await expect(workflowBar.locator('.workflow-step[aria-current="step"]')).toContainText('Play with captions')

  // Step 5: Verify real video playback, resolution, WebVTT HTTP fetch, and live caption sync & toggle.
  await expect.poll(async () => video.evaluate((el) => el.readyState), { timeout: 20000 }).toBeGreaterThanOrEqual(2)
  const videoMeta = await video.evaluate(async (el) => {
    el.muted = true
    const start = el.currentTime
    await el.play()
    await new Promise((resolve) => setTimeout(resolve, 1800))
    const mid = el.currentTime
    const pausedDuringPlay = el.paused
    const ended = el.ended
    const track = el.querySelector('track')
    const source = el.querySelector('source')
    return {
      start,
      mid,
      pausedDuringPlay,
      ended,
      videoWidth: el.videoWidth,
      videoHeight: el.videoHeight,
      duration: el.duration,
      videoSrc: source?.getAttribute('src') || el.currentSrc,
      captionsSrc: track?.getAttribute('src') || '',
    }
  })

  expect(videoMeta.videoWidth).toBe(1280)
  expect(videoMeta.videoHeight).toBe(720)
  expect(videoMeta.duration).toBeGreaterThan(5)
  expect(videoMeta.pausedDuringPlay).toBe(false)
  expect(videoMeta.mid).toBeGreaterThan(videoMeta.start + 1.0)
  expect(videoMeta.captionsSrc).toContain('.vtt')

  // Verify captions HTTP response directly through Vite proxy -> Django serve_media.
  const vttCheck = await page.evaluate(async (url) => {
    const response = await fetch(url)
    const text = await response.text()
    return {
      status: response.status,
      contentType: response.headers.get('content-type') || '',
      startsWithWebVtt: text.startsWith('WEBVTT'),
      length: text.length,
    }
  }, videoMeta.captionsSrc)
  expect(vttCheck.status).toBe(200)
  expect(vttCheck.contentType).toContain('text/vtt')
  expect(vttCheck.startsWithWebVtt).toBe(true)

  // Verify visible captions text and toggle control.
  const captionRegion = lessonsView.locator('.lesson-captions')
  await expect(captionRegion).toBeVisible()
  const captionTextAtStart = (await captionRegion.innerText()).trim()
  expect(captionTextAtStart.length).toBeGreaterThan(10)

  // Seek into scene 1 equation step (~7.5s) then scene 2 (~16s) to verify live caption update and capture crisp video+caption frame.
  await video.evaluate((el) => {
    el.pause()
    el.currentTime = Math.min(el.duration - 1.0, 7.5)
  })
  await expect.poll(async () => (await captionRegion.innerText()).trim(), { timeout: 10000 }).not.toBe(captionTextAtStart)
  const captionTextMid = (await captionRegion.innerText()).trim()
  await captionRegion.scrollIntoViewIfNeeded()
  const shot4 = path.join(screenshotsDir, '04-playable-video-captions.png')
  await page.screenshot({ path: shot4 })
  screenshots.playable_video_captions = shot4

  await video.evaluate((el) => {
    el.pause()
    el.currentTime = Math.min(el.duration - 1.0, el.duration * 0.75)
  })
  await expect.poll(async () => (await captionRegion.innerText()).trim(), { timeout: 10000 }).not.toBe(captionTextMid)
  const captionTextLater = (await captionRegion.innerText()).trim()
  expect(captionTextLater.length).toBeGreaterThan(10)

  // Toggle captions checkbox off and back on.
  const captionToggle = lessonsView.locator('.caption-toggle input[type="checkbox"]')
  await captionToggle.uncheck()
  await expect(captionRegion).toHaveCount(0)
  await captionToggle.check()
  await expect(captionRegion).toBeVisible()
  checks.push(`Played rendered ${videoMeta.videoWidth}x${videoMeta.videoHeight} MP4 (${videoMeta.duration.toFixed(2)}s); live captions updated from "${captionTextAtStart.slice(0, 42)}..." to "${captionTextLater.slice(0, 42)}..." and toggled cleanly.`)

  // Step 6: Generate a second separate chapter lesson on Lecture 1 Pages 1-2 and verify right-lecture & scope placement.
  await lessonsView.getByLabel('From page', { exact: true }).fill('1')
  await lessonsView.getByLabel('To page', { exact: true }).fill('2')
  await lessonsView.getByLabel('Chapter title', { exact: true }).fill('Clock Edge Foundations')
  await lessonsView.getByRole('button', { name: 'Apply range', exact: true }).click()

  const lessonPicker = lessonsView.getByRole('combobox', { name: 'Lesson revision', exact: true })
  await expect(lessonPicker.locator('option').filter({ hasText: 'Setup and Hold Windows' })).toHaveCount(0)

  await lessonsView.getByRole('button', { name: 'Generate video', exact: true }).click()
  await expect(genPanel).toBeVisible()
  await expect(genPanel).toContainText('Clock Edge Foundations · Pages 1–2')
  await genPanel.getByLabel('Lesson title', { exact: true }).fill('Clock Edge Foundations')
  await genPanel.getByLabel(/Send only this selection/).check()
  await genPanel.getByRole('button', { name: 'Generate video draft', exact: true }).click()
  await expect(genPanel).toHaveCount(0)

  await expect(lessonsView.locator('section.lesson-citations-review')).toBeVisible({ timeout: 30000 })
  await expect(lessonsView.locator('section.lesson-citations-review .citation-audit-banner.ok')).toContainText('Pages 1–2')

  // Lecture 1, Pages 1-2 -> ONLY Clock Edge Foundations
  await expect(lessonPicker.locator('option').filter({ hasText: 'Clock Edge Foundations' })).toHaveCount(1)
  await expect(lessonPicker.locator('option').filter({ hasText: 'Setup and Hold Windows' })).toHaveCount(0)

  // Lecture 1, Whole document -> BOTH separate lessons appear
  await lessonsView.getByRole('combobox', { name: 'Study selection', exact: true }).selectOption('document')
  await expect(lessonPicker.locator('option').filter({ hasText: 'Setup and Hold Windows' })).toHaveCount(1)
  await expect(lessonPicker.locator('option').filter({ hasText: 'Clock Edge Foundations' })).toHaveCount(1)
  const shot5 = path.join(screenshotsDir, '05-separate-lessons-placement.png')
  await page.screenshot({ path: shot5 })
  screenshots.separate_lessons_placement = shot5

  // Lecture 2 -> NEITHER Lecture 1 lesson appears
  await lessonsView.getByRole('combobox', { name: 'Source', exact: true }).selectOption({ label: lecture2Title })
  await expect(lessonsView.getByRole('heading', { name: 'No lessons for this selection', exact: true })).toBeVisible()
  await expect(lessonPicker).toBeDisabled()

  // Show lessons = All course lessons -> both appear again
  await lessonsView.getByRole('combobox', { name: 'Show lessons', exact: true }).selectOption('all')
  await expect(lessonPicker.locator('option').filter({ hasText: 'Setup and Hold Windows' })).toHaveCount(1)
  await expect(lessonPicker.locator('option').filter({ hasText: 'Clock Edge Foundations' })).toHaveCount(1)
  checks.push('Verified separate-lesson placement: each chapter lesson appears only under its Lecture 1 scope, both coexist under Lecture 1 whole-document view, and neither leaks into Lecture 2.')

  // Step 7: Responsive layout checks on the finished playable video (1600, 1024, 390).
  await lessonsView.getByRole('combobox', { name: 'Show lessons', exact: true }).selectOption('selection')
  await lessonsView.getByRole('combobox', { name: 'Source', exact: true }).selectOption({ label: lecture1Title })
  await lessonsView.getByRole('combobox', { name: 'Study selection', exact: true }).selectOption('chapter')
  await lessonsView.getByLabel('From page', { exact: true }).fill('3')
  await lessonsView.getByLabel('To page', { exact: true }).fill('4')
  await lessonsView.getByLabel('Chapter title', { exact: true }).fill('Setup and Hold Windows')
  await lessonsView.getByRole('button', { name: 'Apply range', exact: true }).click()
  await expect(video).toBeVisible()

  const viewports = [
    { width: 1600, height: 1000, label: 'desktop-1600' },
    { width: 1024, height: 768, label: 'tablet-1024' },
    { width: 390, height: 844, label: 'mobile-390' },
  ]
  const layoutChecks = []
  for (const vp of viewports) {
    await page.setViewportSize({ width: vp.width, height: vp.height })
    if (vp.width < 900) {
      for (const name of ['Close course sidebar', 'Hide study sidebar']) {
        const btn = page.getByRole('button', { name, exact: true })
        if (await btn.isVisible().catch(() => false)) await btn.click()
      }
    }
    const metrics = await page.evaluate(() => ({
      innerWidth: window.innerWidth,
      innerHeight: window.innerHeight,
      docScrollWidth: document.documentElement.scrollWidth,
      docScrollHeight: document.documentElement.scrollHeight,
    }))
    expect(metrics.docScrollWidth).toBeLessThanOrEqual(metrics.innerWidth)
    expect(metrics.docScrollHeight).toBeLessThanOrEqual(metrics.innerHeight)
    layoutChecks.push({ ...vp, ...metrics })
    if (vp.width === 390) {
      await video.scrollIntoViewIfNeeded()
      const shot6 = path.join(screenshotsDir, '06-mobile-playable-video.png')
      await page.screenshot({ path: shot6 })
      screenshots.mobile_playable_video = shot6
    }
  }
  checks.push('Responsive geometry verified with zero document overflow at 1600x1000, 1024x768, and 390x844.')

  expect(pageErrors).toEqual([])
  await writeFile(reportPath, JSON.stringify({
    passed: true,
    checks,
    videoPlayback: videoMeta,
    captionsHttp: vttCheck,
    captionSamples: { start: captionTextAtStart, later: captionTextLater },
    layoutChecks,
    pageErrors,
    screenshots,
  }, null, 2))
  await context.close()
} catch (error) {
  console.error('Browser E2E failed:', error)
  if (page) {
    console.error((await page.locator('.primary-pane').innerText().catch(() => '')).slice(0, 4000))
    await page.screenshot({ path: path.join(screenshotsDir, 'failure.png') }).catch(() => undefined)
  }
  throw error
} finally {
  await browser.close()
}
