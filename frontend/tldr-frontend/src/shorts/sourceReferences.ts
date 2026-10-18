import type { Citation, Source } from '../types'
import type { ContentRevision } from '../study/types'
import type { ShortRevision } from './types'
import type { SceneReferences } from '../lib/sceneSources'

/** Resolve only exact, course-local immutable content/block identities. */
export function shortSourceReferences(short: ShortRevision, documents: ContentRevision[], sources: Source[]): SceneReferences {
  const citations: Citation[] = []
  const seen = new Set<string>()
  for (const ref of short.definition.content_refs) {
    const document = documents.find(item => item.id === ref.content_revision_id)
    const source = sources.find(item => Number(item.id) === document?.source)
    if (!document || !source) continue
    for (const block of document.document.blocks) {
      if (!ref.block_ids.includes(block.id)) continue
      const page = source.pages.find(item => Number(item.id) === Number(block.page_id))
      const region = block.region_id === undefined ? undefined : page?.regions.find(item => Number(item.id) === Number(block.region_id))
      if (!page || (block.region_id !== undefined && !region)) continue
      const key = `${source.id}:${page.id}:${region?.id ?? ''}`
      if (seen.has(key)) continue
      seen.add(key)
      citations.push({ source_id: source.id, source_title: source.title, page_id: page.id, page_number: page.number, ...(region ? { region_id: region.id } : {}), quote: '' })
    }
  }
  return { revisionId: short.id, sceneId: 'short-sources', title: short.title, citations }
}
