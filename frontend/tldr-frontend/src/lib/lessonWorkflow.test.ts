import { describe, expect, it } from 'vitest'
import {
  activeCaptionCue,
  auditRevisionCitations,
  deriveLessonWorkflow,
  formatPageNumbers,
  formatStudyScope,
} from './lessonWorkflow'
import type { Job, Lesson, LessonRevision, ServiceStatus, Source } from '../types'

const lecture1: Source = {
  id: 10,
  course: 1,
  title: 'Lecture 1: Synchronous Signals',
  kind: 'text',
  status: 'ready',
  pages: [
    { id: 101, source: 10, number: 1, text: 'Overview', width: 800, height: 600, regions: [] },
    { id: 102, source: 10, number: 2, text: 'Clock edges', width: 800, height: 600, regions: [] },
    { id: 103, source: 10, number: 3, text: 'Setup margin', width: 800, height: 600, regions: [] },
    { id: 104, source: 10, number: 4, text: 'Hold margin', width: 800, height: 600, regions: [] },
  ],
}

const baseStatus: ServiceStatus = {
  provider: 'gemini',
  model: 'gemini-2.5-flash',
  generation_enabled: true,
  configuration_issues: [],
  quota_paused: false,
  ocr_available: false,
  embedding_enabled: false,
  worker: { running: true, heartbeat: '2026-12-03T00:00:00Z' },
  rendering: { ready: true, manim: true, speech: true, speech_engine: 'espeak-ng', ffmpeg: true },
}

const scopedLesson: Lesson = {
  id: 42,
  course: 1,
  title: 'Setup and Hold Windows',
  study_scope: { source_id: 10, page_ids: [103, 104], label: 'Setup and Hold Windows', kind: 'chapter' },
  revisions: [],
  jobs: [],
}

const draftRevision: LessonRevision = {
  id: 77,
  lesson: 42,
  number: 1,
  format: 'legacy_manim',
  spec: {
    id: 'setup-hold',
    title: 'Setup and Hold Windows',
    target_minutes: 10,
    chapters: [{
      id: 'ch1',
      title: 'Timing Margins',
      scenes: [{
        id: 's1',
        title: 'Setup Window',
        narration: 'Data settles before the rising clock edge.',
        source_refs: ['p103'],
        objects: [{ id: 't1', kind: 'text', label: 'Setup', text: 'Setup' }],
        steps: [{ object_ids: ['t1'], caption: 'Setup margin' }],
      }],
    }],
  },
  citations: [
    { page_id: 103, source_id: 10, source_title: lecture1.title, page_number: 3, quote: 'Setup margin' },
    { page_id: 104, source_id: 10, source_title: lecture1.title, page_number: 4, quote: 'Hold margin' },
  ],
}

describe('lessonWorkflow helpers', () => {
  it('formats contiguous and non-contiguous page numbers cleanly', () => {
    expect(formatPageNumbers([3])).toBe('Page 3')
    expect(formatPageNumbers([3, 4])).toBe('Pages 3–4')
    expect(formatPageNumbers([1, 2, 4, 6, 7])).toBe('Pages 1–2, 4, 6–7')
    const formatted = formatStudyScope(scopedLesson.study_scope, [lecture1])
    expect(formatted.sourceTitle).toBe('Lecture 1: Synchronous Signals')
    expect(formatted.pagesSummary).toBe('Pages 3–4')
    expect(formatted.kindLabel).toBe('Chapter / range')
  })

  it('audits citations strictly against lesson study_scope', () => {
    const clean = auditRevisionCitations(scopedLesson, draftRevision, [lecture1])
    expect(clean.scoped).toBe(true)
    expect(clean.total).toBe(2)
    expect(clean.allInScope).toBe(true)
    expect(clean.citedPageNumbers).toEqual([3, 4])

    const leakedRevision: LessonRevision = {
      ...draftRevision,
      citations: [
        ...draftRevision.citations,
        { page_id: 101, source_id: 10, source_title: lecture1.title, page_number: 1, quote: 'Overview' },
      ],
    }
    const leaked = auditRevisionCitations(scopedLesson, leakedRevision, [lecture1])
    expect(leaked.allInScope).toBe(false)
    expect(leaked.outOfScopeCount).toBe(1)
    expect(leaked.inScopeCount).toBe(2)
  })

  it('surfaces generation failure recovery before any revision exists', () => {
    const failedGen: Job = {
      id: 500,
      course: 1,
      lesson: 42,
      kind: 'lesson',
      status: 'failed',
      progress: 0,
      error: 'Citations must reference only the selected pages.',
    }
    const workflow = deriveLessonWorkflow({
      lesson: scopedLesson,
      revision: undefined,
      jobs: [failedGen],
      status: baseStatus,
      sources: [lecture1],
    })
    expect(workflow.currentStepId).toBe('generate')
    expect(workflow.steps.find((s) => s.id === 'generate')?.state).toBe('error')
    expect(workflow.issueTitle).toBe('Draft generation failed')
    expect(workflow.issueMessage).toContain('selected pages')
    expect(workflow.canRetry).toBe(true)
    expect(workflow.canEditStoryboard).toBe(false)
  })

  it('allows retrying a failed render even when AI generation is disabled and lists missing renderer deps', () => {
    const failedRender: Job = {
      id: 501,
      course: 1,
      lesson: 42,
      kind: 'render',
      status: 'failed',
      progress: 15,
      error: 'Local rendering is unavailable: missing FFmpeg.',
      result: { revision_id: 77 },
    }
    const offlineStatus: ServiceStatus = {
      ...baseStatus,
      generation_enabled: false,
      rendering: { ready: false, manim: true, speech: true, ffmpeg: false },
    }
    const workflow = deriveLessonWorkflow({
      lesson: { ...scopedLesson, revisions: [draftRevision] },
      revision: draftRevision,
      jobs: [failedRender],
      status: offlineStatus,
      sources: [lecture1],
    })
    expect(workflow.currentStepId).toBe('render')
    expect(workflow.steps.find((s) => s.id === 'render')?.state).toBe('error')
    expect(workflow.canRetry).toBe(true)
    expect(workflow.canCheckSetup).toBe(true)
    expect(workflow.missingRendererDeps).toEqual(['FFmpeg'])
  })

  it('advances cleanly from draft review to active render to playable video', () => {
    const reviewWorkflow = deriveLessonWorkflow({
      lesson: { ...scopedLesson, revisions: [draftRevision] },
      revision: draftRevision,
      jobs: [],
      status: baseStatus,
      sources: [lecture1],
    })
    expect(reviewWorkflow.currentStepId).toBe('review')

    const runningRender: Job = {
      id: 502,
      course: 1,
      lesson: 42,
      kind: 'render',
      status: 'running',
      progress: 48,
      result: { revision_id: 77, stage: 'rendering', completed: 0, total: 2, cached: false },
    }
    const renderingWorkflow = deriveLessonWorkflow({
      lesson: { ...scopedLesson, revisions: [draftRevision] },
      revision: draftRevision,
      jobs: [runningRender],
      status: baseStatus,
      sources: [lecture1],
    })
    expect(renderingWorkflow.currentStepId).toBe('render')
    expect(renderingWorkflow.isRenderActive).toBe(true)
    expect(renderingWorkflow.activeJobStage).toContain('Rendering scene 1 of 2')

    const playableRevision: LessonRevision = { ...draftRevision, video_url: '/media/renders/77/lesson.mp4', captions_url: '/media/renders/77/captions.vtt' }
    const playWorkflow = deriveLessonWorkflow({
      lesson: { ...scopedLesson, revisions: [playableRevision] },
      revision: playableRevision,
      jobs: [{ ...runningRender, status: 'complete', progress: 100 }],
      status: baseStatus,
      sources: [lecture1],
    })
    expect(playWorkflow.currentStepId).toBe('play')
    expect(playWorkflow.steps.find((s) => s.id === 'render')?.state).toBe('complete')
    expect(playWorkflow.steps.find((s) => s.id === 'play')?.state).toBe('current')
  })

  it('keeps captions visible across tiny inter-scene gaps and at exact end timestamp', () => {
    const cues = [
      { start_seconds: 0.0, end_seconds: 3.5, text: 'First cue.' },
      { start_seconds: 3.501, end_seconds: 8.69175, text: 'Second cue.' },
      { start_seconds: 8.692, end_seconds: 12.0, text: 'Third cue.' },
    ]
    expect(activeCaptionCue(cues, 0)?.text).toBe('First cue.')
    expect(activeCaptionCue(cues, 3.5005)?.text).toBe('First cue.')
    expect(activeCaptionCue(cues, 8.6918)?.text).toBe('Second cue.')
    expect(activeCaptionCue(cues, 12.0)?.text).toBe('Third cue.')
    expect(activeCaptionCue([], 1.0)).toBeUndefined()
  })
})
