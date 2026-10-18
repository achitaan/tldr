import type { ContentBlock, ContentDocument, ContentRevision, SourcePageSummary } from './types'

export function sourcePagesInScope(pages: SourcePageSummary[] = [], pageIds?: number[]): SourcePageSummary[] {
  if (pageIds === undefined) return pages
  const requested = new Set(pageIds.map(String))
  return pages.filter((page) => requested.has(String(page.id)))
}

export function pageForBlock(block: Pick<ContentBlock, 'page_id'>, pages: SourcePageSummary[] = []): SourcePageSummary | undefined {
  return pages.find((page) => String(page.id) === String(block.page_id))
}

export function blockIsInScope(block: Pick<ContentBlock, 'page_id'>, pages: SourcePageSummary[] = [], pageIds?: number[]): boolean {
  if (pageIds === undefined) return true
  const page = pageForBlock(block, pages)
  return page ? sourcePagesInScope([page], pageIds).length > 0 : pageIds.some((id) => String(id) === String(block.page_id))
}

export function documentCoveredPages(document: ContentDocument, pages: SourcePageSummary[] = [], pageIds?: number[]): SourcePageSummary[] {
  const scopedPages = sourcePagesInScope(pages, pageIds)
  return scopedPages.filter((page) => document.blocks.some((block) => String(pageForBlock(block, pages)?.id) === String(page.id)))
}

export function revisionCoveredPages(revision: ContentRevision, pages: SourcePageSummary[] = [], pageIds?: number[]): SourcePageSummary[] {
  return documentCoveredPages(revision.document, pages, pageIds)
}

export function latestAcceptedRevisionForScope(revisions: ContentRevision[], pages: SourcePageSummary[] = [], pageIds?: number[]): ContentRevision | undefined {
  const accepted = revisions.filter((revision) => revision.accepted).sort((left, right) => right.number - left.number)
  if (pageIds === undefined) return accepted[0]
  const scopedPages = sourcePagesInScope(pages, pageIds)
  const fullyCovered = scopedPages.length ? accepted.find((revision) => documentCoveredPages(revision.document, pages, pageIds).length === scopedPages.length) : undefined
  return fullyCovered ?? accepted.find((revision) => revision.document.blocks.some((block) => blockIsInScope(block, pages, pageIds)))
}

export function missingPagesForRevision(revision: ContentRevision | undefined, pages: SourcePageSummary[] = [], pageIds?: number[]): SourcePageSummary[] {
  const scopedPages = sourcePagesInScope(pages, pageIds)
  if (!revision) return scopedPages
  const covered = new Set(revisionCoveredPages(revision, pages, pageIds).map((page) => String(page.id)))
  return scopedPages.filter((page) => !covered.has(String(page.id)))
}

export function missingPagesForDocument(document: ContentDocument | undefined, pages: SourcePageSummary[] = [], pageIds?: number[]): SourcePageSummary[] {
  const scopedPages = sourcePagesInScope(pages, pageIds)
  if (!document) return scopedPages
  const covered = new Set(documentCoveredPages(document, pages, pageIds).map((page) => String(page.id)))
  return scopedPages.filter((page) => !covered.has(String(page.id)))
}
