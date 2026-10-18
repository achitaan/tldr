import { objectClass } from './diagramVisibility'
import type { VisualEvaluation } from './model'
import { useId } from 'react'
import { MathText } from '../components/MathText'

const WIDTH = 760
const HEIGHT = 420

export function StudyDiagram({ evaluation, label }: { evaluation: VisualEvaluation; label?: string }) {
  const diagramId = useId()
  const title = label ?? evaluation.scene?.title ?? 'Lesson visual'
  return (
    <svg className="study-diagram" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-labelledby={`${diagramId}-title ${diagramId}-description`}>
      <title id={`${diagramId}-title`}>{title}</title>
      <desc id={`${diagramId}-description`}>{evaluation.timing ? 'A timing interval comparing the required and valid windows.' : evaluation.quadratic ? 'A quadratic curve with a secant and analytical tangent.' : 'No guided visual is defined for this moment.'}</desc>
      <rect width={WIDTH} height={HEIGHT} rx="16" className="diagram-surface" />
      {evaluation.scene?.model.kind === 'text_card' ? <foreignObject data-object-id="card" className={objectClass(evaluation, 'card')} x="35" y="35" width="690" height="350"><div style={{ color: '#f3f1e9', fontSize: 26, lineHeight: 1.5, padding: 16 }}><p>{evaluation.scene.model.inputs.text}</p>{evaluation.scene.model.inputs.latex && <MathText text={`\\[${evaluation.scene.model.inputs.latex}\\]`} />}</div></foreignObject> : evaluation.timing ? <TimingDiagram evaluation={evaluation} /> : evaluation.quadratic ? <QuadraticDiagram evaluation={evaluation} /> : <EmptyDiagram />}
    </svg>
  )
}

function TimingDiagram({ evaluation }: { evaluation: VisualEvaluation }) {
  const timing = evaluation.timing!
  const canonical = evaluation.scene?.model.kind === 'timing_interval' ? evaluation.scene.model.inputs : timing
  const canonicalRequiredStart = canonical.edge_ps - canonical.setup_ps
  const canonicalRequiredEnd = canonical.edge_ps + canonical.hold_ps
  const canonicalLow = Math.min(canonical.valid_from_ps, canonicalRequiredStart, canonical.edge_ps)
  const canonicalHigh = Math.max(canonical.valid_until_ps, canonicalRequiredEnd, canonical.edge_ps, canonicalLow + 1)
  const padding = Math.max(1, Math.ceil((canonicalHigh - canonicalLow) * .12))
  const fixedLow = Math.max(0, canonicalLow - padding)
  const fixedHigh = canonicalHigh + padding
  const actualLow = Math.min(timing.valid_from_ps, timing.required_start_ps, timing.edge_ps)
  const actualHigh = Math.max(timing.valid_until_ps, timing.required_end_ps, timing.edge_ps)
  const low = Math.min(fixedLow, actualLow)
  const high = Math.max(fixedHigh, actualHigh)
  const expanded = low !== fixedLow || high !== fixedHigh
  const x = (value: number) => 92 + ((value - low) / (high - low)) * 576
  const requiredWidth = Math.max(2, x(timing.required_end_ps) - x(timing.required_start_ps))
  const validWidth = Math.max(2, x(timing.valid_until_ps) - x(timing.valid_from_ps))
  return (
    <g>
      <text x="72" y="70" className="diagram-heading">Timing interval</text>
      <g data-object-id="status" className={objectClass(evaluation, 'status')}><text x="688" y="69" textAnchor="end" className={timing.passes ? 'diagram-result pass' : 'diagram-result fail'}>{timing.passes ? 'PASS · margins non-negative' : 'CHECK · interval violation'}</text></g>
      <line x1="88" y1="322" x2="672" y2="322" className="diagram-axis" />
      <g data-object-id="window" className={objectClass(evaluation, 'window')}>
        <text x="88" y="126" className="diagram-label">Valid data window</text>
        <rect x={x(timing.valid_from_ps)} y="144" width={validWidth} height="62" rx="8" className="diagram-valid" />
        <text x={x(timing.valid_from_ps)} y="224" className="diagram-value">{formatNs(timing.valid_from_ps)}</text>
        <text x={x(timing.valid_until_ps)} y="224" textAnchor="end" className="diagram-value">{formatNs(timing.valid_until_ps)}</text>
        <text x="88" y="250" className="diagram-label">Required setup + hold</text>
        <rect x={x(timing.required_start_ps)} y="282" width={requiredWidth} height="28" rx="5" className="diagram-required" />
        <text x={x(timing.required_start_ps)} y="278" className="diagram-value">{formatNs(timing.required_start_ps)}</text>
        <text x={x(timing.required_end_ps)} y="278" textAnchor="end" className="diagram-value">{formatNs(timing.required_end_ps)}</text>
      </g>
      <g data-object-id="edge" className={objectClass(evaluation, 'edge')}>
        <line x1={x(timing.edge_ps)} x2={x(timing.edge_ps)} y1="112" y2="338" className="diagram-edge" />
        <text x={x(timing.edge_ps)} y="362" textAnchor="middle" className="diagram-value">edge {formatNs(timing.edge_ps)}</text>
      </g>
      <g data-object-id="margins" className={objectClass(evaluation, 'margins')}><text x="88" y="397" className="diagram-caption">Setup margin {formatNs(timing.setup_margin_ps)} · Hold margin {formatNs(timing.hold_margin_ps)}</text></g>
      {expanded && <text x="688" y="397" textAnchor="end" className="diagram-expanded">view expanded for exploration</text>}
    </g>
  )
}

function QuadraticDiagram({ evaluation }: { evaluation: VisualEvaluation }) {
  const model = evaluation.quadratic!
  const canonical = evaluation.scene?.model.kind === 'quadratic_derivative' ? evaluation.scene.model.inputs : model
  const fixedCenter = canonical.x
  const fixedSpan = Math.max(2, Math.abs(canonical.h) * 4)
  const fixedLowX = fixedCenter - fixedSpan
  const fixedHighX = fixedCenter + fixedSpan
  const lowX = Math.min(fixedLowX, model.x, model.x + model.h)
  const highX = Math.max(fixedHighX, model.x, model.x + model.h)
  const points = Array.from({ length: 81 }, (_, index) => lowX + (index / 80) * (highX - lowX))
  const values = points.map((x) => model.a * x * x + model.b * x + model.c)
  const canonicalPoints = Array.from({ length: 81 }, (_, index) => fixedLowX + (index / 80) * (fixedHighX - fixedLowX))
  const canonicalValues = canonicalPoints.map((x) => canonical.a * x * x + canonical.b * x + canonical.c)
  const canonicalMinY = Math.min(...canonicalValues)
  const canonicalMaxY = Math.max(...canonicalValues, canonicalMinY + 1)
  const yPadding = (canonicalMaxY - canonicalMinY) * .1
  const fixedMinY = canonicalMinY - yPadding
  const fixedMaxY = canonicalMaxY + yPadding
  const minY = Math.min(fixedMinY, ...values, model.value, model.next_value)
  const maxY = Math.max(fixedMaxY, ...values, model.value, model.next_value, minY + 1)
  const expanded = lowX !== fixedLowX || highX !== fixedHighX || minY !== fixedMinY || maxY !== fixedMaxY
  const sx = (x: number) => 84 + ((x - lowX) / (highX - lowX)) * 592
  const sy = (y: number) => 342 - ((y - minY) / (maxY - minY)) * 250
  const curve = points.map((x, index) => `${index ? 'L' : 'M'} ${sx(x).toFixed(2)} ${sy(values[index]).toFixed(2)}`).join(' ')
  const tangentY = (x: number) => model.value + model.derivative * (x - model.x)
  return (
    <g>
      <text x="72" y="70" className="diagram-heading">Quadratic derivative</text>
      <g data-object-id="status" className={objectClass(evaluation, 'status')}><text x="688" y="69" textAnchor="end" className="diagram-caption">f′({model.x}) = {formatNumber(model.derivative)}</text></g>
      <line x1="84" y1="342" x2="676" y2="342" className="diagram-axis" />
      <text x="84" y="365" className="diagram-value">x = {formatNumber(lowX)}</text>
      <text x="676" y="365" textAnchor="end" className="diagram-value">x = {formatNumber(highX)}</text>
      {minY <= 0 && maxY >= 0 && <line x1="84" y1={sy(0)} x2="676" y2={sy(0)} className="diagram-axis" />}
      <line x1={sx(model.x)} y1="110" x2={sx(model.x)} y2="342" className="diagram-axis" strokeDasharray="4 6" />
      <text x={sx(model.x)} y="101" textAnchor="middle" className="diagram-value">x = {formatNumber(model.x)}</text>
      <text x="84" y="92" className="diagram-value">f(x)</text>
      <path data-object-id="curve" d={curve} className={objectClass(evaluation, 'curve', 'diagram-curve')} />
      <g data-object-id="secant" className={objectClass(evaluation, 'secant')}><line x1={sx(model.x)} y1={sy(model.value)} x2={sx(model.x + model.h)} y2={sy(model.next_value)} className="diagram-secant" /><circle cx={sx(model.x)} cy={sy(model.value)} r="6" className="diagram-point" /><circle cx={sx(model.x + model.h)} cy={sy(model.next_value)} r="6" className="diagram-point secondary" /></g>
      <line data-object-id="tangent" x1={sx(lowX)} y1={sy(tangentY(lowX))} x2={sx(highX)} y2={sy(tangentY(highX))} className={objectClass(evaluation, 'tangent', 'diagram-tangent')} />
      <g data-object-id="margins" className={objectClass(evaluation, 'margins')}><text x="84" y="390" className="diagram-caption">Secant {formatNumber(model.secant)} · analytical derivative {formatNumber(model.derivative)} · h {formatNumber(model.h)}</text></g>
      {expanded && <text x="688" y="390" textAnchor="end" className="diagram-expanded">view expanded for exploration</text>}
    </g>
  )
}

function EmptyDiagram() {
  return <g><text x="380" y="202" textAnchor="middle" className="diagram-heading">No visual at this moment</text><text x="380" y="232" textAnchor="middle" className="diagram-caption">Choose a narrated segment with a supported model.</text></g>
}

function formatNumber(value: number): string {
  return Number.isInteger(value) ? value.toLocaleString() : Number(value.toPrecision(5)).toString()
}

function formatNs(picoseconds: number): string {
  const sign = picoseconds < 0 ? '-' : ''
  const absolute = Math.abs(picoseconds)
  const whole = Math.floor(absolute / 1000)
  const remainder = absolute % 1000
  const fractional = remainder ? `.${String(remainder).padStart(3, '0').replace(/0+$/, '')}` : ''
  return `${sign}${whole.toLocaleString()}${fractional} ns`
}
