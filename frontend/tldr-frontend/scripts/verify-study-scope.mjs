import { chromium, expect } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const root = 'http://127.0.0.1:5174'
const output = fileURLToPath(new URL('../../../artifacts/study-scope-browser/', import.meta.url))
await mkdir(output, { recursive: true })
const sourceData = await fetch(`${root}/api/sources/?course=8`).then(response => response.json())
const originalLessons = await fetch(`${root}/api/lessons/?course=8`).then(response => response.json())
const firstSource = sourceData.find(item => item.id === 12)
const slide22 = firstSource.pages.find(item => item.number === 22).id
const slide26 = firstSource.pages.find(item => item.number === 26).id
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const report = [], errors = []
let currentPage

async function open(course, enabled = false) {
  const context = await browser.newContext({ viewport: { width: 1600, height: 1000 } })
  const state = { lessons: structuredClone(originalLessons), jobs: [], requests: [] }
  const template = originalLessons.find(item => item.revisions.some(revision => revision.format === 'legacy_manim'))
  const scoped = (id,title,page) => ({ ...structuredClone(template), id, title, study_scope:{source_id:12,page_ids:[page],label:title,kind:'chapter'}, revisions:template.revisions.filter(revision => revision.format === 'legacy_manim').slice(-1).map(revision => ({...revision,id:id+100,lesson:id})) })
  state.lessons.push(scoped(9001,'Chapter A — setup',slide22),scoped(9002,'Chapter B — hold',slide26))
  await context.route('**/api/**', async route => {
    const request = route.request(), path = new URL(request.url()).pathname
    const json = value => route.fulfill({ json: value })
    if (path === '/api/status/') {
      const response = await route.fetch()
      const status = await response.json()
      return json({...status,generation_enabled:enabled,configuration_issues:enabled?[]:['GEMINI_API_KEY is not configured (mocked test state).']})
    }
    if (path === '/api/lessons/' && request.method() === 'GET' && new URL(request.url()).searchParams.get('course') === '8') return json(state.lessons)
    if (path === '/api/jobs/' && new URL(request.url()).searchParams.get('course') === '8') return json(state.jobs)
    if (path === '/api/lessons/' && request.method() === 'POST') {
      const body = request.postDataJSON()
      expect([10,15,20]).toContain(body.target_minutes)
      state.requests.push(body)
      if (!enabled) return route.fulfill({status:503,json:{detail:'Generation unavailable'}})
      const lesson = {id:9100+state.requests.length,course:8,title:body.title,study_scope:body.study_scope,revisions:[],jobs:[]}
      const job = {id:9200+state.requests.length,lesson:lesson.id,course:8,kind:'lesson',status:'queued',progress:0,result:{}}
      lesson.jobs.push(job)
      state.jobs.push(job)
      state.lessons.push(lesson)
      return json({...lesson,job})
    }
    if (request.method() !== 'GET') return route.fulfill({status:409,json:{detail:`Test write blocked: ${path}`}})
    return route.continue()
  })
  const page = await context.newPage()
  currentPage = page
  page.on('pageerror', error => errors.push(error.message))
  page.setDefaultTimeout(15000)
  await page.goto(`${root}/?reader=1&course=${course}`)
  await expect(page.locator('.workspace-nav')).toBeVisible()
  const notes = page.locator('.notes-view')
  return {context,page,notes,state}
}

try {
  {
    const {context,page,notes,state} = await open(11)
    await expect(notes.locator('.notes-original-fallback')).toBeVisible()
    await expect(notes.locator('.notes-original-fallback .katex')).toHaveCount(4)
    await expect(notes.locator('.math-invalid')).toHaveCount(0)
    await expect(notes).toContainText('no accepted structured notes')
    await page.screenshot({path:`${output}/math-original-rendered.png`})
    await notes.getByRole('button',{name:'Open original',exact:true}).click()
    await expect(page.locator('.notes-view .source-workspace')).toBeVisible()
    expect(state.requests).toHaveLength(0)
    report.push('Math Notes with no accepted revision render four original equations, including fraction and matrix; Original remains available.')
    await context.close()
  }
  {
    const {context,page,notes,state} = await open(8)
    await expect(notes.locator('.notes-coverage')).toContainText('2 of 52')
    await page.locator('.outline-source.selected .outline-pages button').nth(21).click()
    await expect(notes.getByRole('combobox',{name:'Study selection',exact:true})).toHaveValue('pages')
    await expect(notes.locator('.notes-coverage')).toContainText('1 of 1')
    await expect(notes.locator('#note-ece-hold')).toHaveCount(0)
    await expect(notes.locator('#note-ece-arrival-text')).toBeVisible()
    await page.locator('.outline-source.selected .outline-pages button').nth(0).click()
    await expect(notes).toContainText('No accepted structured notes cover this scope')
    await expect(notes.locator('#note-ece-arrival-text')).toHaveCount(0)
    await page.screenshot({path:`${output}/slide-original-fallback.png`})
    await page.locator('.workspace-nav').getByRole('button',{name:'Lessons',exact:true}).click()
    await page.getByRole('button',{name:'Generate video',exact:true}).click()
    const generate = page.locator('.lesson-generation-panel')
    await expect(generate).toContainText('AI generation is unavailable')
    await expect(generate).toContainText('GEMINI_API_KEY')
    await expect(generate.getByRole('button',{name:'Generate video draft',exact:true})).toBeDisabled()
    expect(state.requests).toHaveLength(0)
    report.push('Slide clicks update Notes coverage and never display unrelated accepted slides; disabled generation shows its actual setup requirements without writes.')
    await context.close()
  }
  {
    const {context,page,notes} = await open(8)
    await page.locator('.outline-source.selected .outline-pages button').nth(21).click()
    await expect(notes.locator('.notes-coverage')).toContainText('1 of 1')
    await notes.locator('.notes-authoring-actions summary').click()
    await notes.getByRole('button',{name:'Correct notes',exact:true}).click()
    const field = notes.locator('.note-block-editor textarea').first()
    await field.fill('Unsaved selected-slide heading')
    await field.blur()
    await notes.getByRole('button',{name:'Original',exact:true}).click()
    let confirmations = 0
    page.on('dialog',async dialog => {confirmations++; await dialog.dismiss()})
    await notes.getByRole('button',{name:'Next page',exact:true}).click()
    await expect(notes.locator('.page-stepper')).toContainText('Page 22 of 52')
    expect(confirmations).toBe(1)
    await notes.getByRole('button',{name:'Notes',exact:true}).click()
    await expect(field).toHaveValue('Unsaved selected-slide heading')
    report.push('Cancelling Original page navigation preserves the exact unsaved Notes correction and selected slide.')
    await context.close()
  }
  {
    const {context,page,state} = await open(8,true)
    await page.locator('.workspace-nav').getByRole('button',{name:'Lessons',exact:true}).click()
    const lessons = page.locator('.video-view')
    await lessons.getByRole('combobox',{name:'Study selection',exact:true}).selectOption('chapter')
    await lessons.getByLabel('From page',{exact:true}).fill('22')
    await lessons.getByLabel('To page',{exact:true}).fill('22')
    await lessons.getByLabel('Chapter title',{exact:true}).fill('Setup chapter')
    await lessons.getByRole('button',{name:'Apply range',exact:true}).click()
    const picker = lessons.getByRole('combobox',{name:'Lesson revision',exact:true})
    await expect(picker.locator('option').filter({hasText:'Chapter A — setup'})).toHaveCount(1)
    await expect(picker.locator('option').filter({hasText:'Chapter B — hold'})).toHaveCount(0)
    await lessons.getByRole('button',{name:'Generate video',exact:true}).click()
    const generate = lessons.locator('.lesson-generation-panel')
    await expect(generate).toContainText('Setup chapter · pages 22')
    await generate.getByLabel('Lesson title',{exact:true}).fill('Setup lecture video')
    await expect(generate.getByRole('button',{name:'Generate video draft',exact:true})).toBeDisabled()
    await generate.getByLabel(/Send only this selection/).check()
    await generate.getByRole('button',{name:'Generate video draft',exact:true}).click()
    await expect.poll(()=>state.requests.length).toBe(1)
    expect(state.requests[0].study_scope).toEqual({source_id:12,page_ids:[slide22],label:'Setup chapter',kind:'chapter'})
    await expect(generate).toHaveCount(0)
    await lessons.getByLabel('From page',{exact:true}).fill('26')
    await lessons.getByLabel('To page',{exact:true}).fill('26')
    await lessons.getByLabel('Chapter title',{exact:true}).fill('Hold chapter')
    await lessons.getByRole('button',{name:'Apply range',exact:true}).click()
    await expect(picker.locator('option').filter({hasText:'Chapter B — hold'})).toHaveCount(1)
    await expect(picker.locator('option').filter({hasText:'Setup lecture video'})).toHaveCount(0)
    await lessons.getByRole('button',{name:'Generate video',exact:true}).click()
    await generate.getByLabel('Lesson title',{exact:true}).fill('Hold lecture video')
    await generate.getByLabel(/Send only this selection/).check()
    await generate.getByRole('button',{name:'Generate video draft',exact:true}).click()
    await expect.poll(()=>state.requests.length).toBe(2)
    expect(state.requests[1].study_scope.page_ids).toEqual([slide26])
    expect(state.lessons.filter(lesson=>['Setup lecture video','Hold lecture video'].includes(lesson.title))).toHaveLength(2)
    await lessons.getByRole('combobox',{name:'Show lessons',exact:true}).selectOption('all')
    await expect(picker.locator('option').filter({hasText:'Setup lecture video'})).toHaveCount(1)
    await expect(picker.locator('option').filter({hasText:'Hold lecture video'})).toHaveCount(1)
    await page.screenshot({path:`${output}/separate-chapter-lessons.png`})
    await page.setViewportSize({width:390,height:844})
    for(const name of ['Close course sidebar','Hide study sidebar']) {const close=page.getByRole('button',{name,exact:true}); if(await close.isVisible()) await close.click()}
    await lessons.getByRole('button',{name:'Generate video',exact:true}).click()
    await expect(generate).toBeVisible()
    await generate.getByLabel('Lesson title',{exact:true}).scrollIntoViewIfNeeded()
    const viewport = await page.evaluate(()=>({width:innerWidth,height:innerHeight,docWidth:document.documentElement.scrollWidth,docHeight:document.documentElement.scrollHeight}))
    expect(viewport.docWidth).toBeLessThanOrEqual(viewport.width)
    expect(viewport.docHeight).toBeLessThanOrEqual(viewport.height)
    await page.screenshot({path:`${output}/mobile-generation.png`})
    report.push('Two distinct chapter generations send exact page identities and remain separate lessons; scoped and whole-course pickers both work (mocked provider).')
    await context.close()
  }
  expect(errors).toEqual([])
  await writeFile(`${output}/report.json`,JSON.stringify({passed:report,browserErrors:errors,realProviderCalls:false},null,2))
  console.log(JSON.stringify({passed:report,browserErrors:errors},null,2))
} catch(error) {
  console.error((await currentPage?.locator('.primary-pane').innerText().catch(()=>''))?.slice(0,5000))
  await currentPage?.screenshot({path:`${output}/failure.png`}).catch(()=>undefined)
  throw error
} finally {await browser.close()}
