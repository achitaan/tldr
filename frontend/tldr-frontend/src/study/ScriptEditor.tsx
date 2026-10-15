import { useEffect, useMemo, useRef, useState } from 'react'
import { MathText } from '../components/MathText'
import { studyApi } from './api'
import type { LiveDefinition, LiveDraft, StudyJob, ValidationResult } from './types'

function emptyLiveDefinition(title = 'Worked example'): LiveDefinition {
  return {
    version: 1,
    title,
    purpose: 'short_example',
    style_version: 1,
    content_refs: [],
    plan: { version: 2, goal: '', prerequisites: [], glossary: [], claims: [] },
    scenes: [],
    segments: [],
    practice: [],
    bindings: [],
  }
}

type Props = {
  lessonId: number
  lessonTitle: string
  draft: LiveDraft | null
  onDraft: (draft: LiveDraft) => void
  onJobCreated: (job: StudyJob) => void
  onNotice: (text: string) => void
}

export function ScriptEditor({ lessonId, lessonTitle, draft, onDraft, onJobCreated, onNotice }: Props) {
  const [source, setSource] = useState(() => JSON.stringify(draft?.definition ?? emptyLiveDefinition(lessonTitle), null, 2))
  const [parseError, setParseError] = useState<string>()
  const [validation, setValidation] = useState<ValidationResult>()
  const [busy, setBusy] = useState<'save' | 'validate' | 'compile'>()
  const errorRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    setSource(JSON.stringify(draft?.definition ?? emptyLiveDefinition(lessonTitle), null, 2))
    setParseError(undefined)
    setValidation(undefined)
  }, [draft?.version, draft?.definition, lessonId, lessonTitle])

  const parsed = useMemo(() => {
    try {
      const value = JSON.parse(source) as unknown
      if (!isLiveDefinition(value)) throw new Error('The script must include version 1, a plan, and scene, segment, practice, binding, and content reference arrays.')
      return value as LiveDefinition
    } catch (error) {
      return error instanceof Error ? error : new Error('The script is not valid JSON.')
    }
  }, [source])

  const requireDefinition = () => {
    if (parsed instanceof Error) {
      setParseError(parsed.message)
      window.requestAnimationFrame(() => errorRef.current?.focus())
      return undefined
    }
    setParseError(undefined)
    return parsed
  }

  const save = async () => {
    const definition = requireDefinition()
    if (!definition) return
    setBusy('save')
    try {
      const next = await studyApi.saveLiveDraft(lessonId, { base_version: draft?.version ?? null, definition })
      onDraft(next)
      onNotice(`Draft version ${next.version} saved.`)
    } catch (error) {
      onNotice(error instanceof Error ? error.message : 'The live draft could not be saved.')
    } finally {
      setBusy(undefined)
    }
  }

  const validate = async () => {
    const definition = requireDefinition()
    if (!definition) return
    setBusy('validate')
    try {
      const result = await studyApi.validateLive(lessonId, definition)
      setValidation(result)
      if (result.valid) onNotice('The live script is valid.')
      else window.requestAnimationFrame(() => errorRef.current?.focus())
    } catch (error) {
      onNotice(error instanceof Error ? error.message : 'The live script could not be validated.')
    } finally {
      setBusy(undefined)
    }
  }

  const compile = async () => {
    if (!draft) {
      onNotice('Save the script before compiling it.')
      return
    }
    setBusy('compile')
    try {
      const { job } = await studyApi.compileLive(lessonId, draft.version)
      onJobCreated(job)
      onNotice('Live lesson compilation was added to the activity queue.')
    } catch (error) {
      onNotice(error instanceof Error ? error.message : 'The live lesson could not be compiled.')
    } finally {
      setBusy(undefined)
    }
  }

  const markReviewed = () => {
    const definition = requireDefinition()
    if (!definition) return
    const reviewed: LiveDefinition = {
      ...definition,
      plan: { ...definition.plan, claims: definition.plan.claims.map((claim) => ({ ...claim, review: 'accepted' })) },
      segments: definition.segments.map((segment) => ({ ...segment, review: 'accepted' })),
    }
    setSource(JSON.stringify(reviewed, null, 2))
    setValidation(undefined)
    onNotice('Claims and segments marked reviewed. Save once more to record this explicit approval.')
  }

  const preview = parsed instanceof Error ? undefined : parsed
  return (
    <section className="script-editor" aria-labelledby="live-script-heading">
      <header className="study-section-heading">
        <div><span className="study-eyebrow">Editable source</span><h2 id="live-script-heading">Narrated lesson script</h2><p>The complete versioned definition is editable. Compilation creates a revision only after server validation succeeds.</p></div>
        <div className="study-actions">
          <button type="button" className="study-button" disabled={Boolean(busy)} onClick={() => void validate()}>{busy === 'validate' ? 'Validating…' : 'Validate'}</button>
          <button type="button" className="study-button" disabled={Boolean(busy) || parsed instanceof Error} onClick={markReviewed}>Mark reviewed</button>
          <button type="button" className="study-button" disabled={Boolean(busy)} onClick={() => void save()}>{busy === 'save' ? 'Saving…' : `Save${draft ? ` v${draft.version + 1}` : ' draft'}`}</button>
          <button type="button" className="study-button primary" disabled={Boolean(busy) || !draft} onClick={() => void compile()}>{busy === 'compile' ? 'Queuing…' : 'Compile lesson'}</button>
        </div>
      </header>
      {(parseError || (validation && !validation.valid)) && (
        <div className="study-error-summary" ref={errorRef} tabIndex={-1} role="alert">
          <strong>Review the script before continuing.</strong>
          {parseError && <p>{parseError}</p>}
          {validation?.issues.length ? <ul>{validation.issues.map((issue, index) => <li key={`${typeof issue === 'string' ? 'definition' : issue.path ?? 'script'}-${index}`}>{typeof issue === 'string' ? issue : <><code>{issue.path ?? 'definition'}</code>: {issue.message}</>}</li>)}</ul> : null}
        </div>
      )}
      {validation?.valid && <p className="study-success" role="status">Valid definition. Save this exact text before compiling.</p>}
      <div className="script-editor-grid">
        <label className="script-source-label" htmlFor="live-script-source">Full JSON definition<textarea id="live-script-source" value={source} onChange={(event) => { setSource(event.target.value); setValidation(undefined); setParseError(undefined) }} spellCheck={false} aria-describedby="live-script-help" /></label>
        <aside className="script-preview" aria-label="Script preview">
          <span className="study-eyebrow">Preview</span>
          <h3>{preview?.title || 'Untitled lesson'}</h3>
          <p id="live-script-help">{preview ? `${preview.scenes.length} scenes · ${preview.segments.length} narrated segments · ${preview.practice.length} optional practice checks` : 'Fix the JSON syntax to restore the preview.'}</p>
          {preview?.plan.goal && <div className="script-preview-block"><strong>Goal</strong><p>{preview.plan.goal}</p></div>}
          {preview?.segments.slice(0, 4).map((segment) => <div className="script-preview-block" key={segment.id}><strong>{segment.id}</strong><MathText text={segment.text} /></div>)}
          {preview && preview.segments.length > 4 && <p className="study-muted">And {preview.segments.length - 4} more segments.</p>}
        </aside>
      </div>
    </section>
  )
}

function isLiveDefinition(value: unknown): value is LiveDefinition {
  if (!value || typeof value !== 'object') return false
  const record = value as Record<string, unknown>
  const plan = record.plan
  const planRecord = plan && typeof plan === 'object' ? plan as Record<string, unknown> : undefined
  const styleVersion = record.style_version
  const segments = record.segments
  return record.version === 1 && typeof record.title === 'string' && record.purpose === 'short_example'
    && typeof styleVersion === 'number' && Number.isInteger(styleVersion) && styleVersion >= 1 && styleVersion <= 1000
    && Array.isArray(record.content_refs) && Array.isArray(record.scenes) && Array.isArray(segments) && Array.isArray(record.practice) && Array.isArray(record.bindings)
    && record.scenes.every((scene) => Boolean(scene && typeof scene === 'object'))
    && segments.every((segment) => Boolean(segment && typeof segment === 'object' && typeof (segment as Record<string, unknown>).id === 'string' && typeof (segment as Record<string, unknown>).text === 'string'))
    && Boolean(planRecord && planRecord.version === 2 && typeof planRecord.goal === 'string' && Array.isArray(planRecord.claims) && planRecord.claims.every((claim) => Boolean(claim && typeof claim === 'object')))
}
