import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { MathText } from '../components/MathText'
import { studyApi } from './api'
import { evaluate, stableTimeForSegment } from './model'
import { StudyDiagram } from './StudyDiagram'
import { ModelControls } from './LiveLessonPlayer'
import type { ContentBlock, ContentDocument, ContentRevision, LiveRevision, SourcePageSummary, SourceSummary, StudyJob } from './types'

type Props = {
  source?: SourceSummary
  liveRevision?: LiveRevision
  onJobCreated: (job: StudyJob) => void
  onNotice: (text: string) => void
  onNavigate?: (binding: { revisionId: number; segmentId: string }) => void
  onRevisionChange?: (revision?: ContentRevision) => void
  onDirtyChange?: (dirty: boolean) => void
  onMakeShorts?: (revision: ContentRevision) => void
  focusRevisionId?: number
}

export function NotesWorkspace({ source, liveRevision, onNotice, onNavigate, onRevisionChange, onDirtyChange, onMakeShorts, focusRevisionId }: Props) {
  const headingId = useId()
  const [revisions, setRevisions] = useState<ContentRevision[]>([])
  const [revisionId, setRevisionId] = useState<number>()
  const [document, setDocument] = useState<ContentDocument>()
  const [isProposal, setIsProposal] = useState(false)
  const [editing, setEditing] = useState(false)
  const [compare, setCompare] = useState(false)
  const [busy, setBusy] = useState<'save' | 'accept' | 'extract'>()
  const [error, setError] = useState<string>()
  const [popoutBlock, setPopoutBlock] = useState<string>()
  const headingRef = useRef<HTMLHeadingElement>(null)

  const sourceId = source?.id
  useEffect(() => {
    if (sourceId === undefined) {
      setRevisions([])
      setRevisionId(undefined)
      setDocument(undefined)
      setIsProposal(false)
      return
    }
    const controller = new AbortController()
    setError(undefined)
    setRevisions([])
    setRevisionId(undefined)
    setDocument(undefined)
    setIsProposal(false)
    studyApi.contentRevisions(sourceId, controller.signal).then((items) => {
      setRevisions(items)
      const accepted = [...items].filter((item) => item.accepted).sort((a, b) => b.number - a.number)[0]
      setRevisionId(accepted?.id)
      setDocument(accepted ? structuredClone(accepted.document) : undefined)
      setIsProposal(false)
    }).catch((nextError) => {
      if (!controller.signal.aborted && nextError instanceof Error && nextError.name !== 'AbortError') setError(nextError.message)
    })
    return () => controller.abort()
  }, [sourceId])

  const revision = revisions.find((item) => item.id === revisionId)
  const pendingCount = revisions.filter((item) => !item.accepted).length
  const dirty = isProposal || Boolean(revision && document && JSON.stringify(document) !== JSON.stringify(revision.document))
  useEffect(() => { onDirtyChange?.(dirty) }, [dirty, onDirtyChange])
  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange])
  useEffect(() => { onRevisionChange?.(isProposal ? undefined : revision) }, [isProposal, onRevisionChange, revision])
  useEffect(() => {
    if (focusRevisionId === revisionId || focusRevisionId === undefined || !revisions.some((item) => item.id === focusRevisionId)) return
    selectRevision(focusRevisionId)
  // selectRevision intentionally reads the current revision list.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusRevisionId, revisions])
  const selectRevision = (id: number) => {
    const next = revisions.find((item) => item.id === id)
    setRevisionId(id)
    setDocument(next ? structuredClone(next.document) : undefined)
    setIsProposal(false)
    setEditing(false)
    window.requestAnimationFrame(() => headingRef.current?.focus())
  }

  const createRevision = async (accept: boolean) => {
    if (!source || !document) return
    setBusy(accept ? 'accept' : 'save')
    try {
      const created = await studyApi.saveContentRevision(source.id, { base_revision_id: revision?.id ?? null, document, accept })
      setRevisions((items) => [created, ...items])
      setRevisionId(created.id)
      setDocument(structuredClone(created.document))
      setIsProposal(false)
      setEditing(false)
      onNotice(accept ? `Revision ${created.number} accepted for grounded search.` : `Correction saved as revision ${created.number}.`)
    } catch (nextError) {
      onNotice(nextError instanceof Error ? nextError.message : 'The content revision could not be saved.')
    } finally {
      setBusy(undefined)
    }
  }

  const extract = async () => {
    if (!source) return
    setBusy('extract')
    try {
      const result = await studyApi.extractContent(source.id)
      setDocument(structuredClone(result.document))
      setIsProposal(true)
      setEditing(true)
      onNotice(result.warnings.length ? `Extraction proposal loaded for review. ${result.warnings.join(' ')}` : 'Extraction proposal loaded. Review it, then save a correction or accept it as a new revision.')
    } catch (nextError) {
      onNotice(nextError instanceof Error ? nextError.message : 'Structured extraction could not start.')
    } finally {
      setBusy(undefined)
    }
  }

  if (!source) return <EmptyNotes title="Choose a source" detail="Select a course source to read or correct its structured notes." />
  if (error) return <EmptyNotes title="Notes could not be loaded" detail={error} />
  if (!document) return (
    <section className="notes-empty">
      <span className="study-eyebrow">Original source fallback</span><h2>{source.title}</h2>
      <p>{pendingCount ? `${pendingCount} structured revision${pendingCount === 1 ? ' is' : 's are'} pending review. Notes continue to show the original source until a revision is accepted.` : 'This source has no accepted structured notes yet.'}</p>
      <OriginalFallback source={source} />
      {pendingCount > 0 && <label className="pending-revision-select">Review pending revision<select defaultValue="" onChange={(event) => { if (event.target.value) selectRevision(Number(event.target.value)) }}><option value="">Choose a revision</option>{[...revisions].filter((item) => !item.accepted).sort((a, b) => b.number - a.number).map((item) => <option key={item.id} value={item.id}>v{item.number} · pending</option>)}</select></label>}
      <button className="study-button primary" type="button" disabled={Boolean(busy)} onClick={() => void extract()}>{busy === 'extract' ? 'Starting…' : pendingCount ? 'Extract another proposal' : 'Extract a proposal'}</button>
    </section>
  )

  return (
    <section className="notes-workspace" aria-labelledby={headingId}>
      <header className="notes-toolbar">
        <div><span className="study-eyebrow">Structured notes</span><h2 id={headingId} ref={headingRef} tabIndex={-1}>{document.title || source.title}</h2><p>{!isProposal && revision ? `Revision ${revision.number} · ${revision.accepted ? 'Accepted' : 'Awaiting review'} · source digest ${revision.source_digest.slice(0, 12)}${pendingCount ? ` · ${pendingCount} pending` : ''}` : `Unsaved extraction proposal · review required${revision ? ` · based on revision ${revision.number}` : ''}`}</p></div>
        <div className="study-actions">
          {!isProposal && revision && <label>Revision<select value={revision.id} onChange={(event) => selectRevision(Number(event.target.value))}>{[...revisions].sort((a, b) => b.number - a.number).map((item) => <option key={item.id} value={item.id}>v{item.number} · {item.accepted ? 'accepted' : item.document.blocks.some((block) => block.review === 'uncertain') ? 'uncertain' : 'pending'}</option>)}</select></label>}
          {isProposal && <button className="study-button" type="button" onClick={() => { if (revision) selectRevision(revision.id); else { setDocument(undefined); setIsProposal(false) } }}>Discard proposal</button>}
          {!isProposal && revision?.accepted && onMakeShorts && <button className="study-button primary" type="button" onClick={() => onMakeShorts(revision)}>Make Shorts</button>}
          <details className="notes-authoring-actions"><summary className="study-button">Notes actions</summary><div><button className="study-button" type="button" aria-pressed={compare} onClick={() => setCompare((value) => !value)}>{compare ? 'Hide original' : 'Compare original'}</button><button className="study-button" type="button" aria-pressed={editing} onClick={() => setEditing((value) => !value)}>{editing ? 'Read preview' : 'Correct notes'}</button>{!isProposal && revision && <a className="study-button" href={studyApi.contentTexUrl(revision.id)} download>Export TeX</a>}<button className="study-button" type="button" disabled={Boolean(busy)} onClick={() => void extract()}>{busy === 'extract' ? 'Extracting…' : 'Extract proposal'}</button></div></details>
        </div>
      </header>
      <div className={compare ? 'notes-reader compare' : 'notes-reader'}>
        <main className="notes-paper">
          <div className="notes-title-editor">
            {editing ? <label>Document title<input value={document.title} onChange={(event) => setDocument({ ...document, title: event.target.value })} /></label> : null}
          </div>
          {document.blocks.map((block, index) => (
            <NoteBlock
              key={`${isProposal ? 'proposal' : revision?.id ?? 'unsaved'}-${block.id}`}
              block={block}
              editing={editing}
              revision={isProposal ? undefined : revision}
              liveRevision={liveRevision}
              page={source.pages?.find((page) => String(page.id) === String(block.page_id))}
              onChange={(next) => setDocument({ ...document, blocks: document.blocks.map((item, itemIndex) => itemIndex === index ? next : item) })}
              onPopout={() => setPopoutBlock(block.id)}
              onNavigate={onNavigate}
            />
          ))}
          {!document.blocks.length && <p className="notes-placeholder">This revision contains no blocks.</p>}
        </main>
        {compare && <OriginalColumn source={source} document={document} />}
      </div>
      {editing && <footer className="notes-savebar"><p>Corrections create an immutable child revision. Acceptance also updates the separate grounded-search projection.</p><div className="study-actions"><button className="study-button" type="button" disabled={Boolean(busy)} onClick={() => void createRevision(false)}>{busy === 'save' ? 'Saving…' : 'Save correction'}</button><button className="study-button primary" type="button" disabled={Boolean(busy)} onClick={() => void createRevision(true)}>{busy === 'accept' ? 'Accepting…' : 'Save and accept'}</button></div></footer>}
      {popoutBlock && liveRevision && revision && !isProposal && <BoundVisual revision={revision} blockId={popoutBlock} liveRevision={liveRevision} popout onClose={() => setPopoutBlock(undefined)} />}
    </section>
  )
}

function EmptyNotes({ title, detail }: { title: string; detail: string }) {
  return <section className="notes-empty"><span className="study-eyebrow">Structured notes</span><h2>{title}</h2><p>{detail}</p></section>
}

function NoteBlock({ block, editing, revision, liveRevision, page, onChange, onPopout, onNavigate }: { block: ContentBlock; editing: boolean; revision?: ContentRevision; liveRevision?: LiveRevision; page?: SourcePageSummary; onChange: (block: ContentBlock) => void; onPopout: () => void; onNavigate?: (binding: { revisionId: number; segmentId: string }) => void }) {
  return (
    <article className={`note-block ${block.review}`} id={`note-${block.id}`}>
      <div className="note-block-meta"><span>{block.kind} · page {page?.number ?? String(block.page_id)} · {block.provenance}</span><span className={`review-state ${block.review}`}>{block.review}</span></div>
      {block.issues.length > 0 && <ul className="note-issues">{block.issues.map((issue) => <li key={issue}>{issue}</li>)}</ul>}
      {editing ? <BlockEditor block={block} onChange={onChange} /> : <BlockContent block={block} />}
      {!editing && page?.image_url && (block.kind === 'figure' || block.bbox) && <SourceVisual block={block} page={page} />}
      {liveRevision && revision && <BoundVisual key={liveRevision.id} revision={revision} blockId={block.id} liveRevision={liveRevision} onPopout={onPopout} onNavigate={onNavigate} />}
    </article>
  )
}

function BlockContent({ block }: { block: ContentBlock }) {
  if (block.kind === 'heading') {
    const Heading = block.level <= 2 ? 'h3' : 'h4'
    return <Heading><MathText text={block.text} /></Heading>
  }
  if (block.kind === 'paragraph') {
    const equations = new Map((block.inline_math ?? []).map((item) => [item.id, item.latex]))
    const resolved = block.text.replace(/\{\{([^{}]+)\}\}/g, (placeholder, id: string) => equations.has(id) ? `\\(${equations.get(id)}\\)` : placeholder)
    return <p><MathText text={resolved} /></p>
  }
  if (block.kind === 'equation') return <div className="notes-equation"><MathText text={`$$${block.latex}$$`} />{block.label && <span>{block.label}</span>}</div>
  if (block.kind === 'list') return <ul>{block.items.map((item, index) => <li key={`${index}-${item}`}><MathText text={item} /></li>)}</ul>
  if (block.kind === 'table') return <div className="notes-table-scroll"><table><thead><tr>{block.headers.map((header) => <th key={header} scope="col">{header}</th>)}</tr></thead><tbody>{block.rows.map((row, index) => <tr key={index}>{row.map((cell, cellIndex) => <td key={cellIndex}><MathText text={cell} /></td>)}</tr>)}</tbody></table></div>
  if (block.kind === 'figure') return <p className="figure-caption">{block.caption}</p>
  return <ol className="derivation-steps">{block.steps.map((step) => <li key={step.id}><MathText text={`$$${step.latex}$$`} /><p>{step.text}</p></li>)}</ol>
}

function SourceVisual({ block, page }: { block: ContentBlock; page: SourcePageSummary }) {
  const width = page.width ?? 1000
  const height = page.height ?? 1400
  const [x, y, cropWidth, cropHeight] = block.bbox ?? [0, 0, 1, 1]
  const viewBox = `${x * width} ${y * height} ${Math.max(cropWidth * width, 1)} ${Math.max(cropHeight * height, 1)}`
  return <figure className="source-visual"><svg viewBox={viewBox} role="img" aria-label={`Original page ${page.number} ${block.bbox ? 'crop' : 'image'}`}><image href={page.image_url} width={width} height={height} preserveAspectRatio="xMidYMid meet" /></svg><figcaption>Original page {page.number}{block.bbox ? ' · saved source crop' : ''}</figcaption></figure>
}

function BlockEditor({ block, onChange }: { block: ContentBlock; onChange: (block: ContentBlock) => void }) {
  const [body, setBody] = useState(() => blockBody(block))
  const [bodyError, setBodyError] = useState<string>()
  const commitBody = () => {
    try { onChange(withBlockBody(block, body)); setBodyError(undefined) }
    catch (error) { setBodyError(error instanceof Error ? error.message : 'This structured value is invalid.') }
  }
  return <div className="note-block-editor">
    <label>{block.kind === 'paragraph' ? 'Paragraph text and inline equations (JSON)' : 'Structured value'}<textarea value={body} onChange={(event) => setBody(event.target.value)} onBlur={commitBody} aria-invalid={Boolean(bodyError)} aria-describedby={bodyError ? `block-error-${block.id}` : undefined} /></label>
    {bodyError && <p className="field-error" id={`block-error-${block.id}`} role="alert">{bodyError}</p>}
    <label>Original extraction<textarea value={block.raw} onChange={(event) => onChange({ ...block, raw: event.target.value })} /></label>
    <div className="note-review-controls"><label>Review<select value={block.review} onChange={(event) => onChange({ ...block, review: event.target.value as ContentBlock['review'] })}><option value="pending">Pending</option><option value="accepted">Accepted</option><option value="uncertain">Uncertain</option></select></label><label>Issues, one per line<textarea value={block.issues.join('\n')} onChange={(event) => onChange({ ...block, issues: event.target.value.split('\n').map((line) => line.trim()).filter(Boolean) })} /></label></div>
  </div>
}

function blockBody(block: ContentBlock): string {
  if (block.kind === 'heading') return block.text
  if (block.kind === 'paragraph') return JSON.stringify({ text: block.text, inline_math: block.inline_math ?? [] }, null, 2)
  if (block.kind === 'equation') return block.latex
  if (block.kind === 'list') return block.items.join('\n')
  if (block.kind === 'figure') return block.caption
  if (block.kind === 'table') return JSON.stringify({ headers: block.headers, rows: block.rows }, null, 2)
  return JSON.stringify(block.steps, null, 2)
}

function withBlockBody(block: ContentBlock, body: string): ContentBlock {
  if (block.kind === 'heading') return { ...block, text: body }
  if (block.kind === 'paragraph') {
    const value = JSON.parse(body) as { text?: unknown; inline_math?: unknown }
    if (typeof value.text !== 'string' || !Array.isArray(value.inline_math) || !value.inline_math.every((entry) => entry && typeof entry === 'object' && typeof (entry as Record<string, unknown>).id === 'string' && typeof (entry as Record<string, unknown>).latex === 'string')) throw new Error('Use JSON with text and an inline_math array of id and latex strings.')
    const ids = value.inline_math.map((entry) => (entry as { id: string }).id)
    if (new Set(ids).size !== ids.length) throw new Error('Each inline equation id must be unique within the paragraph.')
    return { ...block, text: value.text, inline_math: value.inline_math as Array<{ id: string; latex: string }> }
  }
  if (block.kind === 'equation') return { ...block, latex: body }
  if (block.kind === 'list') return { ...block, items: body.split('\n').filter((line) => line.trim()) }
  if (block.kind === 'figure') return { ...block, caption: body }
  if (block.kind === 'table') {
    const value = JSON.parse(body) as { headers?: unknown; rows?: unknown }
    if (!Array.isArray(value.headers) || !value.headers.every((entry) => typeof entry === 'string') || !Array.isArray(value.rows) || !value.rows.every((row) => Array.isArray(row) && row.every((entry) => typeof entry === 'string'))) throw new Error('Use JSON with string headers and rows.')
    return { ...block, headers: value.headers, rows: value.rows }
  }
  const value = JSON.parse(body) as unknown
  if (!Array.isArray(value) || !value.every((step) => step && typeof step === 'object' && typeof step.id === 'string' && typeof step.latex === 'string' && typeof step.text === 'string')) throw new Error('Use a JSON array of steps with id, latex, and text.')
  return { ...block, steps: value }
}

function OriginalColumn({ source, document }: { source: SourceSummary; document: ContentDocument }) {
  const pages = useMemo(() => [...new Set(document.blocks.map((block) => String(block.page_id)))], [document])
  return <aside className="notes-original" aria-label="Original extraction comparison"><div className="notes-original-heading"><span className="study-eyebrow">Original comparison</span><h3>{source.title}</h3>{(source.original_url || source.source_url) && <a href={source.original_url || source.source_url} target="_blank" rel="noreferrer">Open original source</a>}</div>{pages.map((pageId) => { const page = source.pages?.find((item) => String(item.id) === pageId || String(item.number) === pageId); const raw = document.blocks.filter((block) => String(block.page_id) === pageId).map((block) => block.raw).join('\n\n'); return <section key={pageId}><h4>Page {page?.number ?? pageId}</h4><pre>{page?.original_text || page?.text || raw || 'Original text is unavailable.'}</pre></section> })}</aside>
}

function OriginalFallback({ source }: { source: SourceSummary }) {
  return <div className="notes-original-fallback" aria-label="Original source text">{source.pages?.length ? source.pages.map((page) => <section key={page.id}><h3>Page {page.number}</h3><MathText text={page.original_text || page.text || 'Original text is unavailable.'} /></section>) : <p>Original text is still being prepared.</p>}</div>
}

function BoundVisual({ revision, blockId, liveRevision, popout = false, onPopout, onClose, onNavigate }: { revision: ContentRevision; blockId: string; liveRevision: LiveRevision; popout?: boolean; onPopout?: () => void; onClose?: () => void; onNavigate?: (binding: { revisionId: number; segmentId: string }) => void }) {
  const [overrides, setOverrides] = useState<Record<string, number>>({})
  const [reset, setReset] = useState(0)
  const binding = liveRevision.live_definition.bindings.find((item) => item.content_revision_id === revision.id && item.block_id === blockId)
  const segment = binding ? liveRevision.live_manifest.segments.find((item) => item.id === binding.segment_id) : undefined
  if (!binding || !segment) return null
  const time = stableTimeForSegment(segment)
  const evaluation = evaluate(liveRevision.live_definition, liveRevision.live_manifest, time, overrides)
  const visual = <><StudyDiagram evaluation={evaluation} label={`Visual bound to segment ${segment.id}`} /><ModelControls key={reset} evaluation={evaluation} overrides={overrides} onChange={setOverrides} /><button className="study-button compact" type="button" onClick={() => { setOverrides({}); setReset((value) => value + 1) }}>Restore example</button></>
  if (popout) return <div className="study-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose?.() }}><section className="study-modal" role="dialog" aria-modal="true" aria-labelledby="bound-visual-title"><header><div><span className="study-eyebrow">Explicit source binding</span><h2 id="bound-visual-title">Segment {segment.id}</h2><p>This visual is bound to content revision {revision.number}, block {blockId}.</p></div><button className="study-button" type="button" autoFocus onClick={onClose}>Close</button></header>{visual}</section></div>
  return <div className="bound-visual"><div><strong>Lesson visual · segment {segment.id}</strong><span>Explicitly bound to this block</span></div>{visual}<button className="study-button compact" type="button" onClick={onPopout}>Open visual</button>{onNavigate && <button className="study-button compact" type="button" onClick={() => onNavigate({ revisionId: revision.id, segmentId: segment.id })}>Go to explanation</button>}</div>
}
