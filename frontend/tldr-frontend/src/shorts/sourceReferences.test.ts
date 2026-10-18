import { describe, expect, it } from 'vitest'
import { shortSourceReferences } from './sourceReferences'
import type { ShortRevision } from './types'
import type { ContentRevision } from '../study/types'
import type { Source } from '../types'
const short = { id: 9, title: 'Setup', definition: { content_refs: [{ content_revision_id: 1, block_ids: ['equation'], equation_ids: [] }] } } as unknown as ShortRevision
const document = { id: 1, source: 12, document: { blocks: [{ id: 'equation', page_id: 22, region_id: 5 }] } } as unknown as ContentRevision
const source = { id: 12, title: 'Course original', pages: [{ id: 22, number: 22, regions: [{ id: 5 }] }] } as unknown as Source

describe('Short source identity', () => {
  it('opens only the exact bound page and region', () => {
    expect(shortSourceReferences(short, [document], [source]).citations).toEqual([{ source_id: 12, source_title: 'Course original', page_id: 22, page_number: 22, region_id: 5, quote: '' }])
  })
  it('rejects foreign course sources and different content revisions', () => {
    expect(shortSourceReferences(short, [document], []).citations).toEqual([])
    expect(shortSourceReferences(short, [{ ...document, id: 2 }], [source]).citations).toEqual([])
  })
  it('does not substitute a page for a missing bound region', () => {
    const missing = { ...source, pages: [{ ...source.pages[0], regions: [] }] }
    expect(shortSourceReferences(short, [document], [missing]).citations).toEqual([])
  })
})
