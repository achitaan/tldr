import type { Lesson, LessonStudyScope, Source } from '../types'
import type { ContentRevision, LiveDefinition } from '../study/types'

export type ReadingScope = { mode: 'document' | 'pages' | 'chapter'; start: number; end: number; label: string }
/** Leaving whole-document mode keeps every page selected until the learner narrows the range, instead of silently jumping to page 1. */
export function scopeForModeChange(current: ReadingScope, mode: ReadingScope['mode'], source?: Source): ReadingScope {
  if (mode === 'document' || current.mode !== 'document') return { ...current, mode }
  const lastPage = Math.max(1, ...(source?.pages.map(page => page.number) ?? []))
  return { mode, start: 1, end: lastPage, label: '' }
}
export const documentScope: ReadingScope = { mode: 'document', start: 1, end: 1, label: '' }

/** Page numbers are presentation; IDs are the persistent source boundary. */
export function resolveStudyScope(source: Source | undefined, selection: ReadingScope): LessonStudyScope | undefined {
  if (!source || !Number.isSafeInteger(Number(source.id)) || !source.pages.length) return undefined
  const pages = selection.mode === 'document' ? source.pages : source.pages.filter(page => page.number >= selection.start && page.number <= selection.end)
  if (!pages.length || selection.mode !== 'document' && (!Number.isSafeInteger(selection.start) || !Number.isSafeInteger(selection.end) || selection.start > selection.end || selection.start < 1 || selection.end > Math.max(...source.pages.map(page => page.number)))) return undefined
  const pageLabel = selection.start === selection.end ? `Page ${selection.start}` : `Pages ${selection.start}–${selection.end}`
  return {
    source_id: Number(source.id), page_ids: pages.map(page => Number(page.id)), kind: selection.mode,
    label: selection.mode === 'document' ? source.title : selection.label.trim() || `${source.title} · ${pageLabel}`,
  }
}

export function lessonMatchesScope(lesson: Lesson, scope: LessonStudyScope | undefined, content: ContentRevision[] = []): boolean {
  if (!scope) return true
  if (lesson.study_scope?.source_id !== undefined) {
    return lesson.study_scope.source_id === scope.source_id && lesson.study_scope.page_ids.some(id => scope.page_ids.includes(id))
  }
  // Existing immutable lessons retain their original explicit evidence links.
  return lesson.revisions.some(revision => revision.citations.some(cite => Number(cite.source_id) === scope.source_id && scope.page_ids.includes(Number(cite.page_id)))
    || (revision as typeof revision & { live_definition?: LiveDefinition }).live_definition?.content_refs.some(ref => {
      const note = content.find(item => item.id === ref.content_revision_id && item.source === scope.source_id)
      return note?.document.blocks.some(block => ref.block_ids.includes(block.id) && scope.page_ids.includes(Number(block.page_id)))
    }))
}
