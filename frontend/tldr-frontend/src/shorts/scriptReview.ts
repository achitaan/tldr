import type { LiveDefinition } from '../study/types'

export function readDefinition(source: string): LiveDefinition | undefined {
  try {
    const value = JSON.parse(source) as LiveDefinition
    const valid = typeof value.title === 'string' && Array.isArray(value.scenes) && value.scenes.every((scene) => scene?.model?.inputs)
      && Array.isArray(value.segments) && value.segments.every((segment) => typeof segment?.text === 'string')
      && Array.isArray(value.plan?.claims) && value.plan.claims.every((claim) => typeof claim?.text === 'string')
    return valid ? value : undefined
  } catch { return undefined }
}

/** How many claims and narration parts still need a person's check before approval can succeed. */
export function uncheckedCount(source: string): number {
  const definition = readDefinition(source)
  return definition ? [...definition.plan.claims, ...definition.segments].filter((item) => item.review !== 'accepted').length : 0
}
