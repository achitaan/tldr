import type { Citation, Job, Lesson, LessonRevision, LessonStudyScope, ServiceStatus, Source } from '../types'

export type WorkflowStepId = 'select' | 'generate' | 'review' | 'render' | 'play'
export type WorkflowStepState = 'complete' | 'active' | 'current' | 'error' | 'upcoming'

export type WorkflowStep = {
  id: WorkflowStepId
  number: number
  label: string
  state: WorkflowStepState
}

export type FormattedStudyScope = {
  hasScope: boolean
  sourceTitle: string
  label: string
  kindLabel: string
  pageNumbers: number[]
  pagesSummary: string
}

export type CitationAuditItem = {
  citation: Citation
  inScope: boolean
  sourceTitle: string
  pageNumber: number
}

export type CitationAudit = {
  scoped: boolean
  total: number
  inScopeCount: number
  outOfScopeCount: number
  allInScope: boolean
  citedPageNumbers: number[]
  items: CitationAuditItem[]
}

export type LessonWorkflowState = {
  steps: WorkflowStep[]
  currentStepId: WorkflowStepId
  currentStepSummary: string
  scopeSummary: FormattedStudyScope
  citationAudit: CitationAudit
  activeJob?: Job
  activeJobStage: string
  issueJob?: Job
  issueTitle?: string
  issueMessage?: string
  missingRendererDeps: string[]
  workerStoppedWarning: boolean
  canRetry: boolean
  canResumeQuota: boolean
  canCheckSetup: boolean
  canRequeueRender: boolean
  canEditStoryboard: boolean
  canGenerateAgain: boolean
  canChangeSelection: boolean
  isRenderActive: boolean
}

export type CaptionCue = {
  start_seconds: number
  end_seconds: number
  text: string
  scene_id?: string
}

export function isLessonStudyScope(value: Lesson['study_scope']): value is LessonStudyScope {
  return Boolean(value && typeof value === 'object' && 'source_id' in value && typeof value.source_id === 'number' && Array.isArray(value.page_ids))
}

export function formatPageNumbers(numbers: number[]): string {
  const sorted = [...new Set(numbers.filter((n) => Number.isFinite(n)))].sort((a, b) => a - b)
  if (sorted.length === 0) return ''
  if (sorted.length === 1) return `Page ${sorted[0]}`
  const ranges: string[] = []
  let start = sorted[0]
  let end = sorted[0]
  for (let i = 1; i < sorted.length; i++) {
    if (sorted[i] === end + 1) {
      end = sorted[i]
    } else {
      ranges.push(start === end ? `${start}` : `${start}–${end}`)
      start = sorted[i]
      end = sorted[i]
    }
  }
  ranges.push(start === end ? `${start}` : `${start}–${end}`)
  return `Pages ${ranges.join(', ')}`
}

export function formatStudyScope(scope: Lesson['study_scope'] | undefined, sources: Source[]): FormattedStudyScope {
  if (!isLessonStudyScope(scope)) {
    return {
      hasScope: false,
      sourceTitle: 'Course sources',
      label: 'Course-scoped lesson',
      kindLabel: 'Course selection',
      pageNumbers: [],
      pagesSummary: 'All cited course pages',
    }
  }
  const source = sources.find((entry) => Number(entry.id) === scope.source_id)
  const pageIdSet = new Set(scope.page_ids.map((id) => Number(id)))
  const pageNumbers = source
    ? source.pages.filter((page) => pageIdSet.has(Number(page.id))).map((page) => page.number).sort((a, b) => a - b)
    : []
  const pagesSummary = pageNumbers.length > 0
    ? formatPageNumbers(pageNumbers)
    : `${scope.page_ids.length} selected ${scope.page_ids.length === 1 ? 'page' : 'pages'}`
  const kindLabel = scope.kind === 'document'
    ? 'Document / lecture'
    : scope.kind === 'chapter'
      ? 'Chapter / range'
      : 'Selected pages'
  return {
    hasScope: true,
    sourceTitle: source?.title ?? `Source #${scope.source_id}`,
    label: scope.label,
    kindLabel,
    pageNumbers,
    pagesSummary,
  }
}

export function auditRevisionCitations(
  lesson: Lesson | undefined,
  revision: LessonRevision | undefined,
  sources: Source[],
): CitationAudit {
  const scope = lesson && isLessonStudyScope(lesson.study_scope) ? lesson.study_scope : undefined
  const allowedPages = scope ? new Set(scope.page_ids.map((id) => Number(id))) : undefined
  const citations = revision?.citations ?? []
  const items: CitationAuditItem[] = citations.map((citation) => {
    const source = sources.find((entry) => String(entry.id) === String(citation.source_id))
    const page = source?.pages.find((entry) => String(entry.id) === String(citation.page_id))
    const inScope = !scope || (Number(citation.source_id) === scope.source_id && Boolean(allowedPages?.has(Number(citation.page_id))))
    return {
      citation,
      inScope,
      sourceTitle: citation.source_title || source?.title || `Source #${citation.source_id}`,
      pageNumber: citation.page_number || page?.number || 0,
    }
  })
  const inScopeCount = items.filter((item) => item.inScope).length
  const outOfScopeCount = items.length - inScopeCount
  const citedPageNumbers = [...new Set(items.map((item) => item.pageNumber).filter((n) => n > 0))].sort((a, b) => a - b)
  return {
    scoped: Boolean(scope),
    total: items.length,
    inScopeCount,
    outOfScopeCount,
    allInScope: outOfScopeCount === 0,
    citedPageNumbers,
    items,
  }
}

export function missingRendererDependencies(status: ServiceStatus | undefined): string[] {
  const rendering = status?.rendering
  if (!rendering) return []
  if (rendering.available === false) {
    return [rendering.detail || 'local renderer dependencies']
  }
  if (rendering.ready === false) {
    const missing: string[] = []
    if (rendering.manim === false) missing.push('Manim')
    if (rendering.speech === false) missing.push('local speech (Windows System.Speech or espeak-ng)')
    if (rendering.ffmpeg === false) missing.push('FFmpeg')
    return missing.length ? missing : ['local renderer dependencies']
  }
  return []
}

function sortJobsNewestFirst(jobs: Job[]): Job[] {
  return [...jobs].sort((left, right) => {
    const leftId = Number(left.id)
    const rightId = Number(right.id)
    if (Number.isFinite(leftId) && Number.isFinite(rightId) && leftId !== rightId) return rightId - leftId
    return String(right.updated_at ?? right.created_at ?? '').localeCompare(String(left.updated_at ?? left.created_at ?? ''))
  })
}

function collectLessonJobs(lesson: Lesson | undefined, courseJobs: Job[]): Job[] {
  if (!lesson) return []
  const byId = new Map<string, Job>()
  for (const job of lesson.jobs ?? []) byId.set(String(job.id), job)
  for (const job of courseJobs) {
    if (job.lesson !== undefined && job.lesson !== null && String(job.lesson) === String(lesson.id)) {
      byId.set(String(job.id), job)
    }
  }
  return sortJobsNewestFirst([...byId.values()])
}

function renderJobMatchesRevision(job: Job, revision: LessonRevision | undefined): boolean {
  if (!revision) return true
  const jobRevisionId = job.result?.revision_id
  if (jobRevisionId === undefined || jobRevisionId === null) return true
  return String(jobRevisionId) === String(revision.id)
}

export function describeActiveJobStage(job: Job): string {
  if (job.kind === 'lesson') {
    if (job.status === 'queued') return 'Queued for storyboard draft generation…'
    return job.progress > 0
      ? `Generating source-linked storyboard draft (${Math.round(job.progress)}%)…`
      : 'Generating source-linked storyboard draft…'
  }
  if (job.kind === 'render') {
    if (job.status === 'queued') return 'Queued for local video and caption rendering…'
    const result = job.result ?? {}
    const stage = typeof result.stage === 'string' ? result.stage : undefined
    const completed = typeof result.completed === 'number' ? result.completed : undefined
    const total = typeof result.total === 'number' ? result.total : undefined
    const cached = result.cached === true
    if (stage === 'narration' && completed !== undefined && total && total > 0) {
      return `Synthesizing narration for scene ${Math.min(completed + 1, total)} of ${total}…`
    }
    if (stage === 'rendering' && completed !== undefined && total && total > 0) {
      return `Rendering scene ${Math.min(completed + 1, total)} of ${total}${cached ? ' (cached)' : ''}…`
    }
    if (stage === 'assembling') {
      return 'Assembling MP4 video, audio, and WebVTT captions…'
    }
    return `Rendering video and captions (${Math.round(job.progress)}%)…`
  }
  return `${job.kind}: ${job.status}`
}

export function deriveLessonWorkflow({
  lesson,
  revision,
  jobs,
  status,
  currentScope,
  sources,
}: {
  lesson?: Lesson
  revision?: LessonRevision
  jobs: Job[]
  status?: ServiceStatus
  currentScope?: LessonStudyScope
  sources: Source[]
}): LessonWorkflowState {
  const effectiveScope = lesson && isLessonStudyScope(lesson.study_scope) ? lesson.study_scope : currentScope
  const scopeSummary = formatStudyScope(effectiveScope, sources)
  const citationAudit = auditRevisionCitations(lesson, revision, sources)
  const missingRendererDeps = missingRendererDependencies(status)

  const lessonJobs = collectLessonJobs(lesson, jobs)
  const generationJobs = lessonJobs.filter((job) => job.kind === 'lesson')
  const renderJobs = lessonJobs.filter((job) => job.kind === 'render' && renderJobMatchesRevision(job, revision))
  const latestGenerationJob = generationJobs[0]
  const latestRenderJob = renderJobs[0]

  const isGenerationActive = latestGenerationJob?.status === 'queued' || latestGenerationJob?.status === 'running'
  const isRenderActive = latestRenderJob?.status === 'queued' || latestRenderJob?.status === 'running'
  const hasRevision = Boolean(revision)
  const hasVideo = Boolean(revision?.video_url)

  const activeJob = isRenderActive ? latestRenderJob : isGenerationActive ? latestGenerationJob : undefined
  const activeJobStage = activeJob ? describeActiveJobStage(activeJob) : ''

  let issueJob: Job | undefined
  if (!isRenderActive && hasRevision && !hasVideo && latestRenderJob && ['failed', 'paused', 'cancelled'].includes(latestRenderJob.status)) {
    issueJob = latestRenderJob
  } else if (!isGenerationActive && !hasRevision && latestGenerationJob && ['failed', 'paused', 'cancelled'].includes(latestGenerationJob.status)) {
    issueJob = latestGenerationJob
  } else if (!isGenerationActive && !isRenderActive && !hasVideo && latestGenerationJob && ['failed', 'paused'].includes(latestGenerationJob.status)) {
    issueJob = latestGenerationJob
  }

  let issueTitle: string | undefined
  let issueMessage: string | undefined
  if (issueJob) {
    if (issueJob.kind === 'lesson') {
      issueTitle = issueJob.status === 'paused'
        ? 'Draft generation paused'
        : issueJob.status === 'cancelled'
          ? 'Draft generation cancelled'
          : 'Draft generation failed'
      issueMessage = issueJob.error?.trim() || (issueJob.status === 'paused'
        ? 'Generation is paused due to provider configuration or quota.'
        : issueJob.status === 'cancelled'
          ? 'This draft job was cancelled before a storyboard was created.'
          : 'The storyboard draft could not be generated from the selected pages.')
    } else if (issueJob.kind === 'render') {
      issueTitle = issueJob.status === 'cancelled'
        ? 'Video render cancelled'
        : issueJob.status === 'paused'
          ? 'Video render paused'
          : 'Video render failed'
      issueMessage = issueJob.error?.trim() || (issueJob.status === 'cancelled'
        ? 'Rendering stopped before finishing. Completed scenes stay cached for the next attempt.'
        : 'Local video rendering did not complete. Check renderer dependencies or storyboard details, then retry.')
    }
  }

  const generateState: WorkflowStepState = isGenerationActive
    ? 'active'
    : issueJob?.kind === 'lesson' && !hasRevision
      ? 'error'
      : hasRevision
        ? 'complete'
        : 'upcoming'

  const renderState: WorkflowStepState = hasVideo
    ? 'complete'
    : isRenderActive
      ? 'active'
      : issueJob?.kind === 'render'
        ? 'error'
        : 'upcoming'

  const reviewState: WorkflowStepState = !hasRevision
    ? 'upcoming'
    : hasVideo || isRenderActive || issueJob?.kind === 'render'
      ? 'complete'
      : 'current'

  const playState: WorkflowStepState = hasVideo ? 'current' : 'upcoming'

  const steps: WorkflowStep[] = [
    { id: 'select', number: 1, label: 'Select', state: lesson || scopeSummary.hasScope ? 'complete' : 'current' },
    { id: 'generate', number: 2, label: 'Generate draft', state: generateState },
    { id: 'review', number: 3, label: 'Review citations', state: reviewState },
    { id: 'render', number: 4, label: 'Render video', state: renderState },
    { id: 'play', number: 5, label: 'Play with captions', state: playState },
  ]

  let currentStepId: WorkflowStepId = 'select'
  let currentStepSummary = 'Select a lecture, chapter, or page range to generate a separate lesson.'
  if (hasVideo) {
    currentStepId = 'play'
    currentStepSummary = 'Video and captions are ready to play.'
  } else if (isRenderActive) {
    currentStepId = 'render'
    currentStepSummary = activeJobStage
  } else if (issueJob?.kind === 'render') {
    currentStepId = 'render'
    currentStepSummary = `${issueTitle}: recover below to finish rendering.`
  } else if (isGenerationActive) {
    currentStepId = 'generate'
    currentStepSummary = activeJobStage
  } else if (issueJob?.kind === 'lesson' && !hasRevision) {
    currentStepId = 'generate'
    currentStepSummary = `${issueTitle}: review the error and choose a recovery action below.`
  } else if (hasRevision) {
    currentStepId = 'review'
    currentStepSummary = citationAudit.scoped && citationAudit.allInScope && citationAudit.total > 0
      ? `Draft ready: review its ${citationAudit.total} in-scope ${citationAudit.total === 1 ? 'citation' : 'citations'}, then render the video.`
      : 'Draft ready: review the storyboard and citations, then render the video.'
  }

  const workerStoppedWarning = Boolean(
    activeJob?.status === 'queued'
    && typeof status?.worker === 'object'
    && status.worker !== null
    && status.worker.running === false,
  )

  const canRetry = Boolean(
    issueJob
    && (issueJob.status === 'failed' || issueJob.status === 'paused')
    && (issueJob.kind === 'render' || status?.generation_enabled),
  )
  const canResumeQuota = Boolean(issueJob?.kind === 'lesson' && status?.quota_paused)
  const canCheckSetup = Boolean(
    (issueJob?.kind === 'lesson' && !status?.generation_enabled)
    || (issueJob?.kind === 'render' && missingRendererDeps.length > 0),
  )
  const canRequeueRender = Boolean(issueJob?.kind === 'render' && issueJob.status === 'cancelled' && hasRevision)
  const canEditStoryboard = hasRevision
  const canGenerateAgain = Boolean(issueJob?.kind === 'lesson' && issueJob.status === 'cancelled' && !hasRevision)
  const canChangeSelection = Boolean(issueJob)

  return {
    steps,
    currentStepId,
    currentStepSummary,
    scopeSummary,
    citationAudit,
    activeJob,
    activeJobStage,
    issueJob,
    issueTitle,
    issueMessage,
    missingRendererDeps,
    workerStoppedWarning,
    canRetry,
    canResumeQuota,
    canCheckSetup,
    canRequeueRender,
    canEditStoryboard,
    canGenerateAgain,
    canChangeSelection,
    isRenderActive,
  }
}

export function activeCaptionCue(cues: CaptionCue[], time: number): CaptionCue | undefined {
  if (!cues.length) return undefined
  const safeTime = Number.isFinite(time) ? Math.max(0, time) : 0
  const exact = cues.find((cue) => safeTime >= cue.start_seconds && safeTime < cue.end_seconds)
  if (exact) return exact
  if (safeTime < cues[0].start_seconds) return cues[0]
  const last = cues[cues.length - 1]
  if (safeTime >= last.start_seconds) return last
  let fallback: CaptionCue | undefined
  for (const cue of cues) {
    if (cue.start_seconds <= safeTime) fallback = cue
    else break
  }
  return fallback ?? cues[0]
}
