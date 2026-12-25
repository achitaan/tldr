import { splitMath } from './math'

/** Format source paragraphs without splitting a recognized multiline formula. */
export function readingBlocks(text: string): string[] {
  const blocks: string[] = []
  let current = ''
  for (const part of splitMath(text.replace(/\r\n/g, '\n'))) {
    if (part.kind === 'math') {
      current += part.raw
      continue
    }
    const paragraphs = part.raw.split(/\n[\t ]*\n(?:[\t ]*\n)*/)
    current += paragraphs[0]
    for (const paragraph of paragraphs.slice(1)) {
      if (current.trim()) blocks.push(current.trim())
      current = paragraph
    }
  }
  if (current.trim()) blocks.push(current.trim())
  return blocks
}

/** A short name for a page: its Markdown heading, or a first line that reads like a title. */
export function pageHeading(text: string): string | undefined {
  const markdown = text.match(/^\s*#{1,6}\s+([^\n#]+)/m)?.[1].trim().replace(/[*_`]/g, '')
  if (markdown) return markdown
  const first = text.split(/\r?\n/).map((line) => line.trim()).find(Boolean)
  return first && first.length <= 70 && /\p{L}{2}/u.test(first) && !/[.,;:]$/.test(first) ? first : undefined
}
