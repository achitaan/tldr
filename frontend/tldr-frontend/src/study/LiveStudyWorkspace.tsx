import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { studyApi } from './api'
import { LiveLessonPlayer } from './LiveLessonPlayer'
import { NotesWorkspace } from './NotesWorkspace'
import { ScriptEditor } from './ScriptEditor'
import type { LessonSummary, LiveDraft, LiveRevision, LiveSession, SourceSummary, StudyJob, TutorContext } from './types'
import './study.css'

type Props = {
  courseId: number
  active?: boolean
  onContext: (context: TutorContext) => void
  onNotice: (text: string) => void
  onJobCreated: (job: StudyJob) => void
  view?: 'notes' | 'lesson' | 'script'
  selectedLessonId?: number
  selectedRevisionId?: number
  hideChrome?: boolean
  onDirtyChange?: (dirty: boolean) => void
  onMakeShorts?: (revision: LiveRevision) => void
  seekBinding?: { revisionId: number; segmentId: string; sequence: number }
}

export function LiveStudyWorkspace({ courseId, active = true, onContext, onNotice, onJobCreated, view, selectedLessonId, selectedRevisionId, hideChrome = false, onDirtyChange, onMakeShorts, seekBinding }: Props) {
  const [tab, setTab] = useState<'notes' | 'lesson' | 'script'>('notes')
  const [sources, setSources] = useState<SourceSummary[]>([])
  const [lessons, setLessons] = useState<LessonSummary[]>([])
  const [sourceId, setSourceId] = useState<number>()
  const [lessonId, setLessonId] = useState<number>()
  const [revisionId, setRevisionId] = useState<number>()
  const [liveRevision, setLiveRevision] = useState<LiveRevision>()
  const [draft, setDraft] = useState<LiveDraft | null>(null)
  const [session, setSession] = useState<LiveSession>()
  const [seekRequest, setSeekRequest] = useState<{ sequence: number; time: number }>()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string>()
  const [newLessonTitle, setNewLessonTitle] = useState('')
  const [creatingLesson, setCreatingLesson] = useState(false)
  const handledSeekSequence = useRef<number>()

  const loadIndex = useCallback((signal?: AbortSignal) => {
    setLoading(true)
    setError(undefined)
    return Promise.all([studyApi.sources(courseId, signal), studyApi.lessons(courseId, signal)]).then(([nextSources, nextLessons]) => {
      setSources(nextSources)
      setLessons(nextLessons)
      setSourceId((current) => nextSources.some((item) => item.id === current) ? current : nextSources[0]?.id)
      setLessonId((current) => nextLessons.some((item) => item.id === current) ? current : nextLessons[0]?.id)
    }).catch((nextError) => {
      if (!signal?.aborted && nextError instanceof Error && nextError.name !== 'AbortError') setError(nextError.message)
    }).finally(() => { if (!signal?.aborted) setLoading(false) })
  }, [courseId])

  useEffect(() => {
    const controller = new AbortController()
    void loadIndex(controller.signal)
    return () => controller.abort()
  }, [loadIndex])

  useEffect(() => { if (view) setTab(view) }, [view])
  useEffect(() => { if (selectedLessonId !== undefined) setLessonId(selectedLessonId) }, [selectedLessonId])

  const selectedSource = sources.find((source) => source.id === sourceId)
  const selectedLesson = lessons.find((lesson) => lesson.id === lessonId)
  const liveRevisionSummaries = useMemo(() => selectedLesson?.revisions.filter((revision) => revision.format === 'live_scene_v1') ?? [], [selectedLesson])
  const legacyCount = selectedLesson?.revisions.filter((revision) => (revision.format ?? 'legacy_manim') === 'legacy_manim').length ?? 0

  useEffect(() => {
    setRevisionId((current) => {
      if (selectedRevisionId !== undefined && liveRevisionSummaries.some((revision) => revision.id === selectedRevisionId)) return selectedRevisionId
      return liveRevisionSummaries.some((revision) => revision.id === current) ? current : liveRevisionSummaries[0]?.id
    })
  }, [lessonId, liveRevisionSummaries, selectedRevisionId])

  useEffect(() => {
    if (!lessonId) { setDraft(null); return }
    const controller = new AbortController()
    studyApi.liveDraft(lessonId, controller.signal).then((next) => { if (!controller.signal.aborted) setDraft(next) }).catch((nextError) => {
      if (!controller.signal.aborted && nextError instanceof Error && nextError.name !== 'AbortError') onNotice(nextError.message)
    })
    return () => controller.abort()
  }, [lessonId, onNotice])

  useEffect(() => {
    setSeekRequest(undefined)
    if (!revisionId) { setLiveRevision(undefined); setSession(undefined); return }
    const controller = new AbortController()
    Promise.all([studyApi.liveRevision(revisionId, controller.signal), studyApi.liveSession(revisionId, controller.signal)]).then(([revision, nextSession]) => {
      setLiveRevision(revision)
      setSession(nextSession)
    }).catch((nextError) => {
      if (!controller.signal.aborted && nextError instanceof Error && nextError.name !== 'AbortError') onNotice(nextError.message)
    })
    return () => controller.abort()
  }, [revisionId, onNotice])

  const saveSession = useCallback((next: LiveSession) => {
    if (!liveRevision) return
    setSession(next)
    studyApi.saveLiveSession(liveRevision.id, next).catch((nextError) => onNotice(nextError instanceof Error ? nextError.message : 'Lesson position could not be saved.'))
  }, [liveRevision, onNotice])

  const navigateBinding = (binding: { revisionId: number; segmentId: string }) => {
    if (!liveRevision?.live_definition.bindings.some((item) => item.content_revision_id === binding.revisionId && item.segment_id === binding.segmentId)) return
    const segment = liveRevision.live_manifest.segments.find((item) => item.id === binding.segmentId)
    if (!segment) return
    setSeekRequest((previous) => ({ sequence: (previous?.sequence ?? 0) + 1, time: segment.start_seconds }))
    setTab('lesson')
    saveSession({ time_seconds: segment.start_seconds, practice_enabled: session?.practice_enabled ?? false })
  }

  useEffect(() => {
    if (!seekBinding || handledSeekSequence.current === seekBinding.sequence || liveRevision?.id !== seekBinding.revisionId) return
    const segment = liveRevision.live_manifest.segments.find((item) => item.id === seekBinding.segmentId)
    if (!segment) return
    handledSeekSequence.current = seekBinding.sequence
    setSeekRequest((previous) => ({ sequence: (previous?.sequence ?? 0) + 1, time: segment.start_seconds }))
    setTab('lesson')
    saveSession({ time_seconds: segment.start_seconds, practice_enabled: session?.practice_enabled ?? false })
  }, [liveRevision, saveSession, seekBinding, session?.practice_enabled])

  const exportRevision = async () => {
    if (!liveRevision) return
    try {
      const { job } = await studyApi.exportLive(liveRevision.id)
      onJobCreated(job)
      onNotice('Deterministic lesson export was added to the activity queue.')
    } catch (nextError) {
      onNotice(nextError instanceof Error ? nextError.message : 'The live lesson export could not start.')
    }
  }

  const createLiveLesson = async (event: React.FormEvent) => {
    event.preventDefault()
    const title = newLessonTitle.trim()
    if (!title) return
    setCreatingLesson(true)
    try {
      const lesson = await studyApi.createLiveLesson(courseId, title)
      setLessons((items) => [...items, lesson])
      setLessonId(lesson.id)
      setNewLessonTitle('')
      setTab('script')
      onNotice('Blank live lesson created locally. Add a source-grounded definition in the script editor.')
    } catch (nextError) {
      onNotice(nextError instanceof Error ? nextError.message : 'The live lesson could not be created.')
    } finally {
      setCreatingLesson(false)
    }
  }

  if (loading) return <section className="study-loading" aria-busy="true"><span /><span /><span /><p>Loading the study reader…</p></section>
  if (error) return <section className="study-load-error" role="alert"><h2>Study reader unavailable</h2><p>{error}</p><button className="study-button" type="button" onClick={() => void loadIndex()}>Try again</button></section>

  return (
    <section className="live-study-workspace">
      {!hideChrome && <header className="study-workspace-header">
        <div><span className="study-eyebrow">Course reader</span><h1>Notes and live study</h1></div>
        <div className="study-selectors">
          <label>Source<select value={sourceId ?? ''} onChange={(event) => setSourceId(Number(event.target.value))} disabled={!sources.length}>{sources.length ? sources.map((source) => <option value={source.id} key={source.id}>{source.title}</option>) : <option value="">No sources</option>}</select></label>
          <label>Lesson<select value={lessonId ?? ''} onChange={(event) => setLessonId(Number(event.target.value))} disabled={!lessons.length}>{lessons.length ? lessons.map((lesson) => <option value={lesson.id} key={lesson.id}>{lesson.title}</option>) : <option value="">No lessons</option>}</select></label>
          <button className="study-button compact" type="button" onClick={() => void loadIndex()}>Refresh</button>
          <form className="new-live-lesson" onSubmit={(event) => void createLiveLesson(event)}><label htmlFor="new-live-lesson-title">New live lesson<input id="new-live-lesson-title" value={newLessonTitle} maxLength={240} placeholder="Worked example" onChange={(event) => setNewLessonTitle(event.target.value)} /></label><button className="study-button compact" type="submit" disabled={creatingLesson || !newLessonTitle.trim()}>{creatingLesson ? 'Creating…' : 'Create blank'}</button></form>
        </div>
      </header>}
      {!hideChrome && <nav className="study-tabs" aria-label="Study reader views">
        <button type="button" aria-selected={tab === 'notes'} role="tab" onClick={() => setTab('notes')}>Notes</button>
        <button type="button" aria-selected={tab === 'lesson'} role="tab" onClick={() => setTab('lesson')}>Live lesson {liveRevisionSummaries.length ? <span>{liveRevisionSummaries.length}</span> : null}</button>
        <button type="button" aria-selected={tab === 'script'} role="tab" onClick={() => setTab('script')}>Script editor</button>
      </nav>}
      {/* Embedded in Lessons (hideChrome) the shared Notes workspace already lives in App, so a second hidden copy would only duplicate its fetches. */}
      {!hideChrome && <div className="study-tab-panel" role="tabpanel" hidden={tab !== 'notes'}><NotesWorkspace source={selectedSource} liveRevision={liveRevision} onJobCreated={onJobCreated} onNotice={onNotice} onNavigate={navigateBinding} /></div>}
      <div className="study-tab-panel" role="tabpanel" hidden={tab !== 'lesson'}>
        <div className="live-revision-bar"><div>{legacyCount > 0 && !hideChrome && <span className="legacy-badge">{legacyCount} legacy video {legacyCount === 1 ? 'revision' : 'revisions'} kept separate</span>}</div><div className="study-actions">{!hideChrome && <label>Live revision<select value={revisionId ?? ''} onChange={(event) => setRevisionId(Number(event.target.value))} disabled={!liveRevisionSummaries.length}>{liveRevisionSummaries.length ? liveRevisionSummaries.map((revision) => <option value={revision.id} key={revision.id}>Live v{revision.number}</option>) : <option value="">No compiled live revision</option>}</select></label>}{liveRevision && onMakeShorts && <button className="study-button primary" type="button" onClick={() => onMakeShorts(liveRevision)}>Make Shorts</button>}<button className="study-button" type="button" disabled={!liveRevision} onClick={() => void exportRevision()}>Export video</button></div></div>
        {liveRevision && session ? <LiveLessonPlayer revision={liveRevision} initialSession={session} active={active && tab === 'lesson'} onContext={onContext} onSession={saveSession} onNotice={onNotice} seekRequest={seekRequest} /> : <section className="notes-empty"><span className="study-eyebrow">Live lesson</span><h2>No compiled live revision</h2><p>{hideChrome ? 'Choose Edit lesson, save a valid draft, then compile it.' : 'Open the script editor, save a valid draft, then compile it. Legacy Manim revisions stay available in the existing Lessons workspace.'}</p></section>}
      </div>
      <div className="study-tab-panel" role="tabpanel" hidden={tab !== 'script'}>{selectedLesson ? <ScriptEditor lessonId={selectedLesson.id} lessonTitle={selectedLesson.title} draft={draft} sources={sources} onDraft={setDraft} onJobCreated={onJobCreated} onNotice={onNotice} onDirtyChange={onDirtyChange} /> : <section className="notes-empty"><span className="study-eyebrow">Script editor</span><h2>Choose a lesson</h2><p>Create a lesson in the Lessons workspace, then return here to author its live definition.</p></section>}</div>
    </section>
  )
}
