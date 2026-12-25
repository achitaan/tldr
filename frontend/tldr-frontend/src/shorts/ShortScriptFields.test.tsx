import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { ShortScriptFields } from './ShortScriptFields'
import { uncheckedCount } from './scriptReview'

const source = (claim = 'pending', segment = 'pending') => JSON.stringify({
  title: 'Glycolysis', plan: { claims: [{ id: 'c1', text: 'It yields 2 ATP.', kind: 'source_supported', review: claim }] },
  scenes: [{ id: 's1', model: { kind: 'text_card', inputs: { text: 'Net yield', latex: '' } } }],
  segments: [{ id: 'n1', scene_id: 's1', text: 'Two ATP remain.', review: segment }],
})

describe('Short script review', () => {
  it('counts what still needs checking', () => {
    expect(uncheckedCount(source())).toBe(2)
    expect(uncheckedCount(source('accepted', 'accepted'))).toBe(0)
  })
  it('shows the script, narration and claims without JSON', () => {
    const html = renderToStaticMarkup(<ShortScriptFields source={source()} onChange={() => undefined} />)
    for (const text of ['Glycolysis', 'Net yield', 'Two ATP remain.', 'It yields 2 ATP.']) expect(html).toContain(text)
  })
  it('explains an unreadable definition', () => {
    expect(renderToStaticMarkup(<ShortScriptFields source="{" onChange={() => undefined} />)).toContain('not valid')
  })
})
