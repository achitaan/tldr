import { request } from '../lib/api'
import type { LessonStudyScope } from '../types'
import type { AttemptAction, AttemptResult, ContentDocument, ContentRevision, EvidenceEnvelope, EvidenceMap, ExtractionProposal, LessonSummary, LiveDefinition, LiveDraft, LiveRevision, LiveSession, SemanticReviewPackageResponse, SourceSummary, StudyJob, ValidationResult } from './types'

const API_ROOT = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? '/api'

export const studyApi = {
  sources: (courseId: number, signal?: AbortSignal) => request<SourceSummary[]>(`/sources/?course=${courseId}`, { signal }),
  lessons: (courseId: number, signal?: AbortSignal) => request<LessonSummary[]>(`/lessons/?course=${courseId}`, { signal }),
  createLiveLesson: (courseId: number, title: string, study_scope?: LessonStudyScope) => request<LessonSummary>(`/courses/${courseId}/live-lessons/`, { method: 'POST', body: { title, ...(study_scope ? { study_scope } : {}) } }),
  contentRevisions: (sourceId: number, signal?: AbortSignal) => request<ContentRevision[]>(`/sources/${sourceId}/content/`, { signal }),
  saveContentRevision: (sourceId: number, body: { base_revision_id: number | null; document: ContentDocument; accept: boolean }) => request<ContentRevision>(`/sources/${sourceId}/content/`, { method: 'POST', body }),
  extractContent: (sourceId: number) => request<ExtractionProposal>(`/sources/${sourceId}/content/extract/`, { method: 'POST', body: {} }),
  contentTexUrl: (contentRevisionId: number) => `${API_ROOT}/content/${contentRevisionId}/tex/`,
  liveDraft: (lessonId: number, signal?: AbortSignal) => request<LiveDraft | null>(`/lessons/${lessonId}/live-draft/`, { signal }),
  saveLiveDraft: (lessonId: number, body: { base_version: number | null; definition: LiveDefinition }) => request<LiveDraft>(`/lessons/${lessonId}/live-draft/`, { method: 'POST', body }),
  validateLive: (lessonId: number, definition: LiveDefinition) => request<ValidationResult>(`/lessons/${lessonId}/live-validate/`, { method: 'POST', body: { definition } }),
  compileLive: (lessonId: number, draftVersion: number) => request<{ job: StudyJob }>(`/lessons/${lessonId}/live-compile/`, { method: 'POST', body: { draft_version: draftVersion } }),
  liveEvidence: (lessonId: number, signal?: AbortSignal) => request<EvidenceEnvelope>(`/lessons/${lessonId}/live-evidence/`, { signal }),
  saveLiveEvidence: (lessonId: number, draftVersion: number, evidenceMap: EvidenceMap) => request<EvidenceEnvelope>(`/lessons/${lessonId}/live-evidence/`, { method: 'POST', body: { draft_version: draftVersion, evidence_map: evidenceMap } }),
  reviewLiveEvidence: (lessonId: number, body: { draft_version: number; snapshot_id: number; definition_hash: string; decision: 'approve' | 'reject'; resolutions: Array<{ finding_id: string; rationale: string }>; note: string }) => request<EvidenceEnvelope>(`/lessons/${lessonId}/live-evidence/review/`, { method: 'POST', body }),
  prepareSemanticReview: (lessonId: number, body: { draft_version: number; snapshot_id: number; definition_hash: string }) => request<SemanticReviewPackageResponse>(`/lessons/${lessonId}/live-evidence/semantic-review/`, { method: 'POST', body }),
  liveRevision: (revisionId: number, signal?: AbortSignal) => request<LiveRevision>(`/live-revisions/${revisionId}/`, { signal }),
  exportLive: (revisionId: number) => request<{ job: StudyJob }>(`/live-revisions/${revisionId}/export/`, { method: 'POST' }),
  liveSession: (revisionId: number, signal?: AbortSignal) => request<LiveSession>(`/live-revisions/${revisionId}/session/`, { signal }),
  saveLiveSession: (revisionId: number, session: LiveSession) => request<LiveSession>(`/live-revisions/${revisionId}/session/`, { method: 'PUT', body: session }),
  attempt: (revisionId: number, body: { practice_id: string; action: AttemptAction; response: string }) => request<AttemptResult>(`/live-revisions/${revisionId}/attempts/`, { method: 'POST', body }),
}
