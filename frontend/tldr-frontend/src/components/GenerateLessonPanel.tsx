import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { formatPageNumbers } from '../lib/lessonWorkflow'
import type { Job, Lesson, LessonStudyScope, ServiceStatus, Source } from '../types'

type Props = { courseId: number | string; source?: Source; scope?: LessonStudyScope; status?: ServiceStatus; onClose: () => void; onStatus: (status: ServiceStatus) => void; onQueued: (job: Job) => void; onCreated: (lesson: Lesson | undefined, job: Job) => void }

export function GenerateLessonPanel({ courseId, source, scope, status, onClose, onStatus, onQueued, onCreated }: Props) {
  const [title, setTitle] = useState(scope?.label ?? '')
  const [goal, setGoal] = useState('Explain the key ideas, notation, assumptions, and worked examples in this selection.')
  const [minutes, setMinutes] = useState<10 | 15 | 20>(10)
  const [confirmed, setConfirmed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [checking, setChecking] = useState(false)
  const heading = useRef<HTMLHeadingElement>(null)
  const requestId = useRef(0)
  const scopeKey = JSON.stringify(scope)
  useEffect(() => { requestId.current++; setTitle(scope?.label ?? ''); setConfirmed(false); setError(''); setBusy(false); heading.current?.focus(); return () => { requestId.current++ } }, [scopeKey]) // eslint-disable-line react-hooks/exhaustive-deps
  const refreshStatus = async () => {
    setChecking(true)
    try { onStatus(await api.status()) } catch (nextError) { setError(nextError instanceof Error ? nextError.message : 'Status unavailable.') }
    finally { setChecking(false) }
  }
  const generate = async () => {
    if (!scope || !status?.generation_enabled || !confirmed || busy || !title.trim() || !goal.trim()) return
    const token = requestId.current
    setBusy(true)
    setError('')
    try {
      const result = await api.createLesson({ course: courseId, title: title.trim(), prompt: goal.trim(), target_minutes: minutes, study_scope: scope })
      const createdLesson: Lesson | undefined = result.lesson ?? (result.id !== undefined ? {
        id: result.id,
        course: result.course ?? courseId,
        title: result.title ?? title.trim(),
        created_at: result.created_at,
        revisions: result.revisions ?? [],
        study_scope: result.study_scope ?? scope,
        jobs: result.jobs?.length ? result.jobs : [result.job],
      } : undefined)
      // Course-level job tracking survives closing or changing this selection.
      onQueued(result.job)
      if (token === requestId.current) onCreated(createdLesson, result.job)
    } catch (nextError) { if (token === requestId.current) setError(nextError instanceof Error ? nextError.message : 'Generation could not start.') }
    finally { if (token === requestId.current) setBusy(false) }
  }
  const pageNumbers = source?.pages.filter(page => scope?.page_ids.includes(Number(page.id))).map(page => page.number) ?? []
  return <section className="lesson-generation-panel" aria-labelledby="generate-video-heading">
    <header><div><h2 id="generate-video-heading" ref={heading} tabIndex={-1}>Generate a video lesson</h2><p>Each request creates a separate lesson for the selected material. Existing videos remain available.</p></div><button className="study-button" type="button" disabled={busy} onClick={onClose}>Close generation</button></header>
    <div className="generation-selection"><strong>{source?.title ?? 'Choose a source first'}</strong><span>{scope?.kind === 'document' ? `Document / lecture · ${pageNumbers.length} pages` : `${scope?.label ?? 'No selection'} · ${formatPageNumbers(pageNumbers)}`}</span></div>
    {!status?.generation_enabled && <div className="generation-unavailable" role="status"><strong>AI generation is unavailable</strong><p>Local playback, Notes, and rendering saved scripts still work.</p><ul>{status?.configuration_issues.map(issue => <li key={issue}>{issue}</li>)}</ul>{status?.quota_paused && <p>Quota is paused. Resume explicitly from Activity after it resets.</p>}<button className="study-button" type="button" disabled={checking} onClick={() => void refreshStatus()}>{checking ? 'Checking…' : 'Check setup again'}</button></div>}
    <label>Lesson title<input maxLength={240} value={title} onChange={event => { setTitle(event.target.value); setConfirmed(false) }} /></label>
    <label>Learning goal<textarea rows={3} maxLength={4000} value={goal} onChange={event => { setGoal(event.target.value); setConfirmed(false) }} /></label>
    <label>Target duration<select aria-label="Target duration" value={minutes} onChange={event => { setMinutes(Number(event.target.value) as typeof minutes); setConfirmed(false) }}><option value={10}>10 minutes</option><option value={15}>15 minutes</option><option value={20}>20 minutes</option></select></label>
    <p>The configured provider proposes a source-linked storyboard. Review the narration and evidence, then render the video. This does not approve or publish it automatically.</p>
    <label className="generation-consent"><input type="checkbox" checked={confirmed} disabled={!status?.generation_enabled || busy} onChange={event => setConfirmed(event.target.checked)} /> Send only this selection to {status?.provider ?? 'the configured provider'} to propose this lesson.</label>
    {error && <p className="field-error" role="alert">{error}</p>}
    <button className="study-button primary" type="button" disabled={!scope || !status?.generation_enabled || !confirmed || busy || !title.trim() || !goal.trim()} onClick={() => void generate()}>{busy ? 'Queuing…' : 'Generate video draft'}</button>
  </section>
}
