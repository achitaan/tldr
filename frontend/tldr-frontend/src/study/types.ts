import type { Job } from '../types'

export type ReviewState = 'pending' | 'accepted' | 'uncertain'
export type Provenance = 'embedded' | 'ocr' | 'manual' | 'generated'
export type InlineMath = { id: string; latex: string }
export type DerivationStep = { id: string; latex: string; text: string }

type ContentBlockBase = {
  id: string
  page_id: number | string
  region_id?: number | string
  raw: string
  provenance: Provenance
  review: ReviewState
  issues: string[]
  bbox?: [number, number, number, number]
}

export type ContentBlock = ContentBlockBase & (
  | { kind: 'heading'; text: string; level: number }
  | { kind: 'paragraph'; text: string; inline_math?: InlineMath[] }
  | { kind: 'equation'; latex: string; label: string }
  | { kind: 'list'; items: string[] }
  | { kind: 'table'; headers: string[]; rows: string[][] }
  | { kind: 'figure'; caption: string }
  | { kind: 'derivation'; steps: DerivationStep[] }
)

export type ContentDocument = { version: 1; title: string; blocks: ContentBlock[] }
export type ContentRevision = {
  id: number
  source: number
  number: number
  source_digest: string
  document: ContentDocument
  accepted: boolean
  parent: number | null
  created_at: string
}

export type SourcePageSummary = { id: number | string; number: number; text?: string; original_text?: string; image_url?: string; width?: number; height?: number }
export type SourceSummary = { id: number; course: number; title: string; source_url?: string; original_url?: string; status?: string; error?: string; pages?: SourcePageSummary[] }
export type ContentRef = { content_revision_id: number; block_ids: string[]; equation_ids: string[] }
export type LiveClaim = {
  id: string
  text: string
  kind: 'source_supported' | 'derived' | 'illustrative' | 'unresolved'
  content_revision_ids: number[]
  review: 'accepted' | 'pending'
}
export type TimingInputs = { edge_ps: number; setup_ps: number; hold_ps: number; valid_from_ps: number; valid_until_ps: number }
export type QuadraticInputs = { a: number; b: number; c: number; x: number; h: number }
export type LiveScene = {
  id: string
  title: string
  model: { kind: 'timing_interval'; version: 1; inputs: TimingInputs } | { kind: 'quadratic_derivative'; version: 1; inputs: QuadraticInputs } | { kind: 'text_card'; version: 1; inputs: { text: string; latex: string } }
  assumptions: string[]
  object_ids: string[]
  equation_ids: string[]
}
export type LiveVisualInstruction = { focus: string; reveal: string[]; transition_seconds: number }
export type LiveSegmentDefinition = {
  id: string
  scene_id: string
  text: string
  claim_ids: string[]
  equation_ids: string[]
  visual: LiveVisualInstruction
  pronunciations: Array<{ term: string; spoken: string }>
  review: 'accepted' | 'pending'
}
export type LivePractice = { id: string; segment_id: string; question: string; answer: string; hints: string[]; hidden_objects: string[] }
export type LiveDefinition = {
  version: 1
  title: string
  purpose: 'short_example'
  style_version: number
  content_refs: ContentRef[]
  plan: { version: 2; goal: string; prerequisites: string[]; glossary: Array<{ term: string; meaning: string }>; claims: LiveClaim[] }
  scenes: LiveScene[]
  segments: LiveSegmentDefinition[]
  practice: LivePractice[]
  bindings: Array<{ content_revision_id: number; block_id: string; segment_id: string }>
}
export type LiveManifestSegment = { id: string; scene_id: string; start_seconds: number; end_seconds: number; text: string; visual: LiveVisualInstruction }
export type LiveManifestPractice = LivePractice & { time_seconds: number }
export type LiveManifest = {
  version: 1
  definition_hash: string
  duration_seconds: number
  audio_url: string
  captions_url: string
  transcript_url: string
  segments: LiveManifestSegment[]
  practice: LiveManifestPractice[]
  asset_hashes: Record<string, string>
  alignment: unknown
  review: unknown
}
export type LiveDraft = { version: number; definition: LiveDefinition }

export type EvidenceAnchor = { content_revision_id: number; block_id: string; equation_id: string | null }
export type ClaimEvidence = { claim_id: string; anchors: EvidenceAnchor[]; assumptions: string[]; derivation: string }
export type EvidenceRelation = { type: 'defines' | 'derived_from' | 'requires' | 'contradicts'; from_claim_id: string; to_claim_id: string }
export type EvidencePrerequisite = { prerequisite_index: number; claim_ids: string[]; rationale: string }
export type EvidenceAssertion = {
  claim_id: string
  scene_id: string
  kind: 'timing_interval' | 'quadratic_derivative'
  output: string
  expected: number | boolean
  unit: 'ps' | 'boolean' | 'dimensionless'
}
export type EvidenceEquation = { claim_id: string; equation_id: string; latex: string }
export type EvidenceMap = {
  version: 1
  claims: ClaimEvidence[]
  relations: EvidenceRelation[]
  prerequisites: EvidencePrerequisite[]
  assertions: EvidenceAssertion[]
  equations: EvidenceEquation[]
}
export type EvidenceFinding = { id: string; severity: 'blocking' | 'human'; code: string; message: string; claim_id: string | null }
export type EvidenceProvenanceAnchor = EvidenceAnchor & {
  claim_id: string
  source_id: number
  page_id: number
  page_number: number
  region_id: number | null
  crop: number[] | null
  source_digest: string
  block_hash: string
  equation_latex: string | null
  equation_hash: string | null
}
export type EvidenceProvenance = {
  anchors: EvidenceProvenanceAnchor[]
  content_hashes: Array<{ content_revision_id: number; document_hash: string; source_digest: string; provenance_hash: string }>
}
export type SemanticFinding = { claim_id: string; verdict: 'supported' | 'unsupported' | 'uncertain' | 'contradicted'; rationale: string }
export type EvidenceReviewRecord = {
  id: number
  reviewer_type?: 'human' | 'provider'
  decision: 'approve' | 'reject' | 'advisory'
  note: string
  findings?: EvidenceFinding[] | SemanticFinding[]
  resolutions?: Array<{ finding_id: string; rationale: string }>
  prompt_metadata?: unknown
  created_at?: string
}
export type EvidenceSnapshot = {
  id: number
  draft_version: number
  definition_hash: string
  map_hash: string
  evidence_map: EvidenceMap
  provenance: EvidenceProvenance
  findings: EvidenceFinding[]
  prompt_metadata: unknown
  latest_human_review?: EvidenceReviewRecord | null
  latest_semantic_review?: EvidenceReviewRecord | null
  created_at: string
}
export type EvidenceEnvelope = {
  draft_version: number
  definition_hash: string
  snapshot: EvidenceSnapshot | null
  report: {
    findings: EvidenceFinding[]
    deterministic_passed: boolean
    scientific_correctness_verified: false
    checks: {
      mathematical: { status: 'not_run' | 'passed' | 'failed'; assertion_count: number }
      provenance: { status: 'passed' | 'failed' | 'not_run' }
      structural: { status: 'passed' | 'failed' | 'not_run' }
      semantic: { status: 'human_review_required' }
    }
  }
  publication: { allowed: boolean; reason: string; snapshot_id: number | null; review_id: number | null }
}
export type SemanticReviewPackageResponse = {
  review_package: {
    version: 1
    candidate: unknown
    resolved_evidence: unknown
    output_schema: unknown
    prompt_metadata: { name: string; version: number; sha256: string }
    prompt: string
  }
  disclosure: string
}
export type LiveRevision = { id: number; lesson: number; number?: number; format: 'live_scene_v1'; live_definition: LiveDefinition; live_manifest: LiveManifest; created_at?: string }
export type LessonRevisionSummary = { id: number; number: number; format?: 'legacy_manim' | 'live_scene_v1'; live_definition?: LiveDefinition | null; live_manifest?: LiveManifest | null }
export type LessonSummary = { id: number; course: number; title: string; revisions: LessonRevisionSummary[] }
export type ValidationIssue = { path?: string; code?: string; message: string }
export type ValidationResult = { valid: boolean; issues: Array<ValidationIssue | string> }
export type LiveSession = { time_seconds: number; practice_enabled: boolean }
export type AttemptAction = 'attempt' | 'hint' | 'reveal' | 'skip'
export type AttemptResult = { id: number; practice_id: string; action: AttemptAction; response: string; created_at: string; mastery_inferred: false }
export type ExtractionProposal = { document: ContentDocument; source_digest: string; source_provenance: unknown; warnings: string[] }
export type StudyJob = Job
export type TutorContext = {
  version: 1
  revision_id: number
  scene_id?: string
  segment_id?: string
  time_seconds: number
  object_ids: string[]
  overrides: Record<string, number>
  exploration_segment_id?: string
  practice_id?: string
  label: string
}
