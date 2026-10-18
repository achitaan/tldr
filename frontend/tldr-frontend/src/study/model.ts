import type { LiveDefinition, LiveManifest, LiveManifestSegment, LiveScene, QuadraticInputs, TimingInputs } from './types'

export type TimingEvaluation = TimingInputs & { inputs: TimingInputs; required_start_ps: number; required_end_ps: number; setup_margin_ps: number; hold_margin_ps: number; passes: boolean; units: 'ps' }
export type QuadraticEvaluation = QuadraticInputs & { inputs: QuadraticInputs; value: number; next_value: number; secant: number; derivative: number; units: 'dimensionless' }
export type VisualEvaluation = {
  time_seconds: number
  segment?: LiveManifestSegment
  scene?: LiveScene
  segment_progress: number
  transition_progress: number
  focus: string
  revealed: string[]
  hidden_objects: string[]
  timing?: TimingEvaluation
  quadratic?: QuadraticEvaluation
}

const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value))

export function segmentAt(manifest: LiveManifest, requestedTime: number): LiveManifestSegment | undefined {
  if (!manifest.segments.length) return undefined
  const time = clamp(Number.isFinite(requestedTime) ? requestedTime : 0, 0, manifest.duration_seconds)
  if (time === manifest.duration_seconds) return manifest.segments[manifest.segments.length - 1]
  return manifest.segments.find((segment) => time >= segment.start_seconds && time < segment.end_seconds)
    ?? [...manifest.segments].reverse().find((segment) => segment.start_seconds <= time)
    ?? manifest.segments[0]
}

function timingInputs(scene: LiveScene, overrides: Record<string, number>): TimingInputs | undefined {
  if (scene.model.kind !== 'timing_interval') return undefined
  const canonical = scene.model.inputs
  const keys: Array<keyof TimingInputs> = ['edge_ps', 'setup_ps', 'hold_ps', 'valid_from_ps', 'valid_until_ps']
  const unknown = Object.keys(overrides).find((key) => !keys.includes(key as keyof TimingInputs))
  if (unknown) throw new RangeError(`Unknown timing override: ${unknown}.`)
  const exactInteger = (key: keyof TimingInputs) => {
    const candidate = overrides[key]
    return candidate === undefined ? canonical[key] : candidate
  }
  const inputs = { edge_ps: exactInteger('edge_ps'), setup_ps: exactInteger('setup_ps'), hold_ps: exactInteger('hold_ps'), valid_from_ps: exactInteger('valid_from_ps'), valid_until_ps: exactInteger('valid_until_ps') }
  validateTimingInputs(inputs)
  return inputs
}

export function evaluateTiming(inputs: TimingInputs): TimingEvaluation {
  validateTimingInputs(inputs)
  const requiredStart = inputs.edge_ps - inputs.setup_ps
  const requiredEnd = inputs.edge_ps + inputs.hold_ps
  const setupMargin = requiredStart - inputs.valid_from_ps
  const holdMargin = inputs.valid_until_ps - requiredEnd
  return { ...inputs, inputs, required_start_ps: requiredStart, required_end_ps: requiredEnd, setup_margin_ps: setupMargin, hold_margin_ps: holdMargin, passes: setupMargin >= 0 && holdMargin >= 0, units: 'ps' }
}

function validateTimingInputs(inputs: TimingInputs): void {
  for (const [key, value] of Object.entries(inputs)) {
    if (!Number.isFinite(value) || !Number.isInteger(value) || value < 0 || value > 1_000_000_000) throw new RangeError(`${key} must be an integer from 0 to 1000000000 picoseconds.`)
  }
  if (inputs.edge_ps < inputs.setup_ps) throw new RangeError('edge_ps must be greater than or equal to setup_ps.')
  if (inputs.valid_until_ps < inputs.valid_from_ps) throw new RangeError('valid_until_ps must be greater than or equal to valid_from_ps.')
}

function quadraticInputs(scene: LiveScene, overrides: Record<string, number>): QuadraticInputs | undefined {
  if (scene.model.kind !== 'quadratic_derivative') return undefined
  const canonical = scene.model.inputs
  const keys: Array<keyof QuadraticInputs> = ['a', 'b', 'c', 'x', 'h']
  const unknown = Object.keys(overrides).find((key) => !keys.includes(key as keyof QuadraticInputs))
  if (unknown) throw new RangeError(`Unknown quadratic override: ${unknown}.`)
  const bounded = (key: keyof QuadraticInputs) => {
    const candidate = overrides[key]
    return candidate === undefined ? canonical[key] : candidate
  }
  const values = { a: bounded('a'), b: bounded('b'), c: bounded('c'), x: bounded('x'), h: bounded('h') }
  validateQuadraticInputs(values)
  return values
}

export function evaluateQuadratic(inputs: QuadraticInputs): QuadraticEvaluation {
  validateQuadraticInputs(inputs)
  const polynomial = (x: number) => inputs.a * x * x + inputs.b * x + inputs.c
  const value = polynomial(inputs.x)
  const nextValue = polynomial(inputs.x + inputs.h)
  return { ...inputs, inputs, value, next_value: nextValue, secant: 2 * inputs.a * inputs.x + inputs.a * inputs.h + inputs.b, derivative: 2 * inputs.a * inputs.x + inputs.b, units: 'dimensionless' }
}

function validateQuadraticInputs(inputs: QuadraticInputs): void {
  for (const [key, value] of Object.entries(inputs)) {
    if (!Number.isFinite(value) || value < -1000 || value > 1000) throw new RangeError(`${key} must be finite and between -1000 and 1000.`)
  }
  if (Math.abs(inputs.h) < 0.000001) throw new RangeError('The absolute value of h must be at least 0.000001.')
}

export function evaluate(definition: LiveDefinition, manifest: LiveManifest, requestedTime: number, overrides: Record<string, number> = {}, hiddenObjects: string[] = []): VisualEvaluation {
  const time = clamp(Number.isFinite(requestedTime) ? requestedTime : 0, 0, manifest.duration_seconds)
  const segment = segmentAt(manifest, time)
  if (!segment) return { time_seconds: time, segment_progress: 0, transition_progress: 1, focus: '', revealed: [], hidden_objects: hiddenObjects }
  const duration = Math.max(0, segment.end_seconds - segment.start_seconds)
  const elapsed = clamp(time - segment.start_seconds, 0, duration)
  const segmentProgress = duration === 0 ? 1 : elapsed / duration
  const transitionSeconds = Math.max(0, segment.visual.transition_seconds)
  const transitionProgress = transitionSeconds === 0 ? 1 : clamp(elapsed / transitionSeconds, 0, 1)
  const revealCount = Math.min(segment.visual.reveal.length, Math.floor(transitionProgress * segment.visual.reveal.length + Number.EPSILON))
  const scene = definition.scenes.find((entry) => entry.id === segment.scene_id)
  if (scene?.model.kind === 'text_card' && Object.keys(overrides).length) throw new RangeError('Text cards have no numerical overrides.')
  const timing = scene ? timingInputs(scene, overrides) : undefined
  const quadratic = scene ? quadraticInputs(scene, overrides) : undefined
  return {
    time_seconds: time,
    segment,
    scene,
    segment_progress: segmentProgress,
    transition_progress: transitionProgress,
    focus: segment.visual.focus,
    revealed: transitionProgress === 1 ? segment.visual.reveal : segment.visual.reveal.slice(0, revealCount),
    hidden_objects: hiddenObjects,
    ...(timing ? { timing: evaluateTiming(timing) } : {}),
    ...(quadratic ? { quadratic: evaluateQuadratic(quadratic) } : {}),
  }
}

export function stableTimeForSegment(segment: LiveManifestSegment): number {
  const lastTimeInside = segment.end_seconds > segment.start_seconds ? Math.max(segment.start_seconds, segment.end_seconds - 0.000001) : segment.end_seconds
  return clamp(segment.start_seconds + Math.max(0, segment.visual.transition_seconds), segment.start_seconds, lastTimeInside)
}

export function parseNanosecondsToPicoseconds(value: string): number {
  const match = value.trim().match(/^(\d+)(?:\.(\d{1,3}))?$/)
  if (!match) throw new RangeError('Use nanoseconds with at most three decimal places (exact picoseconds).')
  const whole = Number(match[1])
  const fraction = Number((match[2] ?? '').padEnd(3, '0'))
  const picoseconds = whole * 1000 + fraction
  if (!Number.isSafeInteger(picoseconds)) throw new RangeError('Timing value is too large.')
  return picoseconds
}

export function formatClock(seconds: number): string {
  const safe = Math.max(0, Number.isFinite(seconds) ? seconds : 0)
  return `${Math.floor(safe / 60)}:${Math.floor(safe % 60).toString().padStart(2, '0')}`
}
