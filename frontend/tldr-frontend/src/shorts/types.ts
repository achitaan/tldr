import type { Job } from '../types'
import type { LiveDefinition, LiveManifest } from '../study/types'

export type ShortCaptionPhrase = { text: string; start_seconds: number; end_seconds: number }

export type ShortBackground = {
  id: number
  course_id?: number
  title: string
  creator?: string
  source_url?: string
  license_name?: string
  license_url?: string
  url: string
  sha256: string
  width: number
  height: number
  duration_seconds: number
}

export type ShortManifest = LiveManifest & {
  format: 'short_v1'
  width: 1080
  height: 1920
  fps: 30
  caption_phrases: ShortCaptionPhrase[]
  background: { asset_id: number; asset_sha256: string; url: string; offset_seconds: number; duration_seconds: number; muted: true }
  evidence?: Record<string, unknown>
  export: null | { video_url: string; sha256: string }
}

export type ShortRevision = {
  id: number
  short_id: number
  series_id: number
  course_id: number
  number: number
  title: string
  part_index: number
  part_count: number
  definition: LiveDefinition
  manifest: ShortManifest
  video_url: string | null
}

export type ShortReview = {
  decision: 'approve' | 'reject' | ''
  note: string
  reviewed_version: number | null
  snapshot: Record<string, unknown> | null
}

export type CourseShort = {
  id: number
  series_id: number
  course_id: number
  title: string
  concept: string
  order: number
  version: number
  definition: LiveDefinition
  background: ShortBackground | null
  review: ShortReview
  latest_revision: ShortRevision | null
  latest_revision_current: boolean
  updated_at: string
}

export type ShortSeries = {
  id: number
  course_id: number
  title: string
  parent_revision_id: number | null
  content_revision_ids: number[]
  created_at: string
  shorts: CourseShort[]
}

export type ShortSession = {
  short_revision_id: number | null
  time_seconds: number
  watched_revision_ids: number[]
}

export type PendingShortTopic = { short_id: number; title: string; concept: string; status: 'pending_review' }
export type ShortJobResponse = { job: Job; pending_topics?: PendingShortTopic[] }

export type YouTubeStatus = { configured: boolean; connected: boolean; channel: { id: string; title: string } | null; setup_message?: string }
export type YouTubePreview = { preview_id: number | string; channel: { id: string; title: string }; title: string; description: string; privacy: 'private'; media_sha256: string; expires_at: string }
export type YouTubeUpload = {
  id: number | string
  status: string
  progress: number
  title: string
  description: string
  privacy: 'private' | 'unlisted' | 'public'
  made_for_kids: boolean
  contains_synthetic_media: boolean
  video_id: string | null
  video_url: string | null
  error: string | null
  needs_reconciliation?: boolean
}

export type ShortBinding = {
  courseId: number
  contentRevisionId?: number
  lessonRevisionId?: number
  shortRevisionId: number
}

export type MakeShortsContext =
  | { kind: 'notes'; contentRevisionId: number; label: string }
  | { kind: 'lesson'; lessonRevisionId: number; contentRevisionIds: number[]; label: string }
