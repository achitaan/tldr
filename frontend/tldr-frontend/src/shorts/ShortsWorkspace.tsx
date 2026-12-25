import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ShortScriptFields } from './ShortScriptFields'
import { uncheckedCount } from './scriptReview'
import type { Job } from '../types'
import { shortJobNote } from './jobNote'
import type { LiveDefinition } from '../study/types'
import { ShortComposition } from './ShortComposition'
import { YouTubePublisher } from './YouTubePublisher'
import { shortsApi } from './api'
import { adjacentFeedIndex, bindingForShort, buildShortsFeed, contentRevisionIdsForContext, isCurrentCompiledRevision, isExactApprovedVersion } from './state'
import type { CourseShort, MakeShortsContext, ShortBinding, ShortRevision, ShortSeries, ShortSession } from './types'
import './shorts.css'

type Props = {
  courseId: number
  active: boolean
  context?: MakeShortsContext
  onContextConsumed?: () => void
  onOpenBinding: (binding: ShortBinding) => void
  onVisibleRevision?: (revision?: ShortRevision) => void
  jobs: Job[]
  onJobCreated: (job: Job) => void
  onNotice: (text: string) => void
  onDirtyChange?: (dirty: boolean) => void
  refreshKey?: number
}

const emptySession: ShortSession = { short_revision_id: null, time_seconds: 0, watched_revision_ids: [] }

export function ShortsWorkspace({ courseId, active, jobs, context, onContextConsumed, onOpenBinding, onVisibleRevision, onJobCreated, onNotice, onDirtyChange, refreshKey }: Props) {
  const [series, setSeries] = useState<ShortSeries[]>([])
  const [boundContext, setBoundContext] = useState<MakeShortsContext>()
  const [feedIndex, setFeedIndex] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string>()
  const [playing, setPlaying] = useState(false)
  const [time, setTime] = useState(0)
  const [captions, setCaptions] = useState(true)
  const [muted, setMuted] = useState(false)
  const sessionsRef = useRef<Record<number, ShortSession>>({})
  const sessionWrites = useRef<Record<number, Promise<unknown>>>({})
  const [studioOpen, setStudioOpen] = useState(false)
  const [selectedShortId, setSelectedShortId] = useState<number>()
  const [editorSource, setEditorSource] = useState('')
  const [savedEditorSource, setSavedEditorSource] = useState('')
  const [editorError, setEditorError] = useState<string>()
  const [reviewNote, setReviewNote] = useState('')
  const [goal, setGoal] = useState('Explain one useful idea clearly in a short series.')
  const [seriesTitle, setSeriesTitle] = useState('New short series')
  const [busy, setBusy] = useState<string>()
  const [youtubeTarget, setYoutubeTarget] = useState<ShortRevision>()
  const audioRef = useRef<HTMLAudioElement>(null)
  const workspaceRef = useRef<HTMLElement>(null)
  const swipeStart = useRef<number>()
  const autoAdvance = useRef(false)
  const lastPersistedSecond = useRef(-1)
  const editorHydration = useRef('')

  const load = useCallback((signal?: AbortSignal) => {
    setLoading(true)
    setError(undefined)
    return shortsApi.series(courseId, signal).then(async (nextSeries) => {
      setSeries(nextSeries)
      setSelectedShortId((current) => nextSeries.some((entry) => entry.shorts.some((short) => short.id === current)) ? current : nextSeries[0]?.shorts[0]?.id)
      const nextSessions = await Promise.all(nextSeries.map(async (entry) => [entry.id, await shortsApi.session(entry.id, signal).catch(() => emptySession)] as const))
      const sessionMap = Object.fromEntries(nextSessions) as Record<number, ShortSession>
      for (const [id, session] of Object.entries(sessionMap)) {
        const key = Number(id)
        sessionMap[key] = { ...session, watched_revision_ids: [...new Set([...session.watched_revision_ids, ...(sessionsRef.current[key]?.watched_revision_ids ?? [])])] }
      }
      sessionsRef.current = { ...sessionsRef.current, ...sessionMap }
      const nextFeed = buildShortsFeed(nextSeries)
      let savedRevisionId: number | undefined
      try { const saved = localStorage.getItem('tldr-shorts-last:' + courseId); if (saved && Number.isSafeInteger(Number(saved))) savedRevisionId = Number(saved) } catch { /* Session still resumes from the server. */ }
      const serverRevisionId = nextSessions.map(([, session]) => session.short_revision_id).find((id): id is number => id !== null)
      const resumeRevisionId = savedRevisionId ?? serverRevisionId
      const resumeIndex = nextFeed.findIndex((item) => item.revision.id === resumeRevisionId)
      if (resumeIndex >= 0) setFeedIndex(resumeIndex)
    }).catch((nextError) => {
      if (!signal?.aborted && nextError instanceof Error && nextError.name !== 'AbortError') setError(nextError.message)
    }).finally(() => { if (!signal?.aborted) setLoading(false) })
  }, [courseId])

  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [load])

  useEffect(() => { if (refreshKey) void load() }, [load, refreshKey])

  useEffect(() => {
    if (!context) return
    setBoundContext(context)
    setStudioOpen(true)
    setGoal(context.kind === 'notes' ? `Turn ${context.label} into a concise, source-grounded short series.` : `Create a concise short series from ${context.label}.`)
    setSeriesTitle(context.label)
    onContextConsumed?.()
  }, [context, onContextConsumed])

  const feed = useMemo(() => buildShortsFeed(series), [series])
  const current = feed[Math.min(feedIndex, Math.max(feed.length - 1, 0))]
  useEffect(() => { onVisibleRevision?.(current?.revision) }, [current?.revision, onVisibleRevision])
  const selectedShort = series.flatMap((entry) => entry.shorts).find((short) => short.id === selectedShortId)
  const dirty = Boolean(selectedShort && editorSource && editorSource !== savedEditorSource)

  useEffect(() => { onDirtyChange?.(dirty) }, [dirty, onDirtyChange])
  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange])

  useEffect(() => {
    const hydrationKey = selectedShort ? selectedShort.id + ':' + selectedShort.version : ''
    if (editorHydration.current === hydrationKey) return
    editorHydration.current = hydrationKey
    const source = selectedShort ? JSON.stringify(selectedShort.definition, null, 2) : ''
    setEditorSource(source)
    setSavedEditorSource(source)
    setEditorError(undefined)
    setReviewNote(selectedShort?.review.note ?? '')
  }, [selectedShort])

  useEffect(() => {
    if (!current) return
    try { localStorage.setItem('tldr-shorts-last:' + courseId, String(current.revision.id)) } catch { /* The server session remains authoritative. */ }
  }, [courseId, current])

  useEffect(() => {
    if (!current) return
    const controller = new AbortController()
    shortsApi.session(current.series.id, controller.signal).then((session) => {
      if (controller.signal.aborted) return
      const merged = { ...session, watched_revision_ids: [...new Set([...session.watched_revision_ids, ...(sessionsRef.current[current.series.id]?.watched_revision_ids ?? [])])] }
      sessionsRef.current = { ...sessionsRef.current, [current.series.id]: merged }
      const resume = session.short_revision_id === current.revision.id ? session.time_seconds : 0
      setTime(resume)
      if (audioRef.current) audioRef.current.currentTime = resume
    }).catch(() => undefined)
    return () => controller.abort()
  }, [current])

  useEffect(() => {
    if (!active) {
      audioRef.current?.pause()
      workspaceRef.current?.querySelectorAll<HTMLMediaElement>('video,audio').forEach((media) => media.pause())
      setPlaying(false)
    }
  }, [active])

  useEffect(() => {
    if (!active || !playing) return
    let frame = 0
    const draw = () => {
      if (audioRef.current) setTime(audioRef.current.currentTime)
      frame = requestAnimationFrame(draw)
    }
    frame = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(frame)
  }, [active, playing])

  useEffect(() => {
    if (feedIndex >= feed.length) setFeedIndex(Math.max(0, feed.length - 1))
  }, [feed.length, feedIndex])

  const persistSession = (nextTime = time, watched = false) => {
    if (!current) return
    const previous = sessionsRef.current[current.series.id] ?? emptySession
    const next: ShortSession = {
      short_revision_id: current.revision.id,
      time_seconds: nextTime,
      watched_revision_ids: watched && !previous.watched_revision_ids.includes(current.revision.id) ? [...previous.watched_revision_ids, current.revision.id] : previous.watched_revision_ids,
    }
    sessionsRef.current = { ...sessionsRef.current, [current.series.id]: next }
    const seriesId = current.series.id
    sessionWrites.current[seriesId] = (sessionWrites.current[seriesId] ?? Promise.resolve()).catch(() => undefined).then(() => shortsApi.saveSession(seriesId, next)).catch(() => undefined)
  }

  const move = (direction: -1 | 1, continuePlaying = false, skipPersist = false) => {
    if (!feed.length) return
    if (!skipPersist) persistSession()
    audioRef.current?.pause()
    autoAdvance.current = continuePlaying
    setPlaying(false)
    setFeedIndex((index) => adjacentFeedIndex(feed.length, index, direction))
  }

  const startPlayback = () => {
    const audio = audioRef.current
    if (!audio) return
    audio.muted = muted
    void audio.play().then(() => setPlaying(true)).catch(() => onNotice('Playback needs a click in this browser. Press Play again.'))
  }

  const replay = () => {
    setTime(0)
    if (audioRef.current) audioRef.current.currentTime = 0
    startPlayback()
  }

  const handleEnded = () => {
    persistSession(current?.revision.manifest.duration_seconds ?? time, true)
    const next = feed[feedIndex + 1]
    if (next && next.series.id === current?.series.id) move(1, true, true)
    else { autoAdvance.current = false; setPlaying(false) }
  }

  const parseDefinition = (): LiveDefinition | undefined => {
    try {
      const value = JSON.parse(editorSource) as LiveDefinition
      if (value.version !== 1 || value.purpose !== 'short_example' || !Array.isArray(value.segments) || !Array.isArray(value.scenes)) throw new Error('Use a version 1 short_example definition with scenes and segments arrays.')
      setEditorError(undefined)
      return value
    } catch (nextError) {
      setEditorError(nextError instanceof Error ? nextError.message : 'The definition is not valid JSON.')
      return undefined
    }
  }

  const replaceShort = (next: CourseShort) => setSeries((items) => items.map((entry) => entry.id === next.series_id ? { ...entry, shorts: entry.shorts.map((short) => short.id === next.id ? next : short) } : entry))

  const saveDefinition = async () => {
    if (!selectedShort) return
    const definition = parseDefinition()
    if (!definition) return
    setBusy('save')
    try {
      const next = await shortsApi.updateShort(selectedShort.id, { version: selectedShort.version, definition, title: definition.title })
      replaceShort(next)
      const source = JSON.stringify(next.definition, null, 2)
      setEditorSource(source)
      setSavedEditorSource(source)
      onNotice(`Saved ${next.title} as version ${next.version}. Its previous approval no longer applies.`)
    } catch (nextError) { onNotice(nextError instanceof Error ? nextError.message : 'The short definition could not be saved.') }
    finally { setBusy(undefined) }
  }

  const review = async (decision: 'approve' | 'reject') => {
    if (!selectedShort || dirty) { onNotice('Save this exact definition before reviewing it.'); return }
    if (!reviewNote.trim()) { onNotice('Add a review note before recording this decision.'); return }
    setBusy(decision)
    try {
      const next = await shortsApi.reviewShort(selectedShort.id, { version: selectedShort.version, decision, note: reviewNote.trim() })
      replaceShort(next)
      setReviewNote(next.review.note)
      onNotice(`${decision === 'approve' ? 'Approved' : 'Rejected'} version ${next.version} for ${next.title}.`)
    } catch (nextError) { onNotice(nextError instanceof Error ? nextError.message : 'The review could not be recorded.') }
    finally { setBusy(undefined) }
  }

  const compile = async () => {
    if (!selectedShort || !isExactApprovedVersion(selectedShort)) { onNotice('Approve this exact saved version before compiling it.'); return }
    setBusy('compile')
    try { const { job } = await shortsApi.compileShort(selectedShort.id); onJobCreated(job); onNotice('Building this Short. You can follow it in Activity.') }
    catch (nextError) { onNotice(nextError instanceof Error ? nextError.message : 'Compilation could not start.') }
    finally { setBusy(undefined) }
  }

  const shuffle = async () => {
    if (!selectedShort) return
    setBusy('shuffle')
    try { const result = await shortsApi.shuffleShort(selectedShort.id); replaceShort(result.short); onNotice(result.revision ? 'Background shuffled into a new immutable revision.' : 'A new background was selected for the draft.') }
    catch (nextError) { onNotice(nextError instanceof Error ? nextError.message : 'The background could not be shuffled.') }
    finally { setBusy(undefined) }
  }

  const exportVideo = async () => {
    if (!selectedShort || !isCurrentCompiledRevision(selectedShort)) { onNotice('Compile this exact approved version before exporting it.'); return }
    setBusy('export')
    try { const { job } = await shortsApi.exportRevision(selectedShort.latest_revision.id); onJobCreated(job); onNotice('Portrait export was added to Activity.') }
    catch (nextError) { onNotice(nextError instanceof Error ? nextError.message : 'Export could not start.') }
    finally { setBusy(undefined) }
  }

  const propose = async () => {
    const contentRevisionIds = contentRevisionIdsForContext(boundContext)
    const lessonRevisionId = boundContext?.kind === 'lesson' ? boundContext.lessonRevisionId : undefined
    if (!contentRevisionIds.length && !lessonRevisionId) { onNotice('Open accepted Notes or a saved Lesson revision, then choose Make Shorts.'); return }
    setBusy('propose')
    try {
      const result = await shortsApi.proposeSeries(courseId, { content_revision_ids: contentRevisionIds, ...(lessonRevisionId ? { parent_revision_id: lessonRevisionId } : {}), goal: goal.trim() })
      onJobCreated(result.job)
      onNotice('Planning your Shorts. The topics appear below when they are ready to review.')
    } catch (nextError) { onNotice(nextError instanceof Error ? nextError.message : 'Short topic proposals could not start.') }
    finally { setBusy(undefined) }
  }

  const createManual = async () => {
    const definition = parseDefinition()
    if (!definition) return
    const contentRevisionIds = contentRevisionIdsForContext(boundContext)
    const lessonRevisionId = boundContext?.kind === 'lesson' ? boundContext.lessonRevisionId : undefined
    setBusy('create')
    try {
      const created = await shortsApi.createSeries(courseId, { title: seriesTitle.trim() || definition.title, content_revision_ids: contentRevisionIds, ...(lessonRevisionId ? { parent_revision_id: lessonRevisionId } : {}), parts: [{ title: definition.title, definition }] })
      setSeries((items) => [...items, created])
      setSelectedShortId(created.shorts[0]?.id)
      onNotice('Draft short series created. Review each exact version before compiling.')
    } catch (nextError) { onNotice(nextError instanceof Error ? nextError.message : 'The short series could not be created.') }
    finally { setBusy(undefined) }
  }

  const unchecked = uncheckedCount(editorSource)
  const planJob = shortJobNote(jobs, (job) => job.kind === 'short_propose')
  const partJob = selectedShort && shortJobNote(jobs, (job) => job.short_id === selectedShort.id || (job.short_revision_id != null && job.short_revision_id === selectedShort.latest_revision?.id))

  const openYoutube = (revision: ShortRevision) => {
    audioRef.current?.pause()
    setPlaying(false)
    persistSession()
    setYoutubeTarget(revision)
  }

  return <section ref={workspaceRef} className="shorts-workspace" aria-label="Course Shorts">
    <header className="shorts-header"><div><span className="study-eyebrow">Course-only study feed</span><h1>Shorts</h1><p>Approved course explanations, in series order. Watching never marks a concept mastered.</p></div><button className="study-button" type="button" onClick={() => setStudioOpen((value) => !value)} aria-expanded={studioOpen}>{studioOpen ? 'Close studio' : 'Shorts studio'}</button></header>
    {loading ? <div className="shorts-empty" role="status">Loading course Shorts…</div> : error ? <div className="shorts-empty" role="alert"><strong>Shorts unavailable</strong><p>{error}</p><button className="study-button" type="button" onClick={() => void load()}>Try again</button></div> : feed.length && current ? <>
      <div className="shorts-feed">
        <div className="shorts-stage" onPointerDown={(event) => { swipeStart.current = event.clientY }} onPointerCancel={() => { swipeStart.current = undefined }} onPointerUp={(event) => { const start = swipeStart.current; swipeStart.current = undefined; if (start === undefined || Math.abs(start - event.clientY) < 48) return; move(start > event.clientY ? 1 : -1) }}><ShortComposition definition={current.revision.definition} manifest={current.revision.manifest} time={time} playing={active && playing} captions={captions} /></div>
        <audio ref={audioRef} key={current.revision.id} src={current.revision.manifest.audio_url} muted={muted} preload="metadata" onCanPlay={() => { if (autoAdvance.current && active) { autoAdvance.current = false; startPlayback() } }} onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onTimeUpdate={(event) => { const next = event.currentTarget.currentTime; setTime(next); const second = Math.floor(next); if (second > 0 && second % 3 === 0 && second !== lastPersistedSecond.current) { lastPersistedSecond.current = second; persistSession(next) } }} onEnded={handleEnded} />
        <div className="shorts-controls"><button type="button" onClick={() => move(-1)} aria-label="Previous short">Previous</button><button className="shorts-play" type="button" onClick={playing ? () => audioRef.current?.pause() : startPlayback}>{playing ? 'Pause' : time > 0 ? 'Resume' : 'Play'}</button><button type="button" onClick={() => move(1)} aria-label="Next short">Next</button><button type="button" onClick={replay}>Replay</button><button type="button" aria-pressed={captions} onClick={() => setCaptions((value) => !value)}>Captions {captions ? 'on' : 'off'}</button><button type="button" aria-pressed={muted} onClick={() => { const next = !muted; setMuted(next); if (audioRef.current) audioRef.current.muted = next }}>Sound {muted ? 'off' : 'on'}</button></div>
        <div className="shorts-meta"><div><strong>{current.series.title}</strong><span>Part {current.revision.part_index} of {current.revision.part_count} · {feedIndex + 1} of {feed.length}</span></div><div className="study-actions"><button className="study-button primary compact" type="button" onClick={() => openYoutube(current.revision)}>Upload to YouTube</button><button className="study-button compact" type="button" onClick={() => { audioRef.current?.pause(); setPlaying(false); persistSession(); onOpenBinding(bindingForShort(current)) }}>Open full explanation</button></div></div>
      </div>
    </> : <div className="shorts-empty"><strong>No approved Shorts yet</strong><p>Create a bounded series from accepted notes or a saved lesson, then review and compile each exact version.</p><button className="study-button primary" type="button" onClick={() => setStudioOpen(true)}>Open Shorts studio</button></div>}

    <YouTubePublisher key={courseId} courseId={courseId} active={active} revision={youtubeTarget} onClose={() => setYoutubeTarget(undefined)} onJobCreated={onJobCreated} onNotice={onNotice} onReview={(shortId) => {
      if (dirty && selectedShortId !== shortId && !window.confirm('Discard the unsaved short definition?')) return
      setSelectedShortId(shortId)
      setStudioOpen(true)
      setYoutubeTarget(undefined)
    }} />

    <section className="shorts-studio" hidden={!studioOpen} aria-label="Shorts authoring studio">
      <header><div><h2>Shorts studio</h2><p>Plan topics from your notes, check each script, then approve and build it. Finished Shorts appear in the feed.</p></div><button className="study-button" type="button" onClick={() => void load()}>Refresh</button></header>
      <div className="shorts-proposal"><label>Series title<input value={seriesTitle} onChange={(event) => setSeriesTitle(event.target.value)} /></label><label>What should these Shorts cover?<textarea rows={3} value={goal} onChange={(event) => setGoal(event.target.value)} /></label><div className="study-actions"><button className="study-button primary" type="button" disabled={Boolean(busy) || !goal.trim()} onClick={() => void propose()}>{busy === 'propose' ? 'Queuing…' : 'Plan topics'}</button><span>{boundContext ? `From ${boundContext.label}` : 'Choose Make Shorts from accepted Notes or a saved Lesson.'}</span></div>{planJob && <p className={planJob.failed ? 'field-error' : 'form-hint'} role={planJob.failed ? 'alert' : 'status'}>{planJob.text}</p>}</div>
      <div className="shorts-editor-grid">
        <aside className="shorts-series-list"><h3>Parts</h3>{series.length ? series.map((entry) => <section key={entry.id}><strong>{entry.title}</strong>{[...entry.shorts].sort((a, b) => a.order - b.order).map((short) => <button type="button" key={short.id} className={short.id === selectedShortId ? 'active' : ''} onClick={() => { if (!dirty || window.confirm('Discard the unsaved short definition?')) setSelectedShortId(short.id) }}><span>{short.order}. {short.title}</span><small>{isCurrentCompiledRevision(short) ? 'published' : isExactApprovedVersion(short) ? 'approved, ready to build' : short.review.decision === 'reject' ? 'changes requested' : 'pending review'} · v{short.version}</small></button>)}</section>) : <p>No series yet.</p>}</aside>
        <main className="shorts-definition-editor">{selectedShort ? <>
          <div className="shorts-version"><div><strong>{selectedShort.title}</strong><span>Version {selectedShort.version} · {selectedShort.review.reviewed_version === selectedShort.version ? ({ approve: 'approved', reject: 'changes requested' }[selectedShort.review.decision as string] ?? 'pending') : 'unreviewed changes'}</span></div><div className="study-actions"><button className="study-button" type="button" disabled={Boolean(busy) || !dirty} onClick={() => void saveDefinition()}>{busy === 'save' ? 'Saving…' : 'Save version'}</button><button className="study-button" type="button" disabled={Boolean(busy)} onClick={() => void shuffle()}>{busy === 'shuffle' ? 'Shuffling…' : 'Shuffle background'}</button></div></div>
          <ShortScriptFields source={editorSource} onChange={(source) => { setEditorSource(source); setEditorError(undefined) }} />
          <details className="short-advanced"><summary>Full definition (JSON)</summary><textarea aria-label="Definition JSON" value={editorSource} onChange={(event) => { setEditorSource(event.target.value); setEditorError(undefined) }} spellCheck={false} /></details>{editorError && <p className="field-error" role="alert">{editorError}</p>}
          <div className="shorts-review"><p className="form-hint" role="status">{unchecked > 0 ? `${unchecked} item${unchecked === 1 ? '' : 's'} left to check before you can approve.` : dirty ? 'Save this version, then approve it.' : ''}</p><label>Review note<textarea rows={2} value={reviewNote} onChange={(event) => setReviewNote(event.target.value)} /></label><div className="study-actions"><button className="study-button" type="button" disabled={Boolean(busy) || dirty || !reviewNote.trim()} onClick={() => void review('reject')}>Request changes</button><button className="study-button primary" type="button" disabled={Boolean(busy) || dirty || !reviewNote.trim() || unchecked > 0} onClick={() => void review('approve')}>Approve v{selectedShort.version}</button><button className="study-button" type="button" disabled={Boolean(busy) || !isExactApprovedVersion(selectedShort)} onClick={() => void compile()}>{busy === 'compile' ? 'Queuing…' : 'Build'}</button><button className="study-button" type="button" disabled={Boolean(busy) || !isCurrentCompiledRevision(selectedShort)} onClick={() => void exportVideo()}>{busy === 'export' ? 'Queuing…' : 'Prepare download'}</button><button className="study-button primary" type="button" disabled={Boolean(busy) || !isCurrentCompiledRevision(selectedShort)} onClick={() => selectedShort.latest_revision && openYoutube(selectedShort.latest_revision)}>Upload to YouTube</button></div>{partJob && <p className={partJob.failed ? 'field-error' : 'form-hint'} role={partJob.failed ? 'alert' : 'status'}>{partJob.text}</p>}</div>
        </> : <><p>Choose a part to read its script, change it and approve it.</p><details className="short-advanced"><summary>Create a part from JSON</summary><textarea aria-label="Definition JSON" value={editorSource} onChange={(event) => setEditorSource(event.target.value)} spellCheck={false} /><button className="study-button" type="button" disabled={!editorSource.trim() || Boolean(busy)} onClick={() => void createManual()}>Create part</button></details></>}</main>
      </div>
    </section>
  </section>
}
