import { flushSync } from 'react-dom'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { MathText } from '../components/MathText'
import { studyApi } from './api'
import { evaluate, evaluateQuadratic, evaluateTiming, formatClock, parseNanosecondsToPicoseconds, segmentAt, stableTimeForSegment } from './model'
import { StudyDiagram } from './StudyDiagram'
import type { LiveManifestPractice, LiveRevision, LiveSession, TutorContext } from './types'

type Props = {
  revision: LiveRevision
  initialSession?: LiveSession
  active?: boolean
  onContext: (context: TutorContext) => void
  onSession: (session: LiveSession) => void
  onNotice: (text: string) => void
  seekRequest?: { sequence: number; time: number }
}

export function LiveLessonPlayer({ revision, initialSession, active = true, onContext, onSession, onNotice, seekRequest }: Props) {
  const audioRef = useRef<HTMLAudioElement>(null)
  const stageRef = useRef<HTMLDivElement>(null)
  const frameRef = useRef<number>()
  const lastTimeRef = useRef(initialSession?.time_seconds ?? 0)
  const practiceEnabledRef = useRef(initialSession?.practice_enabled ?? false)
  const handledPracticeRef = useRef(new Set<string>())
  const initialSessionRef = useRef(initialSession)
  initialSessionRef.current = initialSession
  const [time, setTime] = useState(initialSession?.time_seconds ?? 0)
  const [playing, setPlaying] = useState(false)
  const [practiceEnabled, setPracticeEnabled] = useState(initialSession?.practice_enabled ?? false)
  const [practice, setPractice] = useState<LiveManifestPractice>()
  const [response, setResponse] = useState('')
  const [practiceMessage, setPracticeMessage] = useState<string>()
  const [practiceRevealed, setPracticeRevealed] = useState(false)
  const [practiceCanContinue, setPracticeCanContinue] = useState(false)
  const [hintIndex, setHintIndex] = useState(0)
  const [attemptBusy, setAttemptBusy] = useState(false)
  const [overrides, setOverrides] = useState<Record<string, number>>({})
  const [explorationTime, setExplorationTime] = useState<number>()
  const [popout, setPopout] = useState(false)
  const [captionsEnabled, setCaptionsEnabled] = useState(true)
  const [playbackRate, setPlaybackRate] = useState(1)
  const [mediaStatus, setMediaStatus] = useState<'ready' | 'waiting' | 'stalled' | 'error'>('ready')
  const [ended, setEnded] = useState(false)
  const { live_definition: definition, live_manifest: manifest } = revision

  useEffect(() => {
    audioRef.current?.pause()
    if (frameRef.current !== undefined) window.cancelAnimationFrame(frameRef.current)
    frameRef.current = undefined
    const startingSession = initialSessionRef.current
    const nextTime = Math.min(startingSession?.time_seconds ?? 0, manifest.duration_seconds)
    setTime(nextTime)
    lastTimeRef.current = nextTime
    setPracticeEnabled(startingSession?.practice_enabled ?? false)
    practiceEnabledRef.current = startingSession?.practice_enabled ?? false
    setOverrides({})
    setExplorationTime(undefined)
    setPractice(undefined)
    setPracticeRevealed(false)
    setPracticeCanContinue(false)
    setHintIndex(0)
    handledPracticeRef.current.clear()
    setEnded(false)
  }, [revision.id, manifest.duration_seconds])

  useEffect(() => {
    if (active) return
    audioRef.current?.pause()
    setPlaying(false)
  }, [active])

  useEffect(() => () => {
    if (frameRef.current !== undefined) window.cancelAnimationFrame(frameRef.current)
  }, [])

  useEffect(() => {
    if (!seekRequest) return
    const next = Math.max(0, Math.min(seekRequest.time, manifest.duration_seconds))
    audioRef.current?.pause()
    if (audioRef.current) audioRef.current.currentTime = next
    setPlaying(false)
    setTime(next)
    lastTimeRef.current = next
    setOverrides({})
    setExplorationTime(undefined)
    setPractice(undefined)
    setEnded(false)
  }, [seekRequest, manifest.duration_seconds])

  const stopFrameLoop = () => {
    if (frameRef.current !== undefined) window.cancelAnimationFrame(frameRef.current)
    frameRef.current = undefined
  }

  const checkPractice = (previous: number, current: number) => {
    if (!practiceEnabledRef.current || current <= previous || practice) return false
    const checkpoint = manifest.practice.find((item) => !handledPracticeRef.current.has(item.id) && ((item.time_seconds === 0 && previous === 0) || (item.time_seconds > previous && item.time_seconds <= current)))
    if (!checkpoint) return false
    handledPracticeRef.current.add(checkpoint.id)
    audioRef.current?.pause()
    setPlaying(false)
    setPractice(checkpoint)
    setResponse('')
    setPracticeMessage(undefined)
    setPracticeRevealed(false)
    setPracticeCanContinue(false)
    setHintIndex(0)
    return true
  }

  const drawFromAudio = () => {
    const audio = audioRef.current
    if (!audio) return
    const next = Math.min(audio.currentTime, manifest.duration_seconds)
    const previous = lastTimeRef.current
    lastTimeRef.current = next
    setTime(next)
    if (checkPractice(previous, next) || audio.paused || audio.ended) {
      if (audio.ended) {
        setPlaying(false)
        setEnded(true)
        onSession({ time_seconds: manifest.duration_seconds, practice_enabled: practiceEnabledRef.current })
      }
      stopFrameLoop()
      return
    }
    frameRef.current = window.requestAnimationFrame(drawFromAudio)
  }

  const play = async () => {
    const audio = audioRef.current
    if (!audio || !active) return
    if (ended || audio.currentTime >= manifest.duration_seconds) {
      audio.currentTime = 0
      lastTimeRef.current = 0
      setTime(0)
      setEnded(false)
    }
    if (Object.keys(overrides).length || explorationTime !== undefined) {
      flushSync(() => { setOverrides({}); setExplorationTime(undefined); setTime(audio.currentTime) })
    }
    try {
      await audio.play()
      setMediaStatus('ready')
      setPlaying(true)
      stopFrameLoop()
      frameRef.current = window.requestAnimationFrame(drawFromAudio)
    } catch {
      onNotice('Narration could not start. Check that the compiled audio asset is available.')
    }
  }

  const pause = () => {
    const audio = audioRef.current
    audio?.pause()
    stopFrameLoop()
    setPlaying(false)
    const exactTime = audio?.currentTime ?? time
    setTime(exactTime)
    onSession({ time_seconds: exactTime, practice_enabled: practiceEnabledRef.current })
  }

  const seek = (next: number) => {
    const bounded = Math.max(0, Math.min(next, manifest.duration_seconds))
    if (audioRef.current) audioRef.current.currentTime = bounded
    lastTimeRef.current = bounded
    setTime(bounded)
    setOverrides({})
    setExplorationTime(undefined)
    setPractice(undefined)
    setPracticeMessage(undefined)
    setPracticeRevealed(false)
    setPracticeCanContinue(false)
    setEnded(bounded >= manifest.duration_seconds)
    onSession({ time_seconds: bounded, practice_enabled: practiceEnabledRef.current })
  }

  const displayedTime = explorationTime ?? time
  const maskedObjects = useMemo(() => practice && !practiceRevealed ? practice.hidden_objects : [], [practice, practiceRevealed])
  const evaluation = useMemo(() => evaluate(definition, manifest, displayedTime, overrides, maskedObjects), [definition, manifest, displayedTime, overrides, maskedObjects])
  const currentIndex = evaluation.segment ? manifest.segments.findIndex((item) => item.id === evaluation.segment?.id) : -1

  const explore = () => {
    pause()
    const canonicalTime = audioRef.current?.currentTime ?? time
    const segment = segmentAt(manifest, canonicalTime)
    if (!segment) return
    const stableTime = stableTimeForSegment(segment)
    setExplorationTime(stableTime)
  }

  const attachContext = () => {
    pause()
    const canonicalTime = audioRef.current?.currentTime ?? time
    const contextEvaluation = explorationTime !== undefined
      ? evaluate(definition, manifest, explorationTime, overrides)
      : evaluate(definition, manifest, canonicalTime)
    const context: TutorContext = {
      version: 1,
      revision_id: revision.id,
      scene_id: contextEvaluation.scene?.id,
      segment_id: contextEvaluation.segment?.id,
      time_seconds: canonicalTime,
      object_ids: contextEvaluation.scene?.object_ids ?? [],
      overrides,
      ...(explorationTime !== undefined && contextEvaluation.segment ? { exploration_segment_id: contextEvaluation.segment.id } : {}),
      ...(practice && practice.segment_id === contextEvaluation.segment?.id ? { practice_id: practice.id } : {}),
      label: explorationTime !== undefined ? `Exploration from ${formatClock(canonicalTime)} · ${contextEvaluation.scene?.title ?? 'lesson visual'}` : `${formatClock(canonicalTime)} · ${contextEvaluation.scene?.title ?? definition.title}`,
    }
    onContext(context)
  }

  const actOnPractice = async (action: 'attempt' | 'hint' | 'reveal' | 'skip') => {
    if (!practice) return
    setAttemptBusy(true)
    try {
      await studyApi.attempt(revision.id, { practice_id: practice.id, action, response: action === 'attempt' ? response : '' })
      if (action === 'hint') { setPracticeMessage(practice.hints[hintIndex] ?? 'No further hint is available.'); setHintIndex((value) => value + 1) }
      else if (action === 'attempt') { setPracticeMessage('Response recorded. No mastery is inferred automatically.'); setPracticeCanContinue(true) }
      else if (action === 'reveal') { setPracticeMessage(practice.answer); setPracticeRevealed(true); setPracticeCanContinue(true) }
      else {
        setPractice(undefined)
        setPracticeMessage(undefined)
        setResponse('')
        setPracticeRevealed(false)
        setPracticeCanContinue(false)
        onNotice(action === 'skip' ? 'Practice check skipped.' : 'Practice response recorded.')
      }
    } catch (error) {
      setPracticeMessage(error instanceof Error ? error.message : 'The practice response could not be recorded.')
    } finally {
      setAttemptBusy(false)
    }
  }

  return (
    <section className="live-player" aria-labelledby="live-player-title" data-canonical-time={time} data-visual-time={displayedTime}>
      <audio ref={audioRef} src={manifest.audio_url} preload="metadata" onLoadedMetadata={(event) => { event.currentTarget.currentTime = Math.min(time, event.currentTarget.duration || manifest.duration_seconds); event.currentTarget.playbackRate = playbackRate }} onCanPlay={() => setMediaStatus('ready')} onWaiting={() => setMediaStatus('waiting')} onStalled={() => setMediaStatus('stalled')} onError={() => { setMediaStatus('error'); setPlaying(false); stopFrameLoop() }} onPause={() => setPlaying(false)} />
      <header className="study-section-heading"><div><span className="study-eyebrow">Live narrated lesson</span><h2 id="live-player-title">{definition.title}</h2><p>{definition.plan.goal}</p></div><div className="study-actions"><button className="study-button" type="button" onClick={attachContext}>Attach moment to tutor</button><button className="study-button" type="button" onClick={() => setPopout(true)}>Open visual</button></div></header>
      <div className="live-player-grid">
        <div className="live-stage" ref={stageRef}>
          <StudyDiagram evaluation={evaluation} />
          {captionsEnabled && (!practice || practiceRevealed) && <div className="live-caption" aria-live="polite"><span>{evaluation.scene?.title ?? 'Lesson'}</span><MathText text={evaluation.segment?.text ?? 'Choose a segment from the transcript.'} /></div>}
          {practice && !practiceRevealed && <div className="live-caption masked" role="status">Narration caption hidden during this practice check.</div>}
          {explorationTime !== undefined && <div className="exploration-panel"><div><strong>Exploration · nearest stable segment state at {formatClock(explorationTime)}</strong><span>Canonical narration remains paused at {formatClock(time)}. Resume restores its exact state and position.</span></div><ModelControls evaluation={evaluation} overrides={overrides} onChange={(next) => setOverrides(next)} /></div>}
          {mediaStatus !== 'ready' && <div className={`media-status ${mediaStatus}`} role="status"><span>{mediaStatus === 'waiting' ? 'Buffering narration…' : mediaStatus === 'stalled' ? 'Narration stalled.' : 'Narration audio could not be loaded.'}</span><button className="study-button compact" type="button" onClick={() => { const audio = audioRef.current; if (!audio) return; audio.load(); setMediaStatus('waiting') }}>Retry audio</button></div>}
          <div className="player-controls">
            <button className="player-main-button" type="button" disabled={!active} onClick={() => playing ? pause() : void play()}>{playing ? 'Pause' : ended ? 'Replay' : 'Play'} narration</button>
            <label className="timeline-label"><span className="sr-only">Lesson position</span><input type="range" min={0} max={manifest.duration_seconds} step="0.01" value={time} onChange={(event) => seek(Number(event.target.value))} /></label>
            <output>{formatClock(time)} / {formatClock(manifest.duration_seconds)}</output>
            <button className="study-button compact" type="button" disabled={currentIndex <= 0} onClick={() => seek(manifest.segments[currentIndex - 1]?.start_seconds ?? 0)}>Previous</button>
            <button className="study-button compact" type="button" disabled={currentIndex < 0 || currentIndex >= manifest.segments.length - 1} onClick={() => seek(manifest.segments[currentIndex + 1]?.start_seconds ?? manifest.duration_seconds)}>Next</button>
            <button className="study-button compact" type="button" disabled={!evaluation.segment} onClick={explore}>Explore values</button>
            <label className="speed-control">Speed<select aria-label="Narration speed" value={playbackRate} onChange={(event) => { const rate = Number(event.target.value); setPlaybackRate(rate); if (audioRef.current) audioRef.current.playbackRate = rate }}><option value={0.75}>0.75×</option><option value={1}>1×</option><option value={1.25}>1.25×</option><option value={1.5}>1.5×</option><option value={2}>2×</option></select></label>
            <button className="study-button compact" type="button" aria-pressed={captionsEnabled} onClick={() => setCaptionsEnabled((value) => !value)}>{captionsEnabled ? 'Hide captions' : 'Show captions'}</button>
            <button className="study-button compact" type="button" onClick={() => void stageRef.current?.requestFullscreen?.()}>Full screen</button>
          </div>
          <label className="practice-toggle"><input type="checkbox" checked={practiceEnabled} onChange={(event) => { const enabled = event.target.checked; setPracticeEnabled(enabled); practiceEnabledRef.current = enabled; onSession({ time_seconds: time, practice_enabled: enabled }) }} /> Pause for optional practice <span>Off by default</span></label>
        </div>
        <aside className="transcript" aria-label="Lesson transcript"><div className="transcript-heading"><span className="study-eyebrow">Transcript</span><strong>{manifest.segments.length} segments</strong></div>{practice && !practiceRevealed ? <div className="transcript-masked" role="status"><strong>Transcript paused for practice</strong><p>Reveal the guided result, submit a response, skip, or continue before reading ahead.</p></div> : manifest.segments.map((segment) => <button key={segment.id} type="button" className={segment.id === evaluation.segment?.id ? 'transcript-segment active' : 'transcript-segment'} aria-current={segment.id === evaluation.segment?.id ? 'true' : undefined} onClick={() => seek(segment.start_seconds)}><time>{formatClock(segment.start_seconds)}</time><span><strong>{definition.scenes.find((scene) => scene.id === segment.scene_id)?.title ?? segment.scene_id}</strong>{segment.text}</span></button>)}</aside>
      </div>
      {practice && <div className="practice-dialog-backdrop" role="presentation"><section className="practice-dialog" role="dialog" aria-modal="true" aria-labelledby="practice-question"><span className="study-eyebrow">Optional practice</span><h2 id="practice-question">{practice.question}</h2><p>Write your reasoning, request a hint, reveal the guided result, or skip. The answer stays hidden until you choose Reveal.</p><label>Your response<textarea value={response} onChange={(event) => setResponse(event.target.value)} autoFocus /></label>{practiceMessage && <p className="practice-message" role="status">{practiceMessage}</p>}<div className="study-actions"><button className="study-button" type="button" disabled={attemptBusy} onClick={() => void actOnPractice('hint')}>Hint</button><button className="study-button" type="button" disabled={attemptBusy} onClick={() => void actOnPractice('reveal')}>Reveal answer</button><button className="study-button" type="button" disabled={attemptBusy} onClick={() => void actOnPractice('skip')}>Skip</button>{practiceCanContinue && <button className="study-button" type="button" disabled={attemptBusy} onClick={() => { setPractice(undefined); setPracticeMessage(undefined); setPracticeRevealed(false); setPracticeCanContinue(false) }}>Continue</button>}<button className="study-button primary" type="button" disabled={attemptBusy || !response.trim()} onClick={() => void actOnPractice('attempt')}>Submit response</button></div></section></div>}
      {popout && <div className="study-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setPopout(false) }}><section className="study-modal" role="dialog" aria-modal="true" aria-labelledby="live-popout-title"><header><div><span className="study-eyebrow">Lesson visual</span><h2 id="live-popout-title">{evaluation.scene?.title ?? definition.title}</h2></div><button className="study-button" type="button" autoFocus onClick={() => setPopout(false)}>Close</button></header><StudyDiagram evaluation={evaluation} /></section></div>}
    </section>
  )
}

export function ModelControls({ evaluation, overrides, onChange }: { evaluation: ReturnType<typeof evaluate>; overrides: Record<string, number>; onChange: (overrides: Record<string, number>) => void }) {
  const controlId = useId()
  const [draftValues, setDraftValues] = useState<Record<string, string>>({})
  const [errors, setErrors] = useState<Record<string, string>>({})
  useEffect(() => { setDraftValues({}); setErrors({}) }, [evaluation.scene?.id])

  if (evaluation.timing) {
    const inputs = evaluation.timing.inputs
    const fields = [
      ['edge_ps', 'Clock edge'], ['setup_ps', 'Setup time'], ['hold_ps', 'Hold time'], ['valid_from_ps', 'Valid from'], ['valid_until_ps', 'Valid until'],
    ] as const
    return <div className="model-controls">{fields.map(([key, label]) => {
      const id = `${controlId}-timing-${key}`
      const shown = draftValues[key] ?? formatNsInput(inputs[key])
      return <label key={key} htmlFor={id}>{label} (ns)<input id={id} type="text" inputMode="decimal" value={shown} aria-invalid={Boolean(errors[key])} aria-describedby={errors[key] ? `${id}-error` : undefined} onChange={(event) => {
        const text = event.target.value
        setDraftValues((items) => ({ ...items, [key]: text }))
        try {
          const picoseconds = parseNanosecondsToPicoseconds(text)
          evaluateTiming({ ...inputs, [key]: picoseconds })
          setErrors((items) => { const next = { ...items }; delete next[key]; return next })
          onChange({ ...overrides, [key]: picoseconds })
        } catch (error) {
          setErrors((items) => ({ ...items, [key]: error instanceof Error ? error.message : 'Invalid timing value.' }))
        }
      }} />{errors[key] && <small className="field-error" id={`${id}-error`}>{errors[key]}</small>}</label>
    })}</div>
  }

  if (evaluation.quadratic) {
    const inputs = evaluation.quadratic.inputs
    return <div className="model-controls">{(['a', 'b', 'c', 'x', 'h'] as const).map((key) => {
      const id = `${controlId}-quadratic-${key}`
      const shown = draftValues[key] ?? String(inputs[key])
      return <label key={key} htmlFor={id}>{key}<input id={id} type="text" inputMode="decimal" value={shown} aria-invalid={Boolean(errors[key])} aria-describedby={errors[key] ? `${id}-error` : undefined} onChange={(event) => {
        const text = event.target.value
        setDraftValues((items) => ({ ...items, [key]: text }))
        const value = Number(text)
        try {
          if (!text.trim()) throw new RangeError('Enter a finite number.')
          evaluateQuadratic({ ...inputs, [key]: value })
          setErrors((items) => { const next = { ...items }; delete next[key]; return next })
          onChange({ ...overrides, [key]: value })
        } catch (error) {
          setErrors((items) => ({ ...items, [key]: error instanceof Error ? error.message : 'Invalid model value.' }))
        }
      }} />{errors[key] && <small className="field-error" id={`${id}-error`}>{errors[key]}</small>}</label>
    })}</div>
  }
  return null
}

function formatNsInput(picoseconds: number): string {
  return String(picoseconds / 1000)
}
