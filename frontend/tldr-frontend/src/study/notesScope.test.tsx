import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { OriginalPageContent } from './NotesWorkspace'
import { blockIsInScope, latestAcceptedRevisionForScope, missingPagesForRevision, revisionCoveredPages, sourcePagesInScope } from './notesScope'
import type { ContentBlock, ContentRevision, SourcePageSummary } from './types'

const pages: SourcePageSummary[] = [
  { id: 33, number: 22, text: 'Slide 22' },
  { id: 34, number: 23, text: 'Slide 23' },
  { id: 37, number: 26, text: 'Slide 26' },
]

function revision(id: number, number: number, accepted: boolean, pageIds: number[]): ContentRevision {
  return {
    id,
    source: 12,
    number,
    source_digest: `digest-${number}`,
    accepted,
    parent: null,
    created_at: '2026-10-18T00:00:00Z',
    document: {
      version: 1,
      title: `Revision ${number}`,
      blocks: pageIds.map((pageId, index) => ({
        id: `block-${number}-${index}`,
        kind: 'paragraph',
        page_id: pageId,
        text: `Notes for ${pageId}`,
        raw: '',
        provenance: 'embedded',
        review: 'accepted',
        issues: [],
      })),
    },
  }
}

describe('notes scope', () => {
  const partial = revision(1, 1, true, [33, 37])
  const newer = revision(2, 2, true, [34])
  const pending = revision(3, 3, false, [33])
  const olderComplete = revision(4, 0, true, [33, 34])

  it('chooses the newest accepted revision relevant to an explicit page scope', () => {
    expect(latestAcceptedRevisionForScope([pending, newer, partial], pages, [33])?.id).toBe(1)
    expect(latestAcceptedRevisionForScope([pending, newer, partial], pages, [34])?.id).toBe(2)
    expect(latestAcceptedRevisionForScope([pending, newer, partial], pages, [999])).toBeUndefined()
    expect(latestAcceptedRevisionForScope([pending, newer, partial], pages)?.id).toBe(2)
    expect(latestAcceptedRevisionForScope([pending, newer, partial, olderComplete], pages, [33, 34])?.id).toBe(4)
  })

  it('maps exact stored page identities without trimming the canonical document', () => {
    const bySlideNumber = { ...partial.document.blocks[0], page_id: 22 } as ContentBlock
    expect(blockIsInScope(bySlideNumber, pages, [33])).toBe(false)
    expect(sourcePagesInScope(pages, [33]).map((page) => page.number)).toEqual([22])
    expect(revisionCoveredPages(partial, pages).map((page) => page.id)).toEqual([33, 37])
    expect(missingPagesForRevision(partial, pages).map((page) => page.id)).toEqual([34])
    expect(partial.document.blocks).toHaveLength(2)
  })

  it('never confuses a database page ID with another slide number', () => {
    const collidingPages = [{ id:33, number:22 },{ id:44, number:33 }]
    expect(sourcePagesInScope(collidingPages,[33])).toEqual([{id:33,number:22}])
    expect(blockIsInScope({page_id:44},collidingPages,[33])).toBe(false)
    expect(blockIsInScope({page_id:33},collidingPages,[33])).toBe(true)
  })
})

describe('original notes fallback', () => {
  it('typesets source fractions, matrices, and derivatives without inserting source HTML', () => {
    const originalText = String.raw`Derivative: \[\frac{dy}{dx}=\begin{bmatrix}1&2\\3&4\end{bmatrix}\] <script>alert(1)</script>`
    const html = renderToStaticMarkup(<OriginalPageContent page={{ id: 238, number: 238, original_text: originalText }} />)
    expect(html).toContain('<mfrac>')
    expect(html).toContain('<mtable ')
    expect(html).not.toContain('<script>')
    expect(html).toContain('&lt;script&gt;')
  })
})
