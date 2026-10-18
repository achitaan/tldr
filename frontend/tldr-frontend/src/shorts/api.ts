import { request } from '../lib/api'
import type { Job } from '../types'
import type { LiveDefinition } from '../study/types'
import type { CourseShort, PendingShortTopic, ShortBackground, ShortRevision, ShortSeries, ShortSession, YouTubePreview, YouTubeStatus, YouTubeUpload } from './types'

export const shortsApi = {
  series: (courseId: number, signal?: AbortSignal) => request<ShortSeries[]>(`/courses/${courseId}/short-series/`, { signal }),
  createSeries: (courseId: number, body: { title: string; content_revision_ids: number[]; parent_revision_id?: number; parts?: Array<{ title: string; definition: LiveDefinition }> }) => request<ShortSeries>(`/courses/${courseId}/short-series/`, { method: 'POST', body }),
  proposeSeries: (courseId: number, body: { content_revision_ids: number[]; parent_revision_id?: number; goal: string }) => request<{ job: Job; pending_topics: PendingShortTopic[] }>(`/courses/${courseId}/short-series/propose/`, { method: 'POST', body }),
  getSeries: (seriesId: number, signal?: AbortSignal) => request<ShortSeries>(`/short-series/${seriesId}/`, { signal }),
  updateSeries: (seriesId: number, title: string) => request<ShortSeries>(`/short-series/${seriesId}/`, { method: 'PUT', body: { title } }),
  getShort: (shortId: number, signal?: AbortSignal) => request<CourseShort>(`/shorts/${shortId}/`, { signal }),
  updateShort: (shortId: number, body: { version: number; definition: LiveDefinition; title?: string }) => request<CourseShort>(`/shorts/${shortId}/`, { method: 'PUT', body }),
  reviewShort: (shortId: number, body: { version: number; decision: 'approve' | 'reject'; note: string }) => request<CourseShort>(`/shorts/${shortId}/review/`, { method: 'POST', body }),
  compileShort: (shortId: number) => request<{ job: Job }>(`/shorts/${shortId}/compile/`, { method: 'POST', body: {} }),
  shuffleShort: (shortId: number) => request<{ short: CourseShort; revision: ShortRevision | null }>(`/shorts/${shortId}/shuffle/`, { method: 'POST', body: {} }),
  revision: (revisionId: number, signal?: AbortSignal) => request<ShortRevision>(`/short-revisions/${revisionId}/`, { signal }),
  exportRevision: (revisionId: number) => request<{ job: Job }>(`/short-revisions/${revisionId}/export/`, { method: 'POST', body: {} }),
  session: (seriesId: number, signal?: AbortSignal) => request<ShortSession>(`/short-series/${seriesId}/session/`, { signal }),
  saveSession: (seriesId: number, session: ShortSession) => request<ShortSession>(`/short-series/${seriesId}/session/`, { method: 'PUT', body: session }),
  backgrounds: (courseId: number, signal?: AbortSignal) => request<{ backgrounds: ShortBackground[] }>(`/short-backgrounds/?course=${courseId}`, { signal }),
  youtubeStatus: (signal?: AbortSignal) => request<YouTubeStatus>('/youtube/status/', { signal }),
  youtubeConnect: () => request<{ authorization_url: string }>('/youtube/connect/', { method: 'POST', body: {} }),
  youtubeDisconnect: () => request<void>('/youtube/disconnect/', { method: 'POST', body: {} }),
  youtubePreview: (revisionId: number) => request<YouTubePreview>(`/short-revisions/${revisionId}/youtube-preview/`, { method: 'POST', body: {} }),
  youtubeUpload: (body: { preview_id: number | string; title: string; description: string; privacy: 'private' | 'unlisted' | 'public'; made_for_kids: boolean; contains_synthetic_media: boolean; confirmed: true }) => request<{ upload: YouTubeUpload; job: Job }>('/youtube/uploads/', { method: 'POST', body }),
  youtubeUploadStatus: (uploadId: number | string, signal?: AbortSignal) => request<YouTubeUpload>(`/youtube/uploads/${uploadId}/`, { signal }),
  reconcileYouTubeUpload: (uploadId: number | string, action: 'probe' | 'restart') => request<{ upload: YouTubeUpload; job?: Job }>(`/youtube/uploads/${uploadId}/reconcile/`, { method: 'POST', body: action === 'restart' ? { action, confirmed: true } : { action } }),
}
