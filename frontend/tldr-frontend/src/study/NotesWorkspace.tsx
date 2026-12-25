import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { MathText } from '../components/MathText'
import { studyApi } from './api'
import { evaluate, stableTimeForSegment } from './model'
import { StudyDiagram } from './StudyDiagram'
import { ModelControls } from './LiveLessonPlayer'
import { blockIsInScope, documentCoveredPages, latestAcceptedRevisionForScope, missingPagesForDocument, pageForBlock, sourcePagesInScope } from './notesScope'
import type { ContentBlock, ContentDocument, ContentRevision, LiveRevision, SourcePageSummary, SourceSummary, StudyJob } from './types'
import './NotesWorkspace.css'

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
  pageIds?: number[]
  scopeLabel?: string
  onOpenOriginal?: () => void
  onAddSource?: () => void
  /** Static portfolio demo: show the bundled original pages and never call the API. */
  demo?: boolean
}

export function NotesWorkspace({ source, liveRevision, onNotice, onNavigate, onRevisionChange, onDirtyChange, onMakeShorts, focusRevisionId, pageIds, scopeLabel, onOpenOriginal, onAddSource, demo = false }: Props) {
  const headingId = useId()
  const [revisions, setRevisions] = useState<ContentRevision[]>([])
  const [revisionId, setRevisionId] = useState<number>()
  const [document, setDocument] = useState<ContentDocument>()
  const [isProposal, setIsProposal] = useState(false)
  const [editing, setEditing] = useState(false)
  const [compare, setCompare] = useState(false)
  const [loading, setLoading] = useState(false)
  const [loadedSourceId, setLoadedSourceId] = useState<number>()
  const [busy, setBusy] = useState<'save' | 'accept' | 'extract'>()
  const [error, setError] = useState<string>()
  const [popoutBlock, setPopoutBlock] = useState<string>()
  const headingRef = useRef<HTMLHeadingElement>(null)
  const [appliedSelectionKey, setAppliedSelectionKey] = useState<string>()

  const sourceId = source?.id
  const pageKey = pageIds === undefined ? 'all' : pageIds.join(',')
  const sourcePagesKey = source?.pages?.map((page) => `${page.id}:${page.number}`).join(',') ?? 'no-pages'
  const selectionKey = `${sourceId ?? 'none'}:${pageKey}:${focusRevisionId ?? 'latest'}:${sourcePagesKey}`
  const viewKey = `${selectionKey}:${revisionId ?? 'fallback'}:${isProposal ? 'proposal' : 'revision'}`
  const currentSourceId = useRef(sourceId)
  const currentViewKey = useRef(viewKey)
  const currentDocument = useRef(document)
  currentSourceId.current = sourceId
  currentViewKey.current = viewKey
  currentDocument.current = document
  useEffect(() => {
    if (sourceId === undefined) {
      setRevisions([])
      setRevisionId(undefined)
      setDocument(undefined)
      setIsProposal(false)
      setLoading(false)
      setLoadedSourceId(undefined)
      setAppliedSelectionKey(undefined)
      return
    }
    if (demo) {
      setRevisions([])
      setRevisionId(undefined)
      setDocument(undefined)
      setIsProposal(false)
      setError(undefined)
      setLoading(false)
      setLoadedSourceId(sourceId)
      return
    }
    const controller = new AbortController()
    let active = true
    setLoading(true)
    setLoadedSourceId(undefined)
    setError(undefined)
    setRevisions([])
    setRevisionId(undefined)
    setDocument(undefined)
    setIsProposal(false)
    studyApi.contentRevisions(sourceId, controller.signal).then((items) => {
      if (!active) return
      setRevisions(items)
    }).catch((nextError) => {
      if (!controller.signal.aborted && nextError instanceof Error && nextError.name !== 'AbortError') setError(nextError.message)
    }).finally(() => {
      if (active) { setLoadedSourceId(sourceId); setLoading(false) }
    })
    return () => { active = false; controller.abort() }
  }, [demo, sourceId])

  useEffect(() => {
    if (loading || sourceId === undefined || loadedSourceId !== sourceId || appliedSelectionKey === selectionKey) return
    const focused = focusRevisionId === undefined ? undefined : revisions.find((item) => item.id === focusRevisionId)
    const next = focused ?? latestAcceptedRevisionForScope(revisions, source?.pages, pageIds)
    setRevisionId(next?.id)
    setDocument(next ? structuredClone(next.document) : undefined)
    setIsProposal(false)
    setEditing(false)
    setAppliedSelectionKey(selectionKey)
  }, [appliedSelectionKey, focusRevisionId, loadedSourceId, loading, pageIds, revisions, selectionKey, source?.pages, sourceId])

  const revision = revisions.find((item) => item.id === revisionId)
  const pendingCount = revisions.filter((item) => !item.accepted).length
  const dirty = isProposal || Boolean(revision && document && JSON.stringify(document) !== JSON.stringify(revision.document))
  useEffect(() => { onDirtyChange?.(dirty) }, [dirty, onDirtyChange])
  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange])
  useEffect(() => { onRevisionChange?.(isProposal ? undefined : revision) }, [isProposal, onRevisionChange, revision])
  const selectRevision = (id: number) => {
    const next = revisions.find((item) => item.id === id)
    setRevisionId(id)
    setDocument(next ? structuredClone(next.document) : undefined)
    setIsProposal(false)
    setEditing(false)
    window.requestAnimationFrame(() => headingRef.current?.focus())
  }

  const scopedPages = sourcePagesInScope(source?.pages, pageIds)
  const visibleBlocks = document?.blocks.map((block, index) => ({ block, index })).filter(({ block }) => blockIsInScope(block, source?.pages, pageIds)) ?? []
  const coveredPages = document ? documentCoveredPages(document, source?.pages, pageIds) : []
  const missingPages = missingPagesForDocument(document, source?.pages, pageIds)
  const selectionPending = Boolean(source && (loading || loadedSourceId !== sourceId || appliedSelectionKey !== selectionKey))

  const createRevision = async (accept: boolean) => {
    if (!source || !document) return
    const requestSourceId = source.id
    const requestViewKey = currentViewKey.current
    const requestDocument = document
    // Accepting the revision accepts its pending blocks. Blocks with a flagged problem still need their own decision.
    const reviewed = accept ? { ...document, blocks: document.blocks.map((block) => block.review === 'pending' && !block.issues.length ? { ...block, review: 'accepted' as const } : block) } : document
    const flagged = reviewed.blocks.filter((block) => block.review !== 'accepted' || block.issues.length).length
    setBusy(accept ? 'accept' : 'save')
    try {
      const created = await studyApi.saveContentRevision(source.id, { base_revision_id: latestRevisionId(revisions), document: reviewed, accept })
      const sameSource = currentSourceId.current === requestSourceId
      const sameView = sameSource && currentViewKey.current === requestViewKey && currentDocument.current === requestDocument
      if (sameSource) setRevisions((items) => [created, ...items])
      if (sameView) {
        setRevisionId(created.id)
        setDocument(structuredClone(created.document))
        setIsProposal(false)
        setEditing(false)
      }
      onNotice(sameView
        ? accept ? `Notes accepted. The tutor can now use them.${flagged ? ` ${flagged} flagged block${flagged === 1 ? ' is' : 's are'} left out until you review ${flagged === 1 ? 'it' : 'them'}.` : ''}` : `Correction saved as revision ${created.number}.`
        : `Revision ${created.number} was saved, but the notes view changed before the response returned.`)
    } catch (nextError) {
      onNotice(nextError instanceof Error ? nextError.message : 'The content revision could not be saved.')
    } finally {
      setBusy(undefined)
    }
  }

  const extract = async () => {
    if (!source) return
    const requestViewKey = currentViewKey.current
    const requestDocument = document
    setBusy('extract')
    try {
      const result = await studyApi.extractContent(source.id)
      if (currentViewKey.current === requestViewKey && currentDocument.current === requestDocument) {
        setDocument(structuredClone(result.document))
        setIsProposal(true)
        setEditing(true)
        onNotice(result.warnings.length ? `Notes are ready to review. ${result.warnings.join(' ')}` : 'Notes are ready to review. Correct anything that looks wrong, then accept them.')
      } else {
        onNotice('Extraction finished, but the notes view changed before the response returned.')
      }
    } catch (nextError) {
      onNotice(nextError instanceof Error ? nextError.message : 'Structured extraction could not start.')
    } finally {
      setBusy(undefined)
    }
  }

  if (!source) return <section className="notes-empty"><h2>Add your first source</h2><p>Upload lecture slides, a chapter, an image or your own notes. The tutor, lessons and Shorts all work from what you add.</p>{onAddSource && <button className="study-button primary" type="button" onClick={onAddSource}>Add source</button>}</section>
  if (!source.pages?.length && source.status) return <section className="notes-empty" role="status"><h2>{source.status === 'error' ? `${source.title} could not be read` : `Reading ${source.title}`}</h2><p>{source.status === 'error' ? source.error || 'Check the file, then add it again.' : 'Its pages appear here when this finishes.'}</p>{source.status === 'error' && <><p>You can retry it from Activity, or add it again as a file.</p>{onAddSource && <button className="study-button primary" type="button" onClick={onAddSource}>Add source</button>}</>}</section>
  if (selectionPending) return <section className="study-loading" aria-busy="true"><span /><span /><span /><p>Loading notes for {scopeLabel?.toLowerCase() || 'this scope'}…</p></section>
  if (error) return <EmptyNotes title="Notes could not be loaded" detail={error} />
  if (!document) return (
    <section className="notes-empty">
      <span className="study-eyebrow">{scopeLabel ? `${scopeLabel} · ` : ''}Original pages</span><h2>{source.title}</h2>
      <p>{revisions.some((item) => item.accepted) ? 'No accepted structured notes cover this scope. The original source is shown instead.' : pendingCount ? `${pendingCount} structured revision${pendingCount === 1 ? ' is' : 's are'} pending review. Notes continue to show the original source until a revision is accepted.` : demo ? 'This static demo shows the original sample pages. Structured Notes are created in the local app.' : 'These are the original pages. Make notes to get clean, editable text that the tutor and Shorts can use.'}</p>
      <OriginalAction source={source} onOpenOriginal={onOpenOriginal} />
      <OriginalFallback pages={scopedPages} />
      {pendingCount > 0 && <label className="pending-revision-select">Review pending revision<select defaultValue="" onChange={(event) => { if (event.target.value) selectRevision(Number(event.target.value)) }}><option value="">Choose a revision</option>{[...revisions].filter((item) => !item.accepted).sort((a, b) => b.number - a.number).map((item) => <option key={item.id} value={item.id}>v{item.number} · pending</option>)}</select></label>}
      {!demo && <button className="study-button primary" type="button" disabled={Boolean(busy)} onClick={() => void extract()}>{busy === 'extract' ? 'Making notes…' : pendingCount ? 'Make new notes' : 'Make notes'}</button>}
    </section>
  )

  return (
    <section className="notes-workspace" aria-labelledby={headingId}>
      <header className="notes-toolbar">
        <div><span className="study-eyebrow">{scopeLabel ? `${scopeLabel} · ` : ''}Structured notes</span><h2 id={headingId} ref={headingRef} tabIndex={-1}>{document.title || source.title}</h2><p>{!isProposal && revision ? `Revision ${revision.number} · ${revision.accepted ? 'Accepted' : 'Awaiting review'} · source digest ${revision.source_digest.slice(0, 12)}${pendingCount ? ` · ${pendingCount} pending` : ''}` : `Unsaved extraction proposal · review required${revision ? ` · based on revision ${revision.number}` : ''}`}</p>{scopedPages.length > 0 && <p className="notes-coverage">Structured notes cover {coveredPages.length} of {scopedPages.length} source page{scopedPages.length === 1 ? '' : 's'}.{missingPages.length ? ' Original source is shown for the remainder.' : ''}</p>}</div>
        <div className="study-actions">
          {!isProposal && revision && <label>Revision<select value={revision.id} onChange={(event) => selectRevision(Number(event.target.value))}>{[...revisions].sort((a, b) => b.number - a.number).map((item) => <option key={item.id} value={item.id}>v{item.number} · {item.accepted ? 'accepted' : item.document.blocks.some((block) => block.review === 'uncertain') ? 'uncertain' : 'pending'}</option>)}</select></label>}
          {isProposal && <button className="study-button" type="button" onClick={() => { if (revision) selectRevision(revision.id); else { setDocument(undefined); setIsProposal(false) } }}>Discard proposal</button>}
          {!isProposal && revision?.accepted && onMakeShorts && <button className="study-button primary" type="button" onClick={() => onMakeShorts(revision)}>Make Shorts</button>}
          <details className="notes-authoring-actions"><summary className="study-button">Notes actions</summary><div><OriginalAction source={source} onOpenOriginal={onOpenOriginal} /><button className="study-button" type="button" aria-pressed={compare} onClick={() => setCompare((value) => !value)}>{compare ? 'Hide original' : 'Compare original'}</button><button className="study-button" type="button" aria-pressed={editing} onClick={() => setEditing((value) => !value)}>{editing ? 'Read preview' : 'Correct notes'}</button>{!isProposal && revision && <a className="study-button" href={studyApi.contentTexUrl(revision.id)} download>Export TeX</a>}<button className="study-button" type="button" disabled={Boolean(busy)} onClick={() => void extract()}>{busy === 'extract' ? 'Extracting…' : 'Extract proposal'}</button></div></details>
        </div>
      </header>
      <div className={compare ? 'notes-reader compare' : 'notes-reader'}>
        <main className="notes-paper">
          <div className="notes-title-editor">
            {editing ? <label>Document title<input value={document.title} onChange={(event) => setDocument({ ...document, title: event.target.value })} /></label> : null}
          </div>
          {visibleBlocks.map(({ block, index }, position) => (
            <NoteBlock
              startsPage={position === 0 || String(visibleBlocks[position - 1].block.page_id) !== String(block.page_id)}
              key={`${isProposal ? 'proposal' : revision?.id ?? 'unsaved'}-${block.id}`}
              block={block}
              editing={editing}
              revision={isProposal ? undefined : revision}
              liveRevision={liveRevision}
              page={pageForBlock(block, source.pages)}
              onChange={(next) => setDocument({ ...document, blocks: document.blocks.map((item, itemIndex) => itemIndex === index ? next : item) })}
              onPopout={() => setPopoutBlock(block.id)}
              onNavigate={onNavigate}
            />
          ))}
          {!visibleBlocks.length && !missingPages.length && <p className="notes-placeholder">This revision contains no blocks for this scope.</p>}
          {missingPages.length > 0 && <section className="notes-fallback-section" aria-labelledby={`${headingId}-fallback`}><h3 id={`${headingId}-fallback`}>Original pages without structured notes</h3><OriginalFallback pages={missingPages} /></section>}
        </main>
        {compare && <OriginalColumn source={source} document={{ ...document, blocks: visibleBlocks.map(({ block }) => block) }} pages={scopedPages} />}
      </div>
      {editing && <footer className="notes-savebar"><p>Accept the notes to let the tutor use them. Earlier versions are kept.</p><div className="study-actions"><button className="study-button" type="button" disabled={Boolean(busy)} onClick={() => void createRevision(false)}>{busy === 'save' ? 'Saving…' : 'Save as draft'}</button><button className="study-button primary" type="button" disabled={Boolean(busy)} onClick={() => void createRevision(true)}>{busy === 'accept' ? 'Accepting…' : 'Save and accept'}</button></div></footer>}
      {popoutBlock && liveRevision && revision && !isProposal && <BoundVisual revision={revision} blockId={popoutBlock} liveRevision={liveRevision} popout onClose={() => setPopoutBlock(undefined)} />}
    </section>
  )
}

function EmptyNotes({ title, detail }: { title: string; detail: string }) {
  return <section className="notes-empty"><span className="study-eyebrow">Structured notes</span><h2>{title}</h2><p>{detail}</p></section>
}

function NoteBlock({ block, startsPage, editing, revision, liveRevision, page, onChange, onPopout, onNavigate }: { block: ContentBlock; startsPage: boolean; editing: boolean; revision?: ContentRevision; liveRevision?: LiveRevision; page?: SourcePageSummary; onChange: (block: ContentBlock) => void; onPopout: () => void; onNavigate?: (binding: { revisionId: number; segmentId: string }) => void }) {
  return (
    <article className={`note-block ${block.review}`} id={`note-${block.id}`}>
      {startsPage && <p className="note-page">Page {page?.number ?? String(block.page_id)}</p>}
      {(editing || block.review !== 'accepted' || block.issues.length > 0) && <div className="note-block-meta"><span>{block.kind} · page {page?.number ?? String(block.page_id)} · {block.provenance}</span><span className={`review-state ${block.review}`}>{block.review}</span></div>}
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
    <label>{block.kind === 'paragraph' ? block.inline_math?.length ? 'Paragraph text and inline equations (JSON)' : 'Paragraph' : editorLabels[block.kind]}<textarea rows={Math.min(14, Math.max(block.kind === 'heading' ? 1 : 2, body.split('\n').reduce((total, line) => total + Math.ceil((line.length + 1) / 85), 0)))} value={body} onChange={(event) => setBody(event.target.value)} onBlur={commitBody} aria-invalid={Boolean(bodyError)} aria-describedby={bodyError ? `block-error-${block.id}` : undefined} /></label>
    {bodyError && <p className="field-error" id={`block-error-${block.id}`} role="alert">{bodyError}</p>}
    <details className="note-review-details" open={block.issues.length > 0 || block.review === 'uncertain'}><summary>Source text and review</summary>
    <label>Original extraction<textarea value={block.raw} onChange={(event) => onChange({ ...block, raw: event.target.value })} /></label>
    <div className="note-review-controls"><label>Review<select value={block.review} onChange={(event) => onChange({ ...block, review: event.target.value as ContentBlock['review'] })}><option value="pending">Pending</option><option value="accepted">Accepted</option><option value="uncertain">Uncertain</option></select></label><label>Issues, one per line<textarea value={block.issues.join('\n')} onChange={(event) => onChange({ ...block, issues: event.target.value.split('\n').map((line) => line.trim()).filter(Boolean) })} /></label></div>
    </details>
  </div>
}

const editorLabels: Record<Exclude<ContentBlock['kind'], 'paragraph'>, string> = {
  heading: 'Heading', equation: 'Equation (LaTeX)', list: 'List items, one per line', figure: 'Caption', table: 'Table (JSON)', derivation: 'Steps (JSON)',
}

/** The server accepts only children of the newest revision, whichever one is being read. */
const latestRevisionId = (revisions: ContentRevision[]) => revisions.reduce<ContentRevision | undefined>((latest, item) => !latest || item.number > latest.number ? item : latest, undefined)?.id ?? null

function blockBody(block: ContentBlock): string {
  if (block.kind === 'heading') return block.text
  if (block.kind === 'paragraph' && !block.inline_math?.length) return block.text
  if (block.kind === 'paragraph') return JSON.stringify({ text: block.text, inline_math: block.inline_math ?? [] }, null, 2)
  if (block.kind === 'equation') return block.latex
  if (block.kind === 'list') return block.items.join('\n')
  if (block.kind === 'figure') return block.caption
  if (block.kind === 'table') return JSON.stringify({ headers: block.headers, rows: block.rows }, null, 2)
  return JSON.stringify(block.steps, null, 2)
}

function withBlockBody(block: ContentBlock, body: string): ContentBlock {
  if (block.kind === 'heading') return { ...block, text: body }
  if (block.kind === 'paragraph' && !block.inline_math?.length) return { ...block, text: body }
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

function OriginalColumn({ source, document, pages }: { source: SourceSummary; document: ContentDocument; pages: SourcePageSummary[] }) {
  const fallbackPageIds = useMemo(() => [...new Set(document.blocks.map((block) => String(block.page_id)))], [document])
  const visiblePages = pages.length ? pages : fallbackPageIds.map((pageId) => source.pages?.find((item) => String(item.id) === pageId || String(item.number) === pageId)).filter((page): page is SourcePageSummary => Boolean(page))
  return <aside className="notes-original" aria-label="Original extraction comparison"><div className="notes-original-heading"><span className="study-eyebrow">Original comparison</span><h3>{source.title}</h3>{(source.original_url || source.source_url) && <a href={source.original_url || source.source_url} target="_blank" rel="noreferrer">Open original source</a>}</div>{visiblePages.map((page) => { const raw = document.blocks.filter((block) => String(block.page_id) === String(page.id) || String(block.page_id) === String(page.number)).map((block) => block.raw).join('\n\n'); return <section key={page.id}><h4>Page {page.number}</h4><OriginalPageContent page={page} fallbackText={raw} /></section> })}</aside>
}

function OriginalFallback({ pages }: { pages: SourcePageSummary[] }) {
  return <div className="notes-original-fallback" aria-label="Original source content">{pages.length ? pages.map((page) => <section key={page.id}><h3>Page {page.number}</h3><OriginalPageContent page={page} /></section>) : <p>Original text is still being prepared.</p>}</div>
}

export function OriginalPageContent({ page, fallbackText = '' }: { page: SourcePageSummary; fallbackText?: string }) {
  const text = page.original_text || page.text || fallbackText
  const paragraphs = text.trim() ? text.trim().split(/\n\s*\n/) : []
  return <div className="notes-original-page">{page.image_url && <figure><img src={page.image_url} alt={`Original page ${page.number}`} loading="lazy" /><figcaption>Original page {page.number}</figcaption></figure>}{paragraphs.length ? paragraphs.map((paragraph, index) => <p key={`${page.id}-${index}`}><MathText text={paragraph} /></p>) : <p>Original text is unavailable for this page.</p>}</div>
}

function OriginalAction({ source, onOpenOriginal }: { source: SourceSummary; onOpenOriginal?: () => void }) {
  if (onOpenOriginal) return <button className="study-button" type="button" onClick={onOpenOriginal}>Open original</button>
  const href = source.original_url || source.source_url
  return href ? <a className="study-button" href={href} target="_blank" rel="noopener noreferrer">Open original</a> : null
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
