import type { VisualEvaluation } from '../study/model'
import { StudyDiagram } from '../study/StudyDiagram'
import { objectClass } from '../study/diagramVisibility'
import { MathText } from '../components/MathText'

const ns = (ps: number) => `${Number((ps / 1000).toFixed(3))} ns`

/** Portrait rows retain the exact evaluator's boundaries at readable sizes. */
export function PortraitDiagram({ state }: { state: VisualEvaluation }) {
  if (state.scene?.model.kind === 'text_card') return <div data-object-id="card" className={objectClass(state, 'card', 'portrait-text-card')}><p>{state.scene.model.inputs.text}</p>{state.scene.model.inputs.latex && <MathText text={`\\[${state.scene.model.inputs.latex}\\]`} />}</div>
  if (!state.timing) return <StudyDiagram evaluation={state} />
  const timing = state.timing
  const low = Math.max(0, Math.min(timing.valid_from_ps, timing.required_start_ps) - 1000)
  const high = Math.max(timing.valid_until_ps, timing.required_end_ps) + 1000
  const x = (value: number) => 32 + 416 * (value - low) / (high - low)
  return <svg className="study-diagram portrait-timing" viewBox="0 0 480 330" role="img" aria-label="Timing interval diagram">
    <rect width="480" height="330" rx="12" fill="#24313e" />
    <g data-object-id="status" className={objectClass(state, 'status')}><text x="24" y="36" fill={timing.passes ? '#91e1bc' : '#ffc09d'} fontSize="23" fontWeight="700">{timing.passes ? 'PASS · both margins ≥ 0' : 'FAIL · negative margin'}</text></g>
    <g data-object-id="window" className={objectClass(state, 'window')}><text x="24" y="75" fill="#eef5ff" fontSize="20">Data valid</text>
    <rect x={x(timing.valid_from_ps)} y="88" width={x(timing.valid_until_ps) - x(timing.valid_from_ps)} height="28" rx="4" fill="#526978" />
    <text x="24" y="143" fill="#d6e4ef" fontSize="19">{ns(timing.valid_from_ps)} → {ns(timing.valid_until_ps)}</text>
    <text x="24" y="180" fill="#eef5ff" fontSize="20">Required stability</text>
    <rect x={x(timing.required_start_ps)} y="193" width={Math.max(1, x(timing.required_end_ps) - x(timing.required_start_ps))} height="28" rx="4" fill="#5b9bff" />
    <text x="24" y="249" fill="#d6e4ef" fontSize="19">{ns(timing.required_start_ps)} → {ns(timing.required_end_ps)}</text></g>
    <g data-object-id="edge" className={objectClass(state, 'edge')}><line x1={x(timing.edge_ps)} x2={x(timing.edge_ps)} y1="52" y2="225" stroke="#f9d580" strokeWidth="3" strokeDasharray="5 4" />
    <text x="24" y="286" fill="#f9d580" fontSize="19">Sampling edge: {ns(timing.edge_ps)}</text></g>
    <g data-object-id="margins" className={objectClass(state, 'margins')}><text x="24" y="316" fill="#eef5ff" fontSize="18">Setup {ns(timing.setup_margin_ps)} · Hold {ns(timing.hold_margin_ps)}</text></g>
  </svg>
}
