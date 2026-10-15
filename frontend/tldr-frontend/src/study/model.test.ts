import { describe, expect, it } from 'vitest'
import { evaluate, evaluateQuadratic, evaluateTiming, parseNanosecondsToPicoseconds, segmentAt, stableTimeForSegment } from './model'
import type { LiveDefinition, LiveManifest } from './types'
import fixtureDocument from '../../../../docs/model-fixtures.json'

const definition: LiveDefinition = {
  version: 1, title: 'Exact timing', purpose: 'short_example', style_version: 1, content_refs: [],
  plan: { version: 2, goal: 'Compare intervals', prerequisites: [], glossary: [], claims: [] },
  scenes: [{ id: 'timing', title: 'Timing', model: { kind: 'timing_interval', version: 1, inputs: { edge_ps: 100, setup_ps: 20, hold_ps: 30, valid_from_ps: 80, valid_until_ps: 130 } }, assumptions: [], object_ids: ['window', 'edge'], equation_ids: [] }],
  segments: [{ id: 's1', scene_id: 'timing', text: 'Bounds', claim_ids: [], equation_ids: [], visual: { focus: 'window', reveal: ['window', 'edge'], transition_seconds: 2 }, pronunciations: [], review: 'accepted' }],
  practice: [], bindings: [],
}
const manifest: LiveManifest = {
  version: 1, definition_hash: 'hash', duration_seconds: 4, audio_url: '', captions_url: '', transcript_url: '', asset_hashes: {}, alignment: {}, review: {}, practice: [],
  segments: [{ id: 's1', scene_id: 'timing', start_seconds: 0, end_seconds: 4, text: 'Bounds', visual: { focus: 'window', reveal: ['window', 'edge'], transition_seconds: 2 } }],
}

describe('live visual model', () => {
  it.each(fixtureDocument.cases)('matches shared backend fixture: $name', (fixture) => {
    const run = () => fixture.kind === 'timing_interval'
      ? evaluateTiming(fixture.inputs as Parameters<typeof evaluateTiming>[0])
      : evaluateQuadratic(fixture.inputs as Parameters<typeof evaluateQuadratic>[0])
    if ('invalid' in fixture && fixture.invalid) {
      expect(run).toThrow()
      return
    }
    expect(run()).toMatchObject(fixture.expected ?? {})
  })

  it('uses exact inclusive timing margins', () => {
    // Required interval is [100-20, 100+30] = [80, 130]. Equality must pass.
    expect(evaluateTiming({ edge_ps: 100, setup_ps: 20, hold_ps: 30, valid_from_ps: 80, valid_until_ps: 130 })).toMatchObject({ setup_margin_ps: 0, hold_margin_ps: 0, passes: true })
    expect(evaluateTiming({ edge_ps: 100, setup_ps: 20, hold_ps: 30, valid_from_ps: 81, valid_until_ps: 130 }).passes).toBe(false)
  })

  it('computes analytical and finite-difference slopes independently', () => {
    // f(x)=2x²+3x+1 at x=4 has f'(x)=4x+3=19; h=0.5 gives secant 20.
    expect(evaluateQuadratic({ a: 2, b: 3, c: 1, x: 4, h: 0.5 })).toMatchObject({ value: 45, next_value: 55, derivative: 19, secant: 20, units: 'dimensionless' })
  })

  it('uses half-open segments and maps final duration to the final state', () => {
    const split = { ...manifest, segments: [{ ...manifest.segments[0], end_seconds: 2 }, { ...manifest.segments[0], id: 's2', start_seconds: 2, end_seconds: 4 }] }
    expect(segmentAt(split, 2)?.id).toBe('s2')
    expect(segmentAt(split, 4)?.id).toBe('s2')
  })

  it('derives reveals solely from time and accepts exact integer exploration overrides', () => {
    const midway = evaluate(definition, manifest, 1, { edge_ps: 102 })
    expect(midway.revealed).toEqual(['window'])
    expect(midway.timing?.edge_ps).toBe(102)
    expect(evaluate(definition, manifest, 2).revealed).toEqual(['window', 'edge'])
  })

  it('rejects fractional and out-of-bound model inputs instead of normalizing them', () => {
    expect(() => evaluate(definition, manifest, 1, { edge_ps: 101.6 })).toThrow(/integer/)
    expect(() => evaluateTiming({ edge_ps: 1_000_000_001, setup_ps: 0, hold_ps: 0, valid_from_ps: 0, valid_until_ps: 0 })).toThrow(/0 to 1000000000/)
    expect(() => evaluateQuadratic({ a: 1001, b: 0, c: 0, x: 0, h: 1 })).toThrow(/between -1000 and 1000/)
    expect(() => evaluateQuadratic({ a: 1, b: 0, c: 0, x: 0, h: 0.0000001 })).toThrow(/at least/)
    expect(() => evaluate({ ...definition, scenes: [{ ...definition.scenes[0], model: { kind: 'quadratic_derivative', version: 1, inputs: { a: 1, b: 0, c: 0, x: 0, h: 1 } } }] }, manifest, 1, { a: Number.NaN })).toThrow(/finite/)
    expect(() => evaluate(definition, manifest, 1, { arbitrary: 4 })).toThrow(/Unknown timing override/)
  })

  it('restores the canonical model when exploration overrides are discarded', () => {
    expect(evaluate(definition, manifest, 2, { edge_ps: 110 }).timing?.edge_ps).toBe(110)
    expect(evaluate(definition, manifest, 2).timing?.edge_ps).toBe(100)
  })

  it('parses displayed nanoseconds as exact integer picoseconds', () => {
    expect(parseNanosecondsToPicoseconds('8.001')).toBe(8001)
    expect(parseNanosecondsToPicoseconds('0.125')).toBe(125)
    expect(() => parseNanosecondsToPicoseconds('8.0001')).toThrow(/three decimal/)
  })

  it('keeps exploration inside a half-open segment when a historical transition reaches its end', () => {
    expect(stableTimeForSegment({ ...manifest.segments[0], end_seconds: 2, visual: { ...manifest.segments[0].visual, transition_seconds: 2 } })).toBeLessThan(2)
  })
})
