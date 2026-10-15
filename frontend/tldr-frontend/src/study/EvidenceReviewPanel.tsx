import { useEffect, useRef, useState } from 'react'
import { studyApi } from './api'
import type { EvidenceEnvelope, EvidenceMap, EvidenceRelation, EvidenceReviewRecord, LiveDraft, SemanticFinding, SourceSummary } from './types'

type Props = {
  lessonId: number
  draft: LiveDraft | null
  sources: SourceSummary[]
  onPublicationChange: (publication: EvidenceEnvelope['publication'] | undefined) => void
  onNotice: (text: string) => void
}

const emptyMap = (draft: LiveDraft): EvidenceMap => ({
  version: 1,
  claims: draft.definition.plan.claims.map((claim) => ({
    claim_id: claim.id,
    anchors: draft.definition.content_refs
      .filter((reference) => claim.content_revision_ids.includes(reference.content_revision_id))
      .flatMap((reference) => reference.block_ids.map((block_id) => ({ content_revision_id: reference.content_revision_id, block_id, equation_id: null })))
      .slice(0, 32),
    assumptions: [],
    derivation: '',
  })),
  relations: [],
  prerequisites: draft.definition.plan.prerequisites.map((_, prerequisite_index) => ({ prerequisite_index, claim_ids: [], rationale: '' })),
  assertions: [],
  equations: [],
})

export function EvidenceReviewPanel({ lessonId, draft, sources, onPublicationChange, onNotice }: Props) {
  const [envelope, setEnvelope] = useState<EvidenceEnvelope>()
  const [envelopeIdentity, setEnvelopeIdentity] = useState<{ lessonId: number; draftVersion: number }>()
  const [map, setMap] = useState<EvidenceMap>()
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState<'save' | 'package' | 'review'>()
  const [error, setError] = useState<string>()
  const [semanticReview, setSemanticReview] = useState<EvidenceReviewRecord>()
  const [decision, setDecision] = useState<'' | 'approve' | 'reject'>('')
  const [note, setNote] = useState('')
  const [resolutions, setResolutions] = useState<Record<string, string>>({})
  const generation = useRef(0)

  useEffect(() => {
    const current = ++generation.current
    const controller = new AbortController()
    setEnvelope(undefined)
    setEnvelopeIdentity(undefined)
    setMap(draft ? emptyMap(draft) : undefined)
    setSemanticReview(undefined)
    setDecision('')
    setNote('')
    setResolutions({})
    setError(undefined)
    setBusy(undefined)
    onPublicationChange(undefined)
    if (!draft) return () => controller.abort()
    setLoading(true)
    studyApi.liveEvidence(lessonId, controller.signal).then((next) => {
      if (controller.signal.aborted || current !== generation.current) return
      setEnvelope(next)
      setEnvelopeIdentity({ lessonId, draftVersion: draft.version })
      setMap(next.snapshot?.evidence_map ?? emptyMap(draft))
      setSemanticReview(next.snapshot?.latest_semantic_review ?? undefined)
      onPublicationChange(next.publication)
    }).catch((nextError) => {
      if (controller.signal.aborted || current !== generation.current || (nextError instanceof Error && nextError.name === 'AbortError')) return
      const message = nextError instanceof Error ? nextError.message : 'Evidence could not be loaded.'
      setError(message)
      onPublicationChange(undefined)
    }).finally(() => {
      if (!controller.signal.aborted && current === generation.current) setLoading(false)
    })
    return () => controller.abort()
  }, [draft, lessonId, onPublicationChange])

  const snapshot = envelope?.snapshot
  const mathCheck = envelope?.report.checks.mathematical
  const humanFindings = envelope?.report.findings.filter((finding) => finding.severity === 'human') ?? []
  const blockingFindings = envelope?.report.findings.filter((finding) => finding.severity === 'blocking') ?? []
  const mapDirty = Boolean(map && JSON.stringify(map) !== JSON.stringify(snapshot?.evidence_map ?? (draft ? emptyMap(draft) : undefined)))

  useEffect(() => {
    const current = envelopeIdentity?.lessonId === lessonId && envelopeIdentity.draftVersion === draft?.version
    onPublicationChange(mapDirty || !current ? undefined : envelope?.publication)
  }, [draft?.version, envelope?.publication, envelopeIdentity, lessonId, mapDirty, onPublicationChange])

  const saveMap = async () => {
    if (!draft || !map) return
    const current = generation.current
    setBusy('save'); setError(undefined)
    try {
      const next = await studyApi.saveLiveEvidence(lessonId, draft.version, map)
      if (current !== generation.current) return
      setEnvelope(next); setEnvelopeIdentity({ lessonId, draftVersion: draft.version }); setMap(next.snapshot?.evidence_map ?? map); setSemanticReview(undefined)
      setDecision(''); setNote(''); setResolutions({})
      onPublicationChange(next.publication)
      onNotice('Evidence snapshot saved. Deterministic and provenance checks were run on this exact draft.')
    } catch (nextError) {
      if (current !== generation.current) return
      const message = nextError instanceof Error ? nextError.message : 'Evidence could not be saved.'
      setError(message); onNotice(message)
    } finally { if (current === generation.current) setBusy(undefined) }
  }

  const prepareSemanticReview = async () => {
    if (!draft || !snapshot) return
    const current = generation.current
    setBusy('package'); setError(undefined)
    try {
      const prepared = await studyApi.prepareSemanticReview(lessonId, { draft_version: draft.version, snapshot_id: snapshot.id, definition_hash: snapshot.definition_hash })
      if (current !== generation.current) return
      const url = URL.createObjectURL(new Blob([JSON.stringify(prepared, null, 2)], { type: 'application/json' }))
      const link = document.createElement('a')
      link.href = url
      link.download = `lesson-${lessonId}-draft-${draft.version}-semantic-review-package.json`
      link.click()
      URL.revokeObjectURL(url)
      onNotice(prepared.disclosure || 'Local review package downloaded. No AI review was performed.')
    } catch (nextError) {
      if (current !== generation.current) return
      const message = nextError instanceof Error ? nextError.message : 'The local review package could not be prepared.'
      setError(message); onNotice(message)
    } finally { if (current === generation.current) setBusy(undefined) }
  }

  const submitHumanReview = async () => {
    if (!draft || !snapshot || !decision || !note.trim()) return
    const current = generation.current
    const required = decision === 'approve' ? humanFindings : []
    if (required.some((finding) => !resolutions[finding.id]?.trim())) {
      setError('Explain how every human-review finding was resolved before approving.')
      return
    }
    setBusy('review'); setError(undefined)
    try {
      const next = await studyApi.reviewLiveEvidence(lessonId, {
        draft_version: draft.version,
        snapshot_id: snapshot.id,
        definition_hash: snapshot.definition_hash,
        decision,
        resolutions: required.map((finding) => ({ finding_id: finding.id, rationale: resolutions[finding.id].trim() })),
        note: note.trim(),
      })
      if (current !== generation.current) return
      setEnvelope(next); setEnvelopeIdentity({ lessonId, draftVersion: draft.version }); onPublicationChange(next.publication)
      onNotice(decision === 'approve' ? 'Human evidence review recorded for this saved snapshot.' : 'Evidence snapshot rejected for revision.')
    } catch (nextError) {
      if (current !== generation.current) return
      const message = nextError instanceof Error ? nextError.message : 'Human review could not be recorded.'
      setError(message); onNotice(message)
    } finally { if (current === generation.current) setBusy(undefined) }
  }

  if (!draft) return <section className="evidence-panel"><div className="evidence-empty"><h3>Evidence review starts after the first save</h3><p>Save the script to bind evidence to an immutable draft version and definition hash.</p></div></section>
  if (loading || !map) return <section className="evidence-panel" aria-busy="true"><div className="evidence-empty"><p>Loading evidence for draft v{draft.version}…</p></div></section>

  const canApprove = Boolean(snapshot && decision === 'approve' && note.trim() && !blockingFindings.length && humanFindings.every((finding) => resolutions[finding.id]?.trim()))
  const canReject = Boolean(snapshot && decision === 'reject' && note.trim())

  return (
    <section className="evidence-panel" aria-labelledby="evidence-heading">
      <header className="evidence-heading">
        <div><span className="study-eyebrow">Saved draft v{draft.version}</span><h3 id="evidence-heading">Claim evidence and review</h3><p>Evidence links and executable checks support review; they do not prove scientific truth. A person must approve each saved snapshot before compilation.</p></div>
        <StatusBadge publication={envelope?.publication} dirty={mapDirty} />
      </header>
      {error && <div className="study-error-summary" role="alert"><strong>Evidence workflow needs attention.</strong><p>{error}</p></div>}

      <div className="evidence-body">
        <section className="evidence-section" aria-labelledby="claim-map-heading">
          <div className="evidence-section-heading"><div><h4 id="claim-map-heading">Claim map</h4><p>Connect each claim to exact saved blocks or equations, and state assumptions and derivation.</p></div><button type="button" className="study-button compact" disabled={Boolean(busy) || !mapDirty} onClick={() => void saveMap()}>{busy === 'save' ? 'Checking…' : 'Save evidence snapshot'}</button></div>
          <div className="evidence-claim-list">
            {map.claims.map((claim, claimIndex) => {
              const definitionClaim = draft.definition.plan.claims.find((item) => item.id === claim.claim_id)
              return <article className="evidence-claim" key={claim.claim_id}>
                <div className="evidence-claim-title"><code>{claim.claim_id}</code><strong>{definitionClaim?.text ?? 'Claim not found in this draft'}</strong></div>
                <label>Assumptions, one per line<textarea value={claim.assumptions.join('\n')} onChange={(event) => setMap(updateClaim(map, claimIndex, { assumptions: lines(event.target.value) }))} /></label>
                <label>Derivation or scope<textarea value={claim.derivation} onChange={(event) => setMap(updateClaim(map, claimIndex, { derivation: event.target.value }))} placeholder="Explain how the anchors support this claim, including limits." /></label>
                <div className="evidence-anchor-list">
                  {claim.anchors.map((anchor, anchorIndex) => <div className="evidence-anchor-edit" key={`${claim.claim_id}-${anchorIndex}`}>
                    <label>Content revision<input type="number" min="1" value={anchor.content_revision_id} onChange={(event) => setMap(updateAnchor(map, claimIndex, anchorIndex, { content_revision_id: Number(event.target.value) }))} /></label>
                    <label>Block ID<input value={anchor.block_id} onChange={(event) => setMap(updateAnchor(map, claimIndex, anchorIndex, { block_id: event.target.value }))} /></label>
                    <label>Equation ID (optional)<input value={anchor.equation_id ?? ''} onChange={(event) => setMap(updateAnchor(map, claimIndex, anchorIndex, { equation_id: event.target.value || null }))} /></label>
                    <button type="button" className="study-button compact" onClick={() => setMap({ ...map, claims: map.claims.map((item, index) => index === claimIndex ? { ...item, anchors: item.anchors.filter((_, index) => index !== anchorIndex) } : item) })}>Remove</button>
                  </div>)}
                  <button type="button" className="study-button compact" onClick={() => setMap({ ...map, claims: map.claims.map((item, index) => index === claimIndex ? { ...item, anchors: [...item.anchors, { content_revision_id: definitionClaim?.content_revision_ids[0] ?? 0, block_id: '', equation_id: null }] } : item) })}>Add source anchor</button>
                </div>
                {snapshot && <ResolvedAnchors claimId={claim.claim_id} envelope={envelope} sources={sources} />}
              </article>
            })}
          </div>
        </section>

        <RelationsEditor map={map} claimIds={draft.definition.plan.claims.map((claim) => claim.id)} onChange={setMap} />
        <PrerequisitesEditor map={map} prerequisites={draft.definition.plan.prerequisites} onChange={setMap} />
        <ChecksEditor map={map} claimIds={draft.definition.plan.claims.map((claim) => claim.id)} sceneIds={draft.definition.scenes.map((scene) => scene.id)} onChange={setMap} />

        <section className="evidence-section" aria-labelledby="checks-heading">
          <div className="evidence-section-heading"><div><h4 id="checks-heading">Review report</h4><p>Structural, provenance, and deterministic math checks are separate from advisory semantic review and human approval.</p></div></div>
          <div className="evidence-report-grid">
            <ReportCard title="Structural and provenance" value={snapshot ? (blockingFindings.length ? `${blockingFindings.length} blocking` : 'No blocking findings') : 'Not checked'} tone={blockingFindings.length ? 'danger' : snapshot ? 'good' : 'muted'} />
            <ReportCard title="Deterministic math" value={!mathCheck || mathCheck.status === 'not_run' ? 'No typed math assertions checked' : mathCheck.status === 'passed' ? `${mathCheck.assertion_count} assertions passed` : `Failures among ${mathCheck.assertion_count} assertions; see findings`} tone={mathCheck?.status === 'passed' ? 'good' : mathCheck?.status === 'failed' ? 'danger' : 'warning'} />
            <ReportCard title="Scientific correctness" value="Not verified" tone="warning" />
            <ReportCard title="Human review" value={snapshot?.latest_human_review?.decision ?? 'Required'} tone={snapshot?.latest_human_review?.decision === 'approve' ? 'good' : 'warning'} />
          </div>
          {envelope?.report.findings.length ? <ul className="evidence-findings">{envelope.report.findings.map((finding) => <li className={finding.severity} key={finding.id}><strong>{finding.severity === 'blocking' ? 'Blocking' : 'Human review'}</strong><span>{finding.message}</span>{finding.claim_id && <code>{finding.claim_id}</code>}</li>)}</ul> : snapshot ? <p className="study-success">No checker findings. Human approval is still required.</p> : <p className="study-muted">Save the evidence map to run checks.</p>}
        </section>

        <section className="evidence-section" aria-labelledby="semantic-heading">
          <div className="evidence-section-heading"><div><h4 id="semantic-heading">Semantic adviser package</h4><p>Download a local package for a separately authorized AI review. This does not send data, perform a review, or approve publication.</p></div><button type="button" className="study-button compact" disabled={Boolean(busy) || !snapshot || mapDirty} onClick={() => void prepareSemanticReview()}>{busy === 'package' ? 'Preparing…' : 'Download local review package'}</button></div>
          {semanticReview ? <SemanticFindings review={semanticReview} /> : <p className="study-muted">No semantic advice is attached to this snapshot. Any imported provider result is advisory and its origin must be verified.</p>}
        </section>

        <section className="evidence-section human-review" aria-labelledby="human-heading">
          <div className="evidence-section-heading"><div><h4 id="human-heading">Human review decision</h4><p>Inspect the source anchors, math checks, contradictions, and missing prerequisites before making an explicit decision. Approval is a human attestation for this snapshot, not proof of scientific correctness.</p></div></div>
          {humanFindings.map((finding) => <label key={finding.id}>Resolution for “{finding.message}”<textarea value={resolutions[finding.id] ?? ''} onChange={(event) => setResolutions((current) => ({ ...current, [finding.id]: event.target.value }))} placeholder="What did you inspect or change, and why is it resolved?" /></label>)}
          <label>Review note<textarea value={note} onChange={(event) => setNote(event.target.value)} placeholder="Record what you inspected and the basis for the decision." /></label>
          <fieldset><legend>Decision</legend><label><input type="radio" name={`evidence-decision-${lessonId}`} checked={decision === 'approve'} onChange={() => setDecision('approve')} /> Approve this exact snapshot</label><label><input type="radio" name={`evidence-decision-${lessonId}`} checked={decision === 'reject'} onChange={() => setDecision('reject')} /> Reject and revise</label></fieldset>
          <div className="evidence-review-actions"><button type="button" className="study-button primary" disabled={Boolean(busy) || mapDirty || (!canApprove && !canReject)} onClick={() => void submitHumanReview()}>{busy === 'review' ? 'Recording…' : 'Record human decision'}</button><small>Approval cannot waive blocking findings, including explicit contradictions.</small></div>
        </section>
      </div>
    </section>
  )
}

function updateClaim(map: EvidenceMap, index: number, patch: Partial<EvidenceMap['claims'][number]>): EvidenceMap {
  return { ...map, claims: map.claims.map((claim, itemIndex) => itemIndex === index ? { ...claim, ...patch } : claim) }
}
function updateAnchor(map: EvidenceMap, claimIndex: number, anchorIndex: number, patch: Partial<EvidenceMap['claims'][number]['anchors'][number]>): EvidenceMap {
  return { ...map, claims: map.claims.map((claim, index) => index === claimIndex ? { ...claim, anchors: claim.anchors.map((anchor, itemIndex) => itemIndex === anchorIndex ? { ...anchor, ...patch } : anchor) } : claim) }
}
const lines = (value: string) => value.split('\n').map((item) => item.trim()).filter(Boolean)

function StatusBadge({ publication, dirty }: { publication?: EvidenceEnvelope['publication']; dirty: boolean }) {
  if (dirty) return <span className="evidence-status blocked">Unsaved evidence changes</span>
  return <span className={`evidence-status ${publication?.allowed ? 'allowed' : 'blocked'}`}>{publication?.allowed ? 'Eligible to compile' : publication ? 'Compilation blocked' : 'Checking eligibility'}</span>
}

function ResolvedAnchors({ claimId, envelope, sources }: { claimId: string; envelope?: EvidenceEnvelope; sources: SourceSummary[] }) {
  const anchors = envelope?.snapshot?.provenance.anchors.filter((anchor) => anchor.claim_id === claimId) ?? []
  if (!anchors.length) return null
  return <div className="resolved-anchors"><strong>Resolved source locations</strong>{anchors.map((anchor) => {
    const source = sources.find((item) => item.id === anchor.source_id)
    const page = source?.pages?.find((item) => Number(item.id) === anchor.page_id || item.number === anchor.page_number)
    return <div className="resolved-anchor" key={`${anchor.content_revision_id}-${anchor.block_id}-${anchor.equation_id ?? ''}`}>
      <div><span>{source?.title ?? `Source ${anchor.source_id}`} · page {anchor.page_number}</span><code>{anchor.block_id}{anchor.equation_id ? ` / ${anchor.equation_id}` : ''}</code>{page?.image_url && <a href={page.image_url} target="_blank" rel="noreferrer">Open local page image</a>}</div>
      {page?.image_url && anchor.crop && <SourceCrop imageUrl={page.image_url} crop={anchor.crop} width={page.width} height={page.height} label={`Source crop for ${claimId}, page ${anchor.page_number}`} />}
      {anchor.equation_latex && <pre>{anchor.equation_latex}</pre>}
    </div>
  })}</div>
}

function SourceCrop({ imageUrl, crop, width = 1, height = 1, label }: { imageUrl: string; crop: number[]; width?: number; height?: number; label: string }) {
  const [x = 0, y = 0, cropWidth = 1, cropHeight = 1] = crop
  const normalized = crop.every((value) => value >= 0 && value <= 1)
  const box = normalized ? [x * width, y * height, cropWidth * width, cropHeight * height] : [x, y, cropWidth, cropHeight]
  return <svg className="evidence-source-crop" viewBox={`${box[0]} ${box[1]} ${Math.max(box[2], 1)} ${Math.max(box[3], 1)}`} role="img" aria-label={label}><image href={imageUrl} width={width} height={height} /></svg>
}

function RelationsEditor({ map, claimIds, onChange }: { map: EvidenceMap; claimIds: string[]; onChange: (map: EvidenceMap) => void }) {
  const add = () => onChange({ ...map, relations: [...map.relations, { type: 'requires', from_claim_id: claimIds[0] ?? '', to_claim_id: claimIds[0] ?? '' }] })
  return <section className="evidence-section"><div className="evidence-section-heading"><div><h4>Claim relationships</h4><p>Record definitions, derivations, requirements, and contradictions explicitly.</p></div><button type="button" className="study-button compact" onClick={add} disabled={!claimIds.length}>Add relationship</button></div>{map.relations.map((relation, index) => <div className="evidence-row relation-row" key={index}><Select value={relation.from_claim_id} values={claimIds} onChange={(from_claim_id) => onChange(replaceRelation(map, index, { from_claim_id }))} /><select aria-label="Relationship type" value={relation.type} onChange={(event) => onChange(replaceRelation(map, index, { type: event.target.value as EvidenceRelation['type'] }))}><option value="defines">defines</option><option value="derived_from">derived from</option><option value="requires">requires</option><option value="contradicts">contradicts</option></select><Select value={relation.to_claim_id} values={claimIds} onChange={(to_claim_id) => onChange(replaceRelation(map, index, { to_claim_id }))} /><button type="button" className="study-button compact" onClick={() => onChange({ ...map, relations: map.relations.filter((_, itemIndex) => itemIndex !== index) })}>Remove</button></div>)}</section>
}
function replaceRelation(map: EvidenceMap, index: number, patch: Partial<EvidenceRelation>) { return { ...map, relations: map.relations.map((item, itemIndex) => itemIndex === index ? { ...item, ...patch } : item) } }

function PrerequisitesEditor({ map, prerequisites, onChange }: { map: EvidenceMap; prerequisites: string[]; onChange: (map: EvidenceMap) => void }) {
  return <section className="evidence-section"><div className="evidence-section-heading"><div><h4>Prerequisites</h4><p>Identify the claims that establish each prerequisite, or explain why it is assumed.</p></div></div>{prerequisites.map((text, index) => {
    const item = map.prerequisites.find((entry) => entry.prerequisite_index === index) ?? { prerequisite_index: index, claim_ids: [], rationale: '' }
    const update = (patch: Partial<typeof item>) => onChange({ ...map, prerequisites: [...map.prerequisites.filter((entry) => entry.prerequisite_index !== index), { ...item, ...patch }].sort((a, b) => a.prerequisite_index - b.prerequisite_index) })
    return <div className="evidence-prerequisite" key={index}><strong>{index + 1}. {text}</strong><label>Supporting claim IDs<input value={item.claim_ids.join(', ')} onChange={(event) => update({ claim_ids: event.target.value.split(',').map((value) => value.trim()).filter(Boolean) })} /></label><label>Rationale<textarea value={item.rationale} onChange={(event) => update({ rationale: event.target.value })} /></label></div>
  })}</section>
}

function ChecksEditor({ map, claimIds, sceneIds, onChange }: { map: EvidenceMap; claimIds: string[]; sceneIds: string[]; onChange: (map: EvidenceMap) => void }) {
  return <section className="evidence-section"><div className="evidence-section-heading"><div><h4>Executable math and equations</h4><p>Assertions are checked by code against the saved scene model. Equations remain explicit review evidence.</p></div></div>
    <div className="evidence-subheading"><strong>Deterministic assertions</strong><button type="button" className="study-button compact" disabled={!claimIds.length || !sceneIds.length} onClick={() => onChange({ ...map, assertions: [...map.assertions, { claim_id: claimIds[0], scene_id: sceneIds[0], kind: 'timing_interval', output: 'passes', expected: true, unit: 'boolean' }] })}>Add assertion</button></div>
    {map.assertions.map((assertion, index) => <div className="evidence-row assertion-row" key={index}><Select value={assertion.claim_id} values={claimIds} onChange={(claim_id) => onChange({ ...map, assertions: map.assertions.map((item, i) => i === index ? { ...item, claim_id } : item) })} /><Select value={assertion.scene_id} values={sceneIds} onChange={(scene_id) => onChange({ ...map, assertions: map.assertions.map((item, i) => i === index ? { ...item, scene_id } : item) })} /><select aria-label="Model kind" value={assertion.kind} onChange={(event) => onChange({ ...map, assertions: map.assertions.map((item, i) => i === index ? { ...item, kind: event.target.value as typeof assertion.kind } : item) })}><option value="timing_interval">timing interval</option><option value="quadratic_derivative">quadratic derivative</option></select><input aria-label="Model output" value={assertion.output} onChange={(event) => onChange({ ...map, assertions: map.assertions.map((item, i) => i === index ? { ...item, output: event.target.value } : item) })} /><input aria-label="Expected value" value={String(assertion.expected)} onChange={(event) => { const raw = event.target.value; const expected = raw === 'true' ? true : raw === 'false' ? false : Number(raw); onChange({ ...map, assertions: map.assertions.map((item, i) => i === index ? { ...item, expected } : item) }) }} /><select aria-label="Expected unit" value={assertion.unit} onChange={(event) => onChange({ ...map, assertions: map.assertions.map((item, i) => i === index ? { ...item, unit: event.target.value as typeof assertion.unit } : item) })}><option value="ps">ps</option><option value="boolean">boolean</option><option value="dimensionless">dimensionless</option></select><button type="button" className="study-button compact" onClick={() => onChange({ ...map, assertions: map.assertions.filter((_, i) => i !== index) })}>Remove</button></div>)}
    <div className="evidence-subheading"><strong>Equations</strong><button type="button" className="study-button compact" disabled={!claimIds.length} onClick={() => onChange({ ...map, equations: [...map.equations, { claim_id: claimIds[0], equation_id: '', latex: '' }] })}>Add equation</button></div>
    {map.equations.map((equation, index) => <div className="evidence-row equation-row" key={index}><Select value={equation.claim_id} values={claimIds} onChange={(claim_id) => onChange({ ...map, equations: map.equations.map((item, i) => i === index ? { ...item, claim_id } : item) })} /><input aria-label="Equation ID" value={equation.equation_id} onChange={(event) => onChange({ ...map, equations: map.equations.map((item, i) => i === index ? { ...item, equation_id: event.target.value } : item) })} /><input aria-label="Equation LaTeX" value={equation.latex} onChange={(event) => onChange({ ...map, equations: map.equations.map((item, i) => i === index ? { ...item, latex: event.target.value } : item) })} /><button type="button" className="study-button compact" onClick={() => onChange({ ...map, equations: map.equations.filter((_, i) => i !== index) })}>Remove</button></div>)}
  </section>
}

function Select({ value, values, onChange }: { value: string; values: string[]; onChange: (value: string) => void }) { return <select value={value} onChange={(event) => onChange(event.target.value)}>{values.map((item) => <option value={item} key={item}>{item}</option>)}</select> }
function ReportCard({ title, value, tone }: { title: string; value: string; tone: string }) { return <div className={`evidence-report-card ${tone}`}><span>{title}</span><strong>{value}</strong></div> }
function SemanticFindings({ review }: { review: EvidenceReviewRecord }) {
  const findings = (review.findings ?? []) as SemanticFinding[]
  return <div className="semantic-review"><p><strong>Advisory only.</strong> {review.note}</p>{findings.length ? <ul>{findings.map((finding, index) => <li key={`${finding.claim_id}-${index}`}><span className={`semantic-verdict ${finding.verdict}`}>{finding.verdict}</span><code>{finding.claim_id}</code> {finding.rationale}</li>)}</ul> : null}</div>
}
