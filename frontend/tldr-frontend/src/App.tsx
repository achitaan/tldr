import { shortSourceReferences } from './shorts/sourceReferences'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  IconActivity,
  IconBook2,
  IconBooks,
  IconChevronLeft,
  IconDownload,
  IconFileText,
  IconLayoutSidebarLeftCollapse,
  IconMovie,
  IconPlus,
  IconTrash,
  IconWifiOff,
} from './icons'
import { ChatPanel, type ChatAttachmentRequest } from './components/ChatPanel'
import { JobsPanel } from './components/JobsPanel'
import { LessonStudio } from './components/LessonStudio'
import { SourceWorkspace } from './components/SourceWorkspace'
import { StudyTools } from './components/StudyTools'
import { AddSource } from './components/AddSource'
import { ConfirmDialog } from './components/ConfirmDialog'
import { LiveStudyWorkspace } from './study/LiveStudyWorkspace'
import { NotesWorkspace } from './study/NotesWorkspace'
import { SourceScopePicker } from './components/SourceScopePicker'
import { GenerateLessonPanel } from './components/GenerateLessonPanel'
import { documentScope, lessonMatchesScope, resolveStudyScope, type ReadingScope } from './lib/studyScope'
import { studyApi } from './study/api'
import type { ContentRevision, LiveDefinition, LiveRevision } from './study/types'
import { SampleReels } from './shorts/SampleReels'
import { ShortsWorkspace } from './shorts/ShortsWorkspace'
import type { MakeShortsContext, ShortBinding, ShortRevision } from './shorts/types'
import { StudySidebar, type StudySidebarTab, type ReadingSelection } from './components/NotesMargin'
import { TextbookOutline } from './components/TextbookOutline'
import { CourseSidebar } from './components/CourseSidebar'
import type { SceneReferences } from './lib/sceneSources'
import { api, loadCourseBundle } from './lib/api'
import { bundleForDemoCourse, demoCourses, demoStatus } from './data/demo'
import type { CitationTarget, Course, CourseBundle, Id, Job, Lesson, LessonRevision, Region, ServiceStatus, Source } from './types'

const demoMode = new URLSearchParams(window.location.search).get('demo') === '1'
  || import.meta.env.VITE_DEMO_MODE === 'true'
const initialCourse = new URLSearchParams(window.location.search).get('course')
const initialRevisionText = new URLSearchParams(window.location.search).get('revision')
const initialRevision = initialRevisionText && /^\d+$/.test(initialRevisionText) && Number.isSafeInteger(Number(initialRevisionText)) && Number(initialRevisionText) > 0
  ? Number(initialRevisionText) : undefined

const emptyBundle: CourseBundle = { sources: [], conversations: [], lessons: [], jobs: [], studyItems: [] }
type WorkspaceTab = 'notes' | 'lessons' | 'shorts' | 'study'
type LessonOption = { key: string; format: 'legacy_manim' | 'live_scene_v1'; lessonId: Id; revisionId?: Id; title: string; revisionNumber?: number }

export default function App() {
  const [courses, setCourses] = useState<Course[]>(demoMode ? demoCourses : [])
  const [activeCourseId, setActiveCourseId] = useState<Course['id'] | undefined>(demoMode ? demoCourses[0].id : undefined)
  const [status, setStatus] = useState<ServiceStatus | undefined>(demoMode ? demoStatus : undefined)
  const [loading, setLoading] = useState(!demoMode)
  const [error, setError] = useState<string | undefined>()
  const [online, setOnline] = useState(navigator.onLine)
  const [narrow, setNarrow] = useState(() => window.matchMedia('(max-width: 899px)').matches)
  const [railOpen, setRailOpen] = useState(() => {
    try {
      const saved = localStorage.getItem('tldr-sidebar-open')
      if (saved === 'true' || saved === 'false') return saved === 'true'
    } catch { /* Use the viewport default when storage is unavailable. */ }
    return !window.matchMedia('(max-width: 899px)').matches
  })
  const railToggleRef = useRef<HTMLButtonElement>(null)
  const closeSidebar = useCallback(() => {
    setRailOpen(false)
    window.requestAnimationFrame(() => railToggleRef.current?.focus())
  }, [])
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    try { return localStorage.getItem('tldr-theme') === 'dark' ? 'dark' : 'light' }
    catch { return 'light' }
  })
  const [notice, setNotice] = useState<string | undefined>()
  const [workspaceDirty, setWorkspaceDirty] = useState(false)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document.documentElement.style.colorScheme = theme
    try { localStorage.setItem('tldr-theme', theme) } catch { /* Keep the session usable when storage is unavailable. */ }
  }, [theme])

  useEffect(() => {
    const syncAppearance = (event: StorageEvent) => {
      if (event.key === 'tldr-theme' && (event.newValue === 'light' || event.newValue === 'dark')) setTheme(event.newValue)
    }
    window.addEventListener('storage', syncAppearance)
    return () => window.removeEventListener('storage', syncAppearance)
  }, [])

  useEffect(() => {
    try { localStorage.setItem('tldr-sidebar-open', String(railOpen)) } catch { /* Session state still works. */ }
  }, [railOpen])

  useEffect(() => {
    const query = window.matchMedia('(max-width: 899px)')
    const update = () => setNarrow(query.matches)
    query.addEventListener('change', update)
    return () => query.removeEventListener('change', update)
  }, [])

  useEffect(() => {
    const closeMenu = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented) return
      const menu = Array.from(document.querySelectorAll<HTMLDetailsElement>('details[open]')).find((element) => element.getClientRects().length && (element.matches('.course-more, .source-actions-menu') || element.contains(document.activeElement)))
      const modal = Array.from(document.querySelectorAll<HTMLElement>('[role="dialog"], [role="alertdialog"], dialog[open]')).find((element) => element.getClientRects().length)
      if (modal && (!menu || !modal.contains(menu))) return
      if (menu) { menu.open = false; menu.querySelector('summary')?.focus(); event.preventDefault(); event.stopPropagation() }
    }
    document.addEventListener('keydown', closeMenu, true)
    return () => document.removeEventListener('keydown', closeMenu, true)
  }, [])

  useEffect(() => {
    const onOnline = () => setOnline(true)
    const onOffline = () => setOnline(false)
    window.addEventListener('online', onOnline)
    window.addEventListener('offline', onOffline)
    return () => {
      window.removeEventListener('online', onOnline)
      window.removeEventListener('offline', onOffline)
    }
  }, [])

  useEffect(() => {
    if (demoMode) return
    const controller = new AbortController()
    let current = true
    setLoading(true)
    Promise.all([api.courses(controller.signal), api.status(controller.signal)])
      .then(([nextCourses, nextStatus]) => {
        if (!current) return
        setCourses(nextCourses)
        setStatus(nextStatus)
        setActiveCourseId((selected) => selected ?? nextCourses.find((course) => String(course.id) === initialCourse)?.id ?? nextCourses[0]?.id)
        setError(undefined)
      })
      .catch((nextError) => {
        if (current && nextError instanceof Error && nextError.name !== 'AbortError') setError(nextError.message)
      })
      .finally(() => { if (current) setLoading(false) })
    return () => {
      current = false
      controller.abort()
    }
  }, [])

  useEffect(() => {
    if (!notice) return
    const timer = window.setTimeout(() => setNotice(undefined), 5000)
    return () => window.clearTimeout(timer)
  }, [notice])

  const activeCourse = courses.find((course) => course.id === activeCourseId)

  const createCourse = async (name: string) => {
    if (demoMode) {
      setNotice('The public demo does not create or save courses.')
      return
    }
    if (activeCourseId !== undefined && workspaceDirty && !window.confirm('Discard the unsaved workspace draft and create a new course?')) return
    try {
      const created = await api.createCourse({ name, description: '' })
      setCourses((items) => [...items, created])
      setActiveCourseId(created.id)
      if (narrow) closeSidebar()
    } catch (nextError) {
      setNotice(nextError instanceof Error ? nextError.message : 'Course could not be created.')
    }
  }

  if (loading) return <AppLoading />

  return (
    <div className={`app-shell theme-${theme} ${railOpen ? '' : 'rail-collapsed'}`}>
      <a className="skip-link" href="#main-workspace">Skip to workspace</a>

      <div className="app-main">
        <header className="topbar">
          <div className="topbar-left">
            <button ref={railToggleRef} className="icon-button rail-toggle" type="button" disabled={!activeCourse} aria-controls="course-outline" aria-label={railOpen ? 'Collapse course sidebar' : 'Expand course sidebar'} aria-expanded={railOpen} onClick={() => setRailOpen((value) => !value)}>
              {railOpen ? <IconLayoutSidebarLeftCollapse size={20} /> : <IconChevronLeft size={20} />}
            </button>
            <span className="topbar-brand" aria-label="TLDR home">TLDR</span>
            <div><strong>{activeCourse?.name ?? 'TLDR study workspace'}</strong><span>{activeCourse?.description || 'Local, visual, and grounded in your sources.'}</span></div>
          </div>
          <div className="topbar-status">
            <div className="theme-options" role="group" aria-label="Appearance">
              <button type="button" aria-pressed={theme === 'light'} onClick={() => setTheme('light')}>Light</button>
              <button type="button" aria-pressed={theme === 'dark'} onClick={() => setTheme('dark')}>Dark</button>
            </div>
            {!online && <span className="offline-badge"><IconWifiOff size={15} aria-hidden="true" /> Offline</span>}
            {demoMode && <span className="demo-badge">Public demo. No API or uploads.</span>}
            {!demoMode && status && <span className={status.generation_enabled ? 'service-badge ready' : 'service-badge'}>{status.generation_enabled ? `${status.provider} configured` : 'Local tools only'}</span>}
          </div>
        </header>

        {error && !activeCourse ? (
          <ServiceError message={error} />
        ) : !activeCourse ? (
          <FirstCourse onCreate={(name) => void createCourse(name)} />
        ) : (
          <CourseWorkspace key={String(activeCourse.id)} course={activeCourse} courses={courses} sidebarOpen={railOpen} narrow={narrow} onCloseSidebar={closeSidebar} status={status} demo={demoMode} onDirtyChange={setWorkspaceDirty} onSelectCourse={(id) => { if (id === activeCourse.id) return; if (workspaceDirty && !window.confirm('Discard unsaved notes or lesson work and switch courses?')) return; setWorkspaceDirty(false); setActiveCourseId(id); if (narrow) closeSidebar() }} onCreateCourse={(name) => void createCourse(name)} onStatusChange={setStatus} onNotice={setNotice} onCourseDeleted={() => {
            const remaining = courses.filter((entry) => entry.id !== activeCourse.id)
            setCourses(remaining)
            setActiveCourseId(remaining[0]?.id)
          }} />
        )}
      </div>
      {notice && <div className="toast" role="status">{notice}</div>}
    </div>
  )
}

function CourseWorkspace({ course, courses, sidebarOpen, narrow, onCloseSidebar, status, demo, onSelectCourse, onCreateCourse, onStatusChange, onNotice, onCourseDeleted, onDirtyChange }: { course: Course; courses: Course[]; sidebarOpen: boolean; narrow: boolean; onCloseSidebar: () => void; status?: ServiceStatus; demo: boolean; onSelectCourse: (id: Course['id']) => void; onCreateCourse: (name: string) => void; onStatusChange: (status: ServiceStatus) => void; onNotice: (message: string) => void; onCourseDeleted: () => void; onDirtyChange: (dirty: boolean) => void }) {
  const [bundle, setBundle] = useState<CourseBundle>(demo ? bundleForDemoCourse(course.id) : emptyBundle)
  const [loading, setLoading] = useState(!demo)
  const [error, setError] = useState<string>()
  const [tab, setTab] = useState<WorkspaceTab>(new URLSearchParams(window.location.search).get('tab') === 'shorts' ? 'shorts' : initialRevision !== undefined && String(course.id) === initialCourse ? 'lessons' : 'notes')
  const [notesMode, setNotesMode] = useState<'notes' | 'original'>('notes')
  const [showJobs, setShowJobs] = useState(false)
  const [chatOpen, setChatOpen] = useState(() => !narrow)
  const [marginTab, setMarginTab] = useState<StudySidebarTab>('sources')
  const [readingSelection, setReadingSelection] = useState<ReadingSelection>()
  const [readingScope, setReadingScope] = useState<ReadingScope>(documentScope)
  const [scopeNotes, setScopeNotes] = useState<ContentRevision[]>([])
  const [showAllLessons, setShowAllLessons] = useState(initialRevision !== undefined)
  const [generationOpen, setGenerationOpen] = useState(false)
  const [addingSource, setAddingSource] = useState(false)
  const [sourceNavigation, setSourceNavigation] = useState<{ sourceId: CourseBundle['sources'][number]['id']; pageIndex: number }>()
  const [selectedRegionIds, setSelectedRegionIds] = useState<Region['id'][]>([])
  const [citationTarget, setCitationTarget] = useState<CitationTarget>()
  const [attachmentRequest, setAttachmentRequest] = useState<ChatAttachmentRequest>()
  const [sceneReferences, setSceneReferences] = useState<SceneReferences>()
  const [visibleShort, setVisibleShort] = useState<ShortRevision>()
  const [shortReferences, setShortReferences] = useState<SceneReferences>()
  const [focusRevisionId, setFocusRevisionId] = useState<string | number | undefined>(initialRevision)
  const [focusContentRevisionId, setFocusContentRevisionId] = useState<number>()
  const [activeNoteRevisionId, setActiveNoteRevisionId] = useState<number>()
  const [notesLiveRevision, setNotesLiveRevision] = useState<LiveRevision>()
  const [selectedLessonKey, setSelectedLessonKey] = useState('')
  const [lessonSeekBinding, setLessonSeekBinding] = useState<{ revisionId: number; segmentId: string; sequence: number }>()
  const [lessonAuthoring, setLessonAuthoring] = useState(false)
  const [shortsContext, setShortsContext] = useState<MakeShortsContext>()
  const [shortsRefreshKey, setShortsRefreshKey] = useState(0)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [notesDirty, setNotesDirty] = useState(false)
  const [sourceDirty, setSourceDirty] = useState(false)
  const [legacyDirty, setLegacyDirty] = useState(false)
  const [liveDirty, setLiveDirty] = useState(false)
  const [shortsDirty, setShortsDirty] = useState(false)
  const attachmentSequence = useRef(0)
  const lessonSeekSequence = useRef(0)
  const bundleRef = useRef(bundle)
  const viewRefs = useRef<Record<WorkspaceTab, HTMLDivElement | null>>({ notes: null, lessons: null, shorts: null, study: null })
  const viewScroll = useRef<Record<WorkspaceTab, number>>({ notes: 0, lessons: 0, shorts: 0, study: 0 })
  const anyDirty = notesDirty || sourceDirty || legacyDirty || liveDirty || shortsDirty
  const lessonDirty = legacyDirty || liveDirty

  useEffect(() => { onDirtyChange(anyDirty) }, [anyDirty, onDirtyChange])
  useEffect(() => () => onDirtyChange(false), [onDirtyChange])

  const activateTab = (nextTab: WorkspaceTab) => {
    if (narrow) setChatOpen(false)
    if (nextTab === tab) return
    const currentView = viewRefs.current[tab]
    if (currentView) viewScroll.current[tab] = currentView.scrollTop
    setTab(nextTab)
    window.requestAnimationFrame(() => {
      const nextView = viewRefs.current[nextTab]
      if (nextView) nextView.scrollTop = viewScroll.current[nextTab]
    })
  }

  const attachToTutor = (attachment: Omit<ChatAttachmentRequest, 'id'>) => {
    setAttachmentRequest({ ...attachment, id: ++attachmentSequence.current })
    setMarginTab('tutor')
    setChatOpen(true)
  }

  const load = useCallback((signal: AbortSignal) => loadCourseBundle(course.id, signal), [course.id])
  useEffect(() => {
    if (demo) {
      const next = bundleForDemoCourse(course.id)
      bundleRef.current = next
      setBundle(next)
      return
    }
    const controller = new AbortController()
    let current = true
    setLoading(true)
    setError(undefined)
    load(controller.signal).then((next) => {
      if (!current) return
      bundleRef.current = next
      setBundle(next)
    }).catch((nextError) => {
      if (current && nextError instanceof Error && nextError.name !== 'AbortError') setError(nextError.message)
    }).finally(() => { if (current) setLoading(false) })
    return () => { current = false; controller.abort() }
  }, [course.id, demo, load])

  const selectedSource = bundle.sources.find((source) => source.id === readingSelection?.sourceId) ?? bundle.sources[0]
  const studyScope = useMemo(() => resolveStudyScope(selectedSource, readingScope), [selectedSource, readingScope])
  const selectedNotesPageIds = useMemo(() => readingScope.mode === 'document' ? undefined : studyScope?.page_ids ?? [], [readingScope.mode, studyScope])
  useEffect(() => {
    setScopeNotes([])
    if (!selectedSource || demo) return
    const controller = new AbortController()
    studyApi.contentRevisions(Number(selectedSource.id), controller.signal).then(items => { if (!controller.signal.aborted) setScopeNotes(items) }).catch(() => undefined)
    return () => controller.abort()
  }, [selectedSource?.id, demo]) // eslint-disable-line react-hooks/exhaustive-deps
  const scopeLessons = useMemo(() => showAllLessons ? bundle.lessons : bundle.lessons.filter(lesson => lessonMatchesScope(lesson, studyScope, scopeNotes)), [showAllLessons, bundle.lessons, studyScope, scopeNotes])

  const allLessonOptions = useMemo<LessonOption[]>(() => bundle.lessons.flatMap<LessonOption>((lesson) => {
    if (!lesson.revisions.length) {
      const format = lesson.jobs?.some(job => job.kind === 'lesson')
        || bundle.jobs.some(job => job.kind === 'lesson' && String(job.lesson) === String(lesson.id))
        ? 'legacy_manim' as const
        : 'live_scene_v1' as const
      return [{ key: format + ':' + lesson.id + ':draft', format, lessonId: lesson.id, title: lesson.title }]
    }
    return lesson.revisions.map((revision) => {
      const format = revision.format ?? 'legacy_manim'
      return { key: format + ':' + lesson.id + ':' + revision.id, format, lessonId: lesson.id, revisionId: revision.id, title: lesson.title, revisionNumber: revision.number }
    })
  }), [bundle.jobs, bundle.lessons])
  const lessonOptions = useMemo(() => allLessonOptions.filter(option => scopeLessons.some(lesson => String(lesson.id) === String(option.lessonId))), [allLessonOptions, scopeLessons])

  const noteLiveCandidate = useMemo(() => {
    if (activeNoteRevisionId === undefined) return undefined
    return bundle.lessons.flatMap((lesson) => lesson.revisions.flatMap((revision) => {
      const definition = (revision as LessonRevision & { live_definition?: LiveDefinition | null }).live_definition
      const revisionId = Number(revision.id)
      const lessonId = Number(lesson.id)
      if (revision.format !== 'live_scene_v1' || !definition?.bindings.some((binding) => binding.content_revision_id === activeNoteRevisionId) || !Number.isFinite(revisionId) || !Number.isFinite(lessonId)) return []
      return [{ lessonId, revisionId }]
    })).sort((left, right) => right.revisionId - left.revisionId)[0]
  }, [activeNoteRevisionId, bundle.lessons])
  const noteLiveCandidateId = noteLiveCandidate?.revisionId
  const noteLiveCandidateLessonId = noteLiveCandidate?.lessonId

  useEffect(() => {
    setNotesLiveRevision(undefined)
    if (demo || activeNoteRevisionId === undefined || noteLiveCandidateId === undefined || noteLiveCandidateLessonId === undefined) return
    const controller = new AbortController()
    studyApi.liveRevision(noteLiveCandidateId, controller.signal).then((revision) => {
      if (controller.signal.aborted) return
      const explicitlyBound = revision.id === noteLiveCandidateId
        && revision.lesson === noteLiveCandidateLessonId
        && revision.live_definition.bindings.some((binding) => binding.content_revision_id === activeNoteRevisionId)
      if (explicitlyBound) setNotesLiveRevision(revision)
    }).catch((nextError) => {
      if (!controller.signal.aborted && nextError instanceof Error && nextError.name !== 'AbortError') onNotice(nextError.message)
    })
    return () => controller.abort()
  }, [activeNoteRevisionId, demo, noteLiveCandidateId, noteLiveCandidateLessonId, onNotice])

  useEffect(() => {
    setShortReferences(undefined)
    if (!visibleShort || visibleShort.course_id !== Number(course.id)) return
    const controller = new AbortController()
    const sourceIds = [...new Set((visibleShort.manifest.evidence?.sources as Array<{ source_id: number }> | undefined ?? []).map(item => item.source_id))]
      .filter(id => bundle.sources.some(source => Number(source.id) === id))
    Promise.all(sourceIds.map(id => studyApi.contentRevisions(id, controller.signal))).then(documents => {
      if (!controller.signal.aborted) setShortReferences(shortSourceReferences(visibleShort, documents.flat(), bundle.sources))
    }).catch(() => { /* General course sources stay available if exact content cannot load. */ })
    return () => controller.abort()
  }, [visibleShort, course.id, bundle.sources])

  const handleNoteRevisionChange = useCallback((revision?: ContentRevision) => {
    setActiveNoteRevisionId((current) => current === revision?.id ? current : revision?.id)
  }, [])

  useEffect(() => {
    setReadingSelection((current) => current && bundle.sources.some((source) => source.id === current.sourceId) ? current : bundle.sources[0] ? { sourceId: bundle.sources[0].id, pageId: bundle.sources[0].pages[0]?.id } : undefined)
  }, [bundle.sources])

  useEffect(() => {
    setSelectedLessonKey((current) => {
      if (lessonOptions.some((option) => option.key === current)) return current
      if (current.endsWith(':draft')) {
        const prefix = current.slice(0, -5)
        const upgraded = [...lessonOptions].reverse().find((option) => option.key.startsWith(prefix))
        if (upgraded) return upgraded.key
      }
      const requested = focusRevisionId === undefined ? undefined : lessonOptions.find((option) => String(option.revisionId) === String(focusRevisionId))
      return requested?.key ?? lessonOptions[lessonOptions.length - 1]?.key ?? ''
    })
  }, [focusRevisionId, lessonOptions])

  const refreshBundle = useCallback(async () => {
    if (demo) return
    const next = await loadCourseBundle(course.id, new AbortController().signal)
    const previous = bundleRef.current
    const completed = next.jobs.find((job) => job.status === 'complete' && previous.jobs.some((old) => old.id === job.id && ['queued', 'running', 'paused'].includes(old.status)))
    const transitionedToFailure = next.jobs.some((job) => ['failed', 'paused'].includes(job.status) && previous.jobs.some((old) => old.id === job.id && ['queued', 'running'].includes(old.status)))
    if (completed) {
      const revisionId = completed.result?.revision_id
      if (String(completed.kind).includes('short') || String(completed.kind).includes('youtube')) {
        setShortsRefreshKey((value) => value + 1)
      } else if (typeof revisionId === 'string' || typeof revisionId === 'number') {
        const owner = next.lessons.find((entry) => entry.revisions.some((rev) => String(rev.id) === String(revisionId)))
        const matchedRevision = owner?.revisions.find((rev) => String(rev.id) === String(revisionId))
        if (owner && matchedRevision) {
          const format = matchedRevision.format ?? 'legacy_manim'
          setSelectedLessonKey(`${format}:${owner.id}:${matchedRevision.id}`)
        }
        setFocusRevisionId(revisionId)
        setLessonAuthoring(false)
        setTab('lessons')
      }
    }
    if (transitionedToFailure) {
      void api.status().then(onStatusChange).catch(() => undefined)
    }
    bundleRef.current = next
    setBundle(next)
  }, [course.id, demo, onStatusChange])

  useEffect(() => {
    if (demo || !bundle.jobs.some((job) => job.status === 'queued' || job.status === 'running')) return
    const poll = window.setInterval(() => void refreshBundle().catch(() => undefined), 1500)
    return () => window.clearInterval(poll)
  }, [bundle.jobs, demo, refreshBundle])

  useEffect(() => {
    const validRegionIds = new Set(bundle.sources.flatMap((source) => source.pages.flatMap((page) => page.regions.map((region) => region.id))))
    setSelectedRegionIds((items) => items.filter((id) => validRegionIds.has(id)))
  }, [bundle.sources])

  const updateBundle = (update: (value: CourseBundle) => CourseBundle) => setBundle((value) => {
    const next = update(value)
    bundleRef.current = next
    return next
  })
  const addJob = (job: Job) => updateBundle((value) => ({
    ...value,
    jobs: [job, ...value.jobs.filter((entry) => String(entry.id) !== String(job.id))],
    lessons: job.lesson === undefined || job.lesson === null
      ? value.lessons
      : value.lessons.map((lesson) => String(lesson.id) === String(job.lesson)
        ? { ...lesson, jobs: [job, ...(lesson.jobs ?? []).filter((entry) => String(entry.id) !== String(job.id))] }
        : lesson),
  }))
  const upsertCreatedLesson = (created: Lesson, job: Job) => updateBundle((value) => {
    const lessonWithJob: Lesson = {
      ...created,
      jobs: created.jobs?.some((entry) => String(entry.id) === String(job.id))
        ? created.jobs
        : [job, ...(created.jobs ?? [])],
    }
    return {
      ...value,
      lessons: [...value.lessons.filter((entry) => String(entry.id) !== String(created.id)), lessonWithJob],
      jobs: [job, ...value.jobs.filter((entry) => String(entry.id) !== String(job.id))],
    }
  })
  const retryLessonJob = async (job: Job) => {
    if (demo) { onNotice('Demo jobs are static examples.'); return }
    try {
      const retried = await api.retryJob(job.id)
      addJob(retried)
      onNotice(job.kind === 'render' ? 'Retrying local video render…' : 'Retrying lesson draft generation…')
      void refreshBundle()
    } catch (nextError) {
      onNotice(nextError instanceof Error ? nextError.message : 'Job could not be retried.')
    }
  }
  const retryChatJob = async (job: Job) => {
    try { addJob(await api.retryJob(job.id)) }
    catch (nextError) { onNotice(nextError instanceof Error ? nextError.message : 'The question could not be sent again.') }
  }
  const cancelLessonJob = async (job: Job) => {
    if (demo) { onNotice('Demo jobs are static examples.'); return }
    try {
      const cancelled = await api.cancelJob(job.id)
      addJob(cancelled)
      onNotice('Job cancelled.')
      void refreshBundle()
    } catch (nextError) {
      onNotice(nextError instanceof Error ? nextError.message : 'Job could not be cancelled.')
    }
  }
  const resumeQuota = async () => {
    if (demo) return
    try {
      await api.resumeService()
      onStatusChange(await api.status())
      onNotice('Generation resumed. Retry the paused job when ready.')
    } catch (nextError) {
      onNotice(nextError instanceof Error ? nextError.message : 'Generation could not be resumed.')
    }
  }
  const refreshServiceStatus = async () => {
    if (demo) return
    try {
      onStatusChange(await api.status())
      onNotice('Local service and renderer status refreshed.')
    } catch (nextError) {
      onNotice(nextError instanceof Error ? nextError.message : 'Service status could not be checked.')
    }
  }
  const pendingJobs = bundle.jobs.filter((job) => ['queued', 'running', 'paused'].includes(job.status)).length
  const availableRefs = bundle.sources.flatMap((source) => source.pages.flatMap((page) => page.regions.map((region) => ({ id: 'r' + region.id, regionId: region.id, label: source.title + ', p. ' + page.number + ': ' + (region.label || 'marked region') }))))
  const selectedLesson = lessonOptions.find((option) => option.key === selectedLessonKey)
  // Demo sources have string IDs; Notes only needs a stable numeric key because the demo never calls the API.
  const noteSource = useMemo(() => {
    if (!selectedSource) return undefined
    if (Number.isFinite(Number(selectedSource.id))) return sourceSummary(selectedSource, Number(course.id))
    return demo ? sourceSummary(selectedSource, 0, bundle.sources.indexOf(selectedSource) + 1) : undefined
  }, [bundle.sources, course.id, demo, selectedSource])
  const legacyLessons = scopeLessons.map((lesson) => ({ ...lesson, revisions: lesson.revisions.filter((revision) => (revision.format ?? 'legacy_manim') === 'legacy_manim') })).filter((lesson) => lesson.revisions.length > 0 || String(lesson.id) === String(selectedLesson?.lessonId))

  const requestSource = (sourceId: Source['id'], pageIndex?: number) => {
    const source = bundle.sources.find((entry) => entry.id === sourceId)
    const nextPage = source?.pages[pageIndex ?? 0]
    const changes = sourceId !== selectedSource?.id || (pageIndex === undefined ? readingScope.mode !== 'document' : readingScope.mode === 'document' || readingScope.start !== nextPage?.number || readingScope.end !== nextPage?.number)
    if (changes && (notesDirty || sourceDirty || lessonDirty) && !window.confirm('Discard unsaved notes or lesson edits and change the study selection?')) return false
    setReadingSelection({ sourceId, pageId: nextPage?.id })
    setSourceNavigation({ sourceId, pageIndex: pageIndex ?? 0 })
    setReadingScope(pageIndex !== undefined && nextPage ? { mode: 'pages', start: nextPage.number, end: nextPage.number, label: '' } : documentScope)
    setShowAllLessons(false)
    setFocusContentRevisionId(undefined)
    return true
  }

  const changeReadingScope = (next: ReadingScope) => {
    if (JSON.stringify(next) === JSON.stringify(readingScope)) return
    if ((notesDirty || sourceDirty || lessonDirty) && !window.confirm('Discard unsaved notes or lesson edits and change the study selection?')) return
    setReadingScope(next)
    setShowAllLessons(false)
    setFocusContentRevisionId(undefined)
    const page = selectedSource?.pages.find(item => item.number === next.start)
    if (page && next.mode !== 'document' && selectedSource) {
      setReadingSelection({ sourceId: selectedSource.id, pageId: page.id })
      setSourceNavigation({ sourceId: selectedSource.id, pageIndex: selectedSource.pages.indexOf(page) })
    }
  }

  const openSource = (sourceId: Source['id'], pageIndex?: number) => {
    if (!requestSource(sourceId, pageIndex)) return
    activateTab('notes')
    if (narrow) onCloseSidebar()
  }

  const requestLesson = (key: string) => {
    if (key === selectedLessonKey) return true
    if (lessonDirty && !window.confirm('Discard unsaved lesson changes and open another lesson revision?')) return false
    setLegacyDirty(false)
    setLiveDirty(false)
    setSelectedLessonKey(key)
    setLessonAuthoring(false)
    return true
  }

  const openCitation = (target: CitationTarget) => {
    const source = bundle.sources.find((entry) => String(entry.id) === String(target.sourceId))
    const pageIndex = Math.max(0, source?.pages.findIndex((page) => String(page.id) === String(target.pageId)) ?? 0)
    if (requestSource(target.sourceId, pageIndex)) {
      setCitationTarget(target)
      setNotesMode('original')
      activateTab('notes')
    }
  }

  const openNoteBinding = (binding: { revisionId: number; segmentId: string }) => {
    const revision = notesLiveRevision
    const explicitlyBound = revision
      && binding.revisionId === activeNoteRevisionId
      && revision.live_definition.bindings.some((item) => item.content_revision_id === binding.revisionId && item.segment_id === binding.segmentId)
      && revision.live_manifest.segments.some((segment) => segment.id === binding.segmentId)
    if (!revision || !explicitlyBound) {
      onNotice('The exact note-to-lesson binding is no longer available.')
      return
    }
    const option = lessonOptions.find((item) => item.format === 'live_scene_v1' && String(item.revisionId) === String(revision.id))
    if (!option) {
      onNotice('The exact bound lesson revision is no longer in this course.')
      return
    }
    if (!requestLesson(option.key)) return
    setLessonAuthoring(false)
    setLessonSeekBinding({ revisionId: revision.id, segmentId: binding.segmentId, sequence: ++lessonSeekSequence.current })
    activateTab('lessons')
  }

  const createLiveLesson = async () => {
    if (lessonDirty && !window.confirm('Discard unsaved lesson changes and create a new lesson?')) return
    const title = window.prompt('New lesson title')
    if (!title?.trim()) return
    try {
      const created = await studyApi.createLiveLesson(Number(course.id), title.trim(), studyScope)
      await refreshBundle()
      setSelectedLessonKey('live_scene_v1:' + created.id + ':draft')
      if (!studyScope) setShowAllLessons(true)
      setLessonAuthoring(true)
      setTab('lessons')
      onNotice('Blank lesson created. Write its script to get started.')
    } catch (nextError) {
      onNotice(nextError instanceof Error ? nextError.message : 'The lesson could not be created.')
    }
  }

  const makeShorts = (context: MakeShortsContext) => {
    setShortsContext(context)
    setTab('shorts')
  }

  const makeLegacyShorts = async (revision: LessonRevision) => {
    try {
      const sourceIds = [...new Set(revision.citations.map((citation) => Number(citation.source_id)).filter(Number.isFinite))]
      const revisionSets = await Promise.all(sourceIds.map((sourceId) => studyApi.contentRevisions(sourceId)))
      const contentRevisionIds = revisionSets.map((items) => [...items].filter((item) => item.accepted).sort((a, b) => b.number - a.number)[0]?.id).filter((id): id is number => id !== undefined)
      if (!contentRevisionIds.length) { onNotice('Accept the lesson sources in Notes before creating Shorts.'); return }
      makeShorts({ kind: 'lesson', lessonRevisionId: Number(revision.id), contentRevisionIds, label: revision.spec.title })
    } catch (nextError) { onNotice(nextError instanceof Error ? nextError.message : 'The lesson sources could not be resolved.') }
  }

  const openShortBinding = async (binding: ShortBinding) => {
    if (binding.lessonRevisionId !== undefined) {
      const option = allLessonOptions.find((entry) => String(entry.revisionId) === String(binding.lessonRevisionId))
      if (option && requestLesson(option.key)) {
        setShowAllLessons(true)
        setLessonAuthoring(false)
        setTab('lessons')
      } else onNotice('The exact parent lesson revision is no longer in this course.')
      return
    }
    if (binding.contentRevisionId !== undefined) {
      try {
        const results = await Promise.all(bundle.sources.filter((source) => Number.isFinite(Number(source.id))).map(async (source) => ({ source, revisions: await studyApi.contentRevisions(Number(source.id)) })))
        const owner = results.find((entry) => entry.revisions.some((revision) => revision.id === binding.contentRevisionId))
        if (owner && requestSource(owner.source.id)) {
          setFocusContentRevisionId(binding.contentRevisionId)
          setNotesMode('notes')
          setTab('notes')
        } else onNotice('The exact accepted note revision is no longer available.')
      } catch (nextError) {
        onNotice(nextError instanceof Error ? nextError.message : 'The bound explanation could not be opened.')
      }
    }
  }

  const toggleRegion = (id: Region['id']) => {
    const regionIds = selectedRegionIds.includes(id) ? selectedRegionIds.filter((entry) => entry !== id) : [...selectedRegionIds, id]
    setSelectedRegionIds(regionIds)
    attachToTutor({ regionIds })
  }

  const deleteCourse = async () => {
    if (demo) { onNotice('Demo courses are curated and cannot be removed.'); setConfirmDelete(false); return }
    setDeleting(true)
    try {
      await api.deleteCourse(course.id)
      onCourseDeleted()
      onNotice('Removed ' + course.name + '.')
    } catch (nextError) {
      onNotice(nextError instanceof Error ? nextError.message : 'Course could not be removed.')
    } finally { setDeleting(false) }
  }

  const sidebar = <CourseSidebar open={sidebarOpen} narrow={narrow} onClose={onCloseSidebar}>
    <TextbookOutline courses={courses} activeCourseId={course.id} sources={bundle.sources} sourceId={selectedSource?.id} pageId={readingSelection?.pageId} onClose={onCloseSidebar} onSelectCourse={onSelectCourse} onCreateCourse={onCreateCourse} onSelectSource={openSource} onSelectPage={openSource} onAddSource={() => { if (narrow) onCloseSidebar(); setAddingSource(true) }} onOpenStudy={() => { activateTab('study'); if (narrow) onCloseSidebar() }} />
  </CourseSidebar>

  return <main id="main-workspace" className={'course-workspace workspace-' + tab} data-workspace={tab} aria-busy={loading}>
    <nav className="workspace-nav" aria-label="Course workspace sections">
      <div>
        <button className={tab === 'notes' ? 'workspace-tab active' : 'workspace-tab'} type="button" aria-current={tab === 'notes' ? 'page' : undefined} onClick={() => activateTab('notes')}><IconFileText size={18} aria-hidden="true" /> Notes</button>
        <button className={tab === 'lessons' ? 'workspace-tab active' : 'workspace-tab'} type="button" aria-current={tab === 'lessons' ? 'page' : undefined} onClick={() => activateTab('lessons')}><IconMovie size={18} aria-hidden="true" /> Lessons</button>
        <button className={tab === 'shorts' ? 'workspace-tab active' : 'workspace-tab'} type="button" aria-current={tab === 'shorts' ? 'page' : undefined} onClick={() => activateTab('shorts')}><IconMovie size={18} aria-hidden="true" /> Shorts</button>
        <button className={tab === 'study' ? 'workspace-tab active' : 'workspace-tab'} type="button" aria-current={tab === 'study' ? 'page' : undefined} onClick={() => activateTab('study')}><IconBooks size={18} aria-hidden="true" /> Study tools</button>
      </div>
      <div className="course-actions">
        <button className="activity-button tutor-toggle" type="button" aria-controls="study-sidebar" aria-expanded={chatOpen} onClick={() => setChatOpen((value) => !value)}><IconBook2 size={17} aria-hidden="true" /> {chatOpen ? 'Hide study sidebar' : 'Show study sidebar'}</button>
        <button className="activity-button" type="button" onClick={() => setShowJobs(true)}><IconActivity size={18} aria-hidden="true" /> Activity {pendingJobs > 0 && <span>{pendingJobs}</span>}</button>
        <details className="course-more"><summary className="activity-button">Course</summary><div><a className="activity-button" href={demo ? undefined : api.exportCourseUrl(course.id)} onClick={(event) => { if (demo) { event.preventDefault(); onNotice('Course export is available in the local app.') } }}><IconDownload size={17} aria-hidden="true" /> Export</a><button className="activity-button danger-ghost" type="button" onClick={() => setConfirmDelete(true)}><IconTrash size={17} aria-hidden="true" /> Remove course</button></div></details>
      </div>
    </nav>

    <div className="course-study-layout">
      {sidebar}
      {loading ? <WorkspaceLoading /> : error ? <ServiceError message={error} /> : <div className={'workspace-body ' + (chatOpen ? '' : 'chat-collapsed')}>
        <div className="primary-pane">
          <div ref={(node) => { viewRefs.current.notes = node }} className="workspace-view notes-view" hidden={tab !== 'notes'}>
            <header className="unified-toolbar">
              <SourceScopePicker sources={bundle.sources} source={selectedSource} selection={readingScope} onSource={(id) => { requestSource(id) }} onSelection={changeReadingScope} />
              <div className="source-mode-switch" role="group" aria-label="Notes display"><button className={notesMode === 'notes' ? 'segmented active' : 'segmented'} type="button" aria-pressed={notesMode === 'notes'} onClick={() => setNotesMode('notes')}>Notes</button><button className={notesMode === 'original' ? 'segmented active' : 'segmented'} type="button" aria-pressed={notesMode === 'original'} onClick={() => setNotesMode('original')}>Original</button></div>
            </header>
            <div hidden={notesMode !== 'notes'}><NotesWorkspace demo={demo} source={noteSource} onAddSource={() => setAddingSource(true)} pageIds={selectedNotesPageIds} scopeLabel={readingScope.mode === 'document' ? 'Document / lecture' : studyScope?.label} onOpenOriginal={() => setNotesMode('original')} liveRevision={notesLiveRevision} onJobCreated={addJob} onNotice={onNotice} onNavigate={openNoteBinding} onRevisionChange={handleNoteRevisionChange} onDirtyChange={setNotesDirty} focusRevisionId={focusContentRevisionId} onMakeShorts={(revision) => makeShorts({ kind: 'notes', contentRevisionId: revision.id, label: revision.document.title || selectedSource?.title || 'accepted notes' })} /></div>
            <div hidden={notesMode !== 'original'}><SourceWorkspace active={tab === 'notes' && notesMode === 'original'} courseId={course.id} sources={bundle.sources} demo={demo} citationTarget={citationTarget} navigationTarget={sourceNavigation} selectedRegionIds={selectedRegionIds} onBeforePageChange={() => !(notesDirty || sourceDirty || lessonDirty) || window.confirm('Discard unsaved notes or lesson edits and change the page?')} onReadingSelection={(next) => {
              if (sourceNavigation && next.sourceId !== sourceNavigation.sourceId) return
              if (readingSelection?.sourceId === next.sourceId && readingSelection?.pageId === next.pageId) return
              setReadingSelection(next)
              if (tab === 'notes' && notesMode === 'original' && next.pageId !== undefined) {
                const page = bundle.sources.find(source => source.id === next.sourceId)?.pages.find(item => item.id === next.pageId)
                if (page) { setReadingScope({ mode: 'pages', start: page.number, end: page.number, label: '' }); setShowAllLessons(false) }
              }
            }} onToggleRegion={toggleRegion} onSourcesChange={(sources) => updateBundle((value) => ({ ...value, sources }))} onRefresh={() => void refreshBundle()} onNotice={onNotice} viewMode="reading" onDirtyChange={setSourceDirty} /></div>
          </div>

          <div ref={(node) => { viewRefs.current.lessons = node }} className="workspace-view video-view" hidden={tab !== 'lessons'}>
            <header className="unified-toolbar lesson-unified-toolbar">
              <SourceScopePicker sources={bundle.sources} source={selectedSource} selection={readingScope} onSource={(id) => { requestSource(id) }} onSelection={changeReadingScope} />
              <label>Show lessons<select aria-label="Show lessons" value={showAllLessons ? 'all' : 'selection'} onChange={event => { if (!lessonDirty || window.confirm('Discard unsaved lesson edits and change the lesson list?')) setShowAllLessons(event.target.value === 'all') }}><option value="selection">For selected material</option><option value="all">All course lessons</option></select></label>
              <label>Lesson revision<select aria-label="Lesson revision" value={selectedLessonKey} onChange={(event) => requestLesson(event.target.value)} disabled={!lessonOptions.length}>{lessonOptions.length ? lessonOptions.map((option) => <option key={option.key} value={option.key}>{option.title}{option.revisionNumber ? ' · v' + option.revisionNumber : ' · draft'} · {option.format === 'live_scene_v1' ? 'live' : 'video'}</option>) : <option value="">No lessons</option>}</select></label>
              <div className="study-actions"><button className="study-button" type="button" disabled={!selectedLesson} aria-pressed={lessonAuthoring} onClick={() => setLessonAuthoring((value) => !value)}>{lessonAuthoring ? 'Watch lesson' : 'Edit lesson'}</button><button className="study-button primary" type="button" disabled={!studyScope || demo} onClick={() => setGenerationOpen(true)}>Generate video</button><button className="study-button" type="button" disabled={demo} title={demo ? "Not available in the static demo" : undefined} onClick={() => void createLiveLesson()}>New blank lesson</button></div>
            </header>
            {!status?.generation_enabled && !demo && <div className="generation-status-note" role="status"><strong>{status?.quota_paused ? 'AI is paused until your free quota resets.' : 'AI is not set up yet.'}</strong> Choose Generate video to see what is missing. Saved lessons still play.</div>}
            {generationOpen && <GenerateLessonPanel courseId={course.id} source={selectedSource} scope={studyScope} status={status} onStatus={onStatusChange} onClose={() => setGenerationOpen(false)} onQueued={(job) => { addJob(job) }} onCreated={(createdLesson, job) => {
              setGenerationOpen(false)
              setLessonAuthoring(false)
              if (createdLesson) {
                upsertCreatedLesson(createdLesson, job)
                setSelectedLessonKey('legacy_manim:' + createdLesson.id + ':draft')
              }
              void refreshBundle()
              onNotice(`A separate lesson draft was queued for ${studyScope?.label ?? 'this selection'}. Review it before rendering.`)
            }} />}
            {!selectedLesson && <section className="notes-empty"><h2>No lessons for this selection</h2><p>Choose Generate video to create a separate lesson for this document or chapter. You can also show all course lessons above.</p></section>}
            <div hidden={!selectedLesson || selectedLesson.format === 'live_scene_v1'}><LessonStudio active={tab === 'lessons' && selectedLesson?.format === 'legacy_manim' && !lessonAuthoring} courseId={course.id} lessons={legacyLessons} jobs={bundle.jobs} status={status} currentScope={studyScope} sources={bundle.sources} demo={demo} availableRefs={availableRefs} focusRevisionId={selectedLesson?.format === 'legacy_manim' ? selectedLesson.revisionId : focusRevisionId} requestedMode={lessonAuthoring ? 'storyboard' : 'preview'} hideLessonPicker requestedLessonId={selectedLesson?.format === 'legacy_manim' ? selectedLesson.lessonId : undefined} onRefresh={() => void refreshBundle()} onLessonsChange={() => void refreshBundle()} onJobCreated={addJob} onRetryJob={retryLessonJob} onCancelJob={cancelLessonJob} onResumeQuota={resumeQuota} onRefreshStatus={refreshServiceStatus} onOpenActivity={() => setShowJobs(true)} onOpenGenerate={() => setGenerationOpen(true)} onCitation={openCitation} onModeChange={(nextMode) => setLessonAuthoring(nextMode === 'storyboard')} onSceneReferences={setSceneReferences} onVideoContext={(videoContext) => { attachToTutor({ videoContext }); onNotice('Lesson moment attached to the course chat.') }} onNotice={onNotice} onDirtyChange={setLegacyDirty} onMakeShorts={(revision: LessonRevision) => void makeLegacyShorts(revision)} /></div>
            {!demo && <div hidden={selectedLesson?.format !== 'live_scene_v1'}><LiveStudyWorkspace courseId={Number(course.id)} active={tab === 'lessons' && selectedLesson?.format === 'live_scene_v1' && !lessonAuthoring} view={lessonAuthoring ? 'script' : 'lesson'} selectedLessonId={selectedLesson ? Number(selectedLesson.lessonId) : undefined} selectedRevisionId={selectedLesson?.revisionId !== undefined ? Number(selectedLesson.revisionId) : undefined} seekBinding={lessonSeekBinding} hideChrome onNotice={onNotice} onJobCreated={addJob} onDirtyChange={setLiveDirty} onMakeShorts={(revision) => makeShorts({ kind: 'lesson', lessonRevisionId: revision.id, contentRevisionIds: revision.live_definition.content_refs.map((ref) => ref.content_revision_id), label: revision.live_definition.title })} onContext={(context) => { attachToTutor({ videoContext: { ...context, label: 'Live lesson at ' + context.time_seconds.toFixed(1) + 's' } }); onNotice('Displayed model and lesson moment attached to the tutor.') }} /></div>}
          </div>

          <div ref={(node) => { viewRefs.current.shorts = node }} className="workspace-view shorts-view" hidden={tab !== 'shorts'}>
            {demo ? <section className="shorts-workspace" aria-label="Sample Shorts">
              <header className="shorts-header"><div><h1>Shorts</h1><p>Scroll or swipe over a sample to switch clips.</p></div></header>
              <SampleReels active={tab === 'shorts'} />
            </section> : <ShortsWorkspace courseId={Number(course.id)} active={tab === 'shorts'} context={shortsContext} jobs={bundle.jobs} onVisibleRevision={setVisibleShort} onContextConsumed={() => setShortsContext(undefined)} onOpenBinding={(binding) => void openShortBinding(binding)} onJobCreated={addJob} onNotice={onNotice} onDirtyChange={setShortsDirty} refreshKey={shortsRefreshKey} />}
          </div>

          <div ref={(node) => { viewRefs.current.study = node }} className="workspace-view study-view" hidden={tab !== 'study'}><StudyTools courseId={course.id} items={bundle.studyItems} demo={demo} onItemsChange={(change) => updateBundle((value) => ({ ...value, studyItems: change(value.studyItems) }))} onNotice={onNotice} /></div>
        </div>

        <div id="study-sidebar" className="chat-slot study-sidebar notes-margin" hidden={!chatOpen}>
          <StudySidebar mode={tab} tab={marginTab} onTab={setMarginTab} sources={bundle.sources} selection={readingSelection} sceneReferences={tab === 'shorts' ? shortReferences : sceneReferences} studyItems={bundle.studyItems} onCitation={openCitation} onOpenStudy={() => activateTab('study')}>
            <ChatPanel active={chatOpen && marginTab === 'tutor'} attachmentRequest={attachmentRequest} courseId={course.id} courseName={course.name} conversations={bundle.conversations} jobs={bundle.jobs} demo={demo} generationEnabled={status?.generation_enabled} onRegionSelectionChange={setSelectedRegionIds} onConversationCreated={(conversation) => updateBundle((value) => ({ ...value, conversations: [...value.conversations.filter((entry) => entry.id !== conversation.id), conversation] }))} onJobCreated={addJob} onCitation={(target) => { if (requestSource(target.sourceId)) { setCitationTarget(target); setNotesMode('original'); activateTab('notes') } }} onRetryJob={(job) => void retryChatJob(job)} onNotice={onNotice} />
          </StudySidebar>
        </div>
      </div>}
    </div>
    {addingSource && <AddSource courseId={course.id} demo={demo} onClose={() => setAddingSource(false)} onNotice={onNotice} onAdded={(added) => {
      updateBundle((value) => ({ ...value, sources: [...value.sources, ...added] }))
      // Keep unsaved work in place; the new source is still listed in the sidebar.
      if (!(notesDirty || sourceDirty || lessonDirty)) {
        setReadingSelection({ sourceId: added[0].id })
        setSourceNavigation({ sourceId: added[0].id, pageIndex: 0 })
        setReadingScope(documentScope)
        activateTab('notes')
      }
      void refreshBundle().catch(() => undefined)
    }} />}
    {showJobs && <JobsPanel jobs={bundle.jobs} sources={bundle.sources} lessons={bundle.lessons} status={status} demo={demo} onClose={() => setShowJobs(false)} onJobsChange={(jobs) => updateBundle((value) => ({ ...value, jobs, lessons: value.lessons.map((lesson) => ({ ...lesson, jobs: jobs.filter((job) => String(job.lesson) === String(lesson.id)) })) }))} onStatusChange={onStatusChange} onNotice={onNotice} />}
    {confirmDelete && <ConfirmDialog title={'Remove ' + course.name + '?'} message={(anyDirty ? 'Unsaved work in this course will be discarded. ' : '') + 'This removes all sources, conversations, lessons, Shorts, jobs, and study items in the course. This cannot be undone.'} requiredText={course.name} confirmLabel="Remove course" busy={deleting} onCancel={() => setConfirmDelete(false)} onConfirm={() => void deleteCourse()} />}
  </main>
}

function sourceSummary(source: Source, courseId: number, fallbackId?: number) {
  return {
    id: Number.isFinite(Number(source.id)) ? Number(source.id) : fallbackId ?? 0,
    course: courseId,
    title: source.title,
    source_url: source.source_url,
    original_url: source.original_url,
    status: source.status,
    error: source.error,
    pages: source.pages.map((page) => ({ id: page.id, number: page.number, text: page.text, original_text: page.original_text, image_url: page.image_url, width: page.width, height: page.height })),
  }
}

function AppLoading() {
  return <div className="app-loading" role="status"><div className="brand-mark"><IconBook2 size={25} /></div><strong>Opening your study desk</strong><span>Checking the local service and courses</span></div>
}

function WorkspaceLoading() {
  return <main className="workspace-loading" role="status"><div className="workspace-skeleton"><i /><i /><i /><i /></div><span>Loading course sources and study state</span></main>
}

function ServiceError({ message }: { message: string }) {
  return <main className="service-error"><IconWifiOff size={34} aria-hidden="true" /><h1>The local study service is unavailable</h1><p>{message}</p><p>Start the Django API and worker, then reload this page. The app will not invent responses while the service is offline.</p></main>
}

function FirstCourse({ onCreate }: { onCreate: (name: string) => void }) {
  const [name, setName] = useState('')
  return <main className="first-course"><IconBook2 size={38} aria-hidden="true" /><h1>Make a course workspace</h1><p>Sources, cited questions, visual lessons, and review tools stay grouped by course.</p><label>Course name<input value={name} onChange={(event) => setName(event.target.value)} placeholder="Example: Introductory mechanics" /></label><button className="button primary" type="button" disabled={!name.trim()} onClick={() => onCreate(name.trim())}><IconPlus size={18} aria-hidden="true" /> Create course</button></main>
}
