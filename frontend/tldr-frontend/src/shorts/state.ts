import type { CourseShort, MakeShortsContext, ShortBinding, ShortRevision, ShortSeries } from './types'

export type FeedItem = { series: ShortSeries; short: CourseShort; revision: ShortRevision }

export function buildShortsFeed(series: ShortSeries[]): FeedItem[] {
  return series.flatMap((entry) => [...entry.shorts]
    .sort((a, b) => a.order - b.order || a.id - b.id)
    .filter(isCurrentCompiledRevision)
    .map((part) => ({ series: entry, short: part, revision: part.latest_revision! })))
}

export function adjacentFeedIndex(length: number, index: number, direction: -1 | 1): number {
  if (length <= 0) return 0
  return (index + direction + length) % length
}

export function bindingForShort(item: FeedItem): ShortBinding {
  return {
    courseId: item.series.course_id,
    contentRevisionId: item.series.content_revision_ids[0],
    lessonRevisionId: item.series.parent_revision_id ?? undefined,
    shortRevisionId: item.revision.id,
  }
}

export function isExactApprovedVersion(short: CourseShort): boolean {
  return short.review.decision === 'approve' && short.review.reviewed_version === short.version
}

export function isCurrentCompiledRevision(short: CourseShort): short is CourseShort & { latest_revision: ShortRevision } {
  return short.latest_revision_current && isExactApprovedVersion(short) && Boolean(short.latest_revision)
    && canonicalJson(short.latest_revision?.manifest.evidence) === canonicalJson(short.review.snapshot)
}

function canonicalJson(value: unknown): string {
  if (Array.isArray(value)) return '[' + value.map(canonicalJson).join(',') + ']'
  if (value && typeof value === 'object') return '{' + Object.entries(value as Record<string, unknown>).sort(([a], [b]) => a.localeCompare(b)).map(([key, entry]) => JSON.stringify(key) + ':' + canonicalJson(entry)).join(',') + '}'
  return JSON.stringify(value)
}

export function contentRevisionIdsForContext(context?: MakeShortsContext): number[] {
  if (!context) return []
  return context.kind === 'notes' ? [context.contentRevisionId] : context.contentRevisionIds
}
