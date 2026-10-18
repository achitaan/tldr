import { describe, expect, it } from 'vitest'
import { adjacentFeedIndex, bindingForShort, buildShortsFeed, contentRevisionIdsForContext, isCurrentCompiledRevision, isExactApprovedVersion } from './state'
import type { LiveDefinition } from '../study/types'
import type { CourseShort, ShortManifest, ShortRevision, ShortSeries } from './types'

const definition: LiveDefinition = { version: 1, title: 'A', purpose: 'short_example', style_version: 1, content_refs: [], plan: { version: 2, goal: '', prerequisites: [], glossary: [], claims: [] }, scenes: [], segments: [], practice: [], bindings: [] }
const evidence = { version: 1, draft_version: 2, definition_hash: 'hash', reviewer_type: 'human' }
const manifest: ShortManifest = { version: 1, definition_hash: 'x', duration_seconds: 10, audio_url: '/a', captions_url: '/c', transcript_url: '/t', segments: [], practice: [], asset_hashes: {}, alignment: {}, review: {}, format: 'short_v1', width: 1080, height: 1920, fps: 30, caption_phrases: [], background: { asset_id: 1, asset_sha256: 'b', url: '/b', offset_seconds: 0, duration_seconds: 10, muted: true }, evidence, export: null }
const revision: ShortRevision = { id: 91, short_id: 11, series_id: 7, course_id: 3, number: 2, title: 'A', part_index: 0, part_count: 2, definition, manifest, video_url: null }
const makeShort = (id: number, order: number, approved = true): CourseShort => ({ id, series_id: 7, course_id: 3, title: `Part ${id}`, concept: '', order, version: 2, definition, background: null, review: { decision: approved ? 'approve' : '', note: '', reviewed_version: approved ? 2 : null, snapshot: approved ? evidence : null }, latest_revision: approved ? { ...revision, id: 90 + id, short_id: id, part_index: order } : null, latest_revision_current: approved, updated_at: '' })
const series: ShortSeries = { id: 7, course_id: 3, title: 'Series', parent_revision_id: 44, content_revision_ids: [22], created_at: '', shorts: [makeShort(11, 1), makeShort(10, 0), makeShort(12, 2, false)] }

describe('shorts feed state', () => {
  it('keeps only the exact approved compiled versions and orders parts', () => {
    expect(buildShortsFeed([series]).map((item) => item.short.id)).toEqual([10, 11])
    expect(isExactApprovedVersion(series.shorts[0])).toBe(true)
    expect(isExactApprovedVersion(series.shorts[2])).toBe(false)
  })

  it('wraps feed navigation and preserves exact source bindings', () => {
    expect(adjacentFeedIndex(3, 2, 1)).toBe(0)
    expect(adjacentFeedIndex(3, 0, -1)).toBe(2)
    expect(bindingForShort(buildShortsFeed([series])[0])).toMatchObject({ courseId: 3, contentRevisionId: 22, lessonRevisionId: 44 })
  })

  it('retains every exact source revision when a lesson becomes Shorts', () => {
    expect(contentRevisionIdsForContext({ kind: 'lesson', lessonRevisionId: 9, contentRevisionIds: [4, 7], label: 'Lesson' })).toEqual([4, 7])
    expect(contentRevisionIdsForContext({ kind: 'notes', contentRevisionId: 12, label: 'Notes' })).toEqual([12])
  })

  it('does not republish an older compiled revision after a new version is approved', () => {
    const current = makeShort(20, 0)
    expect(isCurrentCompiledRevision(current)).toBe(true)
    const stale = { ...current, version: 3, latest_revision_current: false, review: { ...current.review, reviewed_version: 3, snapshot: { ...evidence, draft_version: 3 } } }
    expect(isCurrentCompiledRevision(stale)).toBe(false)
    expect(buildShortsFeed([{ ...series, shorts: [stale] }])).toEqual([])
  })
})
