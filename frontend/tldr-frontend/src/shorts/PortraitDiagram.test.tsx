import { describe, expect, it } from 'vitest'
import { renderToStaticMarkup } from 'react-dom/server'
import { StudyDiagram } from '../study/StudyDiagram'
import { PortraitDiagram } from './PortraitDiagram'
import { evaluateTiming, type VisualEvaluation } from '../study/model'

const base: VisualEvaluation = { time_seconds: 0, segment_progress: 1, transition_progress: 1, focus: '', revealed: [], hidden_objects: [] }
describe('portrait explanations', () => {
  it('retains one-picosecond boundary failures in readable labels', () => {
    const timing = evaluateTiming({ edge_ps: 10000, setup_ps: 2000, hold_ps: 1000, valid_from_ps: 8001, valid_until_ps: 11000 })
    const markup = renderToStaticMarkup(<PortraitDiagram state={{ ...base, timing }} />)
    expect(markup).toContain('8.001 ns')
    expect(markup).toContain('-0.001 ns')
    expect(markup).toContain('FAIL')
  })
  it('renders a bounded card with safe source math', () => {
    const scene = { id: 'card', title: 'Card', model: { kind: 'text_card' as const, version: 1 as const, inputs: { text: 'The source equation', latex: 'x^2' } }, assumptions: [], object_ids: ['card'], equation_ids: [] }
    const markup = renderToStaticMarkup(<PortraitDiagram state={{ ...base, scene }} />)
    expect(markup).toContain('The source equation')
    expect(markup).toContain('katex')
    expect(markup).not.toContain('<script')
  })
  it('respects masked objects in both portrait and source card renderers', () => {
    const scene = { id: 'card', title: 'Card', model: { kind: 'text_card' as const, version: 1 as const, inputs: { text: 'Masked explanation', latex: '' } }, assumptions: [], object_ids: ['card'], equation_ids: [] }
    const state = { ...base, scene, hidden_objects: ['card'] }
    for (const markup of [renderToStaticMarkup(<PortraitDiagram state={state} />), renderToStaticMarkup(<StudyDiagram evaluation={state} />)]) {
      expect(markup).toMatch(/data-object-id="card" class="[^"\n]*diagram-reveal"/)
      expect(markup).not.toContain('diagram-reveal shown')
    }
    const timing = evaluateTiming({ edge_ps: 10000, setup_ps: 2000, hold_ps: 1000, valid_from_ps: 6000, valid_until_ps: 12000 })
    const masked = renderToStaticMarkup(<PortraitDiagram state={{ ...base, timing, hidden_objects: ['status','margins'] }} />)
    expect(masked).toContain('data-object-id="status" class="diagram-reveal"')
    expect(masked).toContain('data-object-id="margins" class="diagram-reveal"')
    expect(masked).toContain('data-object-id="window" class="diagram-reveal shown"')
  })

})
