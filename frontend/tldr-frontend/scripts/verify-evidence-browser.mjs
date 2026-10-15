import { chromium, expect as baseExpect } from '@playwright/test'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const expect = baseExpect.configure({ timeout: 20000 })
const output = fileURLToPath(new URL('../../../artifacts/evidence-verification/', import.meta.url))
await mkdir(output, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 }, acceptDownloads: true })
const report = { checks: [], errors: [], externalReviewRequests: [], humanApprovalsCreated: 0 }
page.on('pageerror', error => report.errors.push(error.message))
page.on('request', request => { if (/googleapis|generativelanguage/.test(request.url())) report.externalReviewRequests.push(request.url()) })
let original
const api = 'http://127.0.0.1:8766/api/lessons/9'
try {
  original = await (await page.request.get(`${api}/live-evidence/`)).json()
  if (!original.snapshot) throw new Error('Run install_live_examples to prepare pending evidence first.')
  const map = structuredClone(original.snapshot.evidence_map)
  map.assertions = [{ claim_id: 'containment', scene_id: 'interval', kind: 'timing_interval', output: 'required_start_ps', expected: 9000, unit: 'ps' }]
  const saved = await page.request.post(`${api}/live-evidence/`, { data: { draft_version: original.draft_version, evidence_map: map } })
  if (saved.status() !== 201) throw new Error(await saved.text())
  const bad = await saved.json()
  if (!bad.report.findings.some(finding => finding.code === 'mathematical_assertion') || bad.publication.allowed) throw new Error('Incorrect timing assertion did not block publication.')
  const compile = await page.request.post(`${api}/live-compile/`, { data: { draft_version: original.draft_version } })
  if (compile.status() !== 400) throw new Error('The compile endpoint bypassed missing evidence approval/cache gate.')
  const stale = await page.request.post(`${api}/live-evidence/`, { data: { draft_version: original.draft_version + 1, evidence_map: map } })
  if (stale.status() !== 409) throw new Error('Stale draft update was not rejected.')
  report.checks.push('Real API blocks a wrong 9 ns endpoint, compilation without approval, and stale evidence saves.')

  await page.goto('http://127.0.0.1:5174/?reader=1&course=8')
  await page.locator('.study-selectors select').nth(1).selectOption('9')
  await page.getByRole('tab', { name: 'Script editor', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Claim evidence and review' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Compile lesson', exact: true })).toBeDisabled()
  await expect(page.locator('.evidence-findings')).toContainText('must equal 8000')
  await expect(page.getByRole('button', { name: 'Record human decision', exact: true })).toBeDisabled()
  const source = page.getByRole('textbox', { name: 'Full JSON definition', exact: true })
  const text = await source.inputValue()
  const edited = JSON.parse(text); edited.title += ' — unsaved test'
  await source.fill(JSON.stringify(edited, null, 2))
  await expect(page.getByRole('button', { name: 'Compile lesson', exact: true })).toBeDisabled()
  await source.fill(text)
  report.checks.push('Guided claim/source controls render, incorrect math is visible, and unsaved script/unreviewed evidence cannot compile.')

  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download local review package', exact: true }).click()
  const download = await downloadPromise
  await download.saveAs(`${output}/review-package.json`)
  const packet = JSON.parse(await readFile(`${output}/review-package.json`, 'utf8')).review_package
  if (!packet.prompt || !packet.resolved_evidence?.length || packet.prompt_metadata?.name !== 'review') throw new Error('Downloaded package lacks reviewer instructions or actual evidence.')
  if (report.externalReviewRequests.length) throw new Error('Unexpected external review request.')
  const after = await (await page.request.get(`${api}/live-evidence/`)).json()
  if (after.snapshot.latest_human_review || after.publication.allowed) throw new Error('Package preparation created an approval.')
  report.checks.push('Local package contains candidate/evidence/prompt provenance; no external review request or human approval was made.')
  await page.locator('.evidence-section').filter({ has: page.getByRole('heading', { name: 'Review report', exact: true }) }).screenshot({ path: `${output}/report-desktop.png` })
  await page.setViewportSize({ width: 390, height: 1000 })
  const close = page.getByRole('button', { name: 'Close course sidebar', exact: true })
  if (await close.isVisible()) await close.click()
  await page.locator('.evidence-section').filter({ has: page.getByRole('heading', { name: 'Review report', exact: true }) }).screenshot({ path: `${output}/report-mobile.png` })
  if (await page.evaluate(() => document.documentElement.scrollWidth - innerWidth > 2)) throw new Error('Evidence panel overflows the mobile viewport.')
  report.checks.push('Desktop and mobile review reports render without horizontal page overflow.')
  if (report.errors.length) throw new Error(report.errors.join('\n'))
  report.passed = true
} catch (error) {
  report.passed = false; report.error = String(error); process.exitCode = 1
} finally {
  if (original?.snapshot) {
    const restored = await page.request.post(`${api}/live-evidence/`, { data: { draft_version: original.draft_version, evidence_map: original.snapshot.evidence_map } })
    report.pendingMapRestored = restored.status() === 201
  }
  await writeFile(`${output}/results.json`, JSON.stringify(report, null, 2))
  process.stdout.write(JSON.stringify(report, null, 2) + '\n')
  await browser.close()
}
