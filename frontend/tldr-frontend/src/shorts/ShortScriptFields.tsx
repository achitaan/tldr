import type { LiveDefinition } from '../study/types'
import { readDefinition } from './scriptReview'

/** Plain fields for the words a student hears and sees, and the checks approval needs. Changing words clears their check. */
export function ShortScriptFields({ source, onChange }: { source: string; onChange: (source: string) => void }) {
  const definition = readDefinition(source)
  if (!definition) return <p className="field-error" role="alert">The full definition below is not valid, so its script cannot be shown.</p>
  const edit = (change: (next: LiveDefinition) => void) => {
    const next = structuredClone(definition)
    change(next)
    onChange(JSON.stringify(next, null, 2))
  }
  return <fieldset className="short-script"><legend>Script</legend>
    <label>Title<input value={definition.title} onChange={(event) => edit((next) => { next.title = event.target.value })} /></label>
    {definition.scenes.map((scene, sceneIndex) => <div className="short-script-scene" key={scene.id}>
      {scene.model.kind === 'text_card' && <label>On screen<textarea rows={2} maxLength={400} value={String((scene.model.inputs as { text?: unknown }).text ?? '')} onChange={(event) => edit((next) => { Object.assign(next.scenes[sceneIndex].model.inputs, { text: event.target.value }) })} /></label>}
      {definition.segments.map((segment, index) => segment.scene_id === scene.id && <div className="short-script-check" key={segment.id}>
        <label>Narration<textarea rows={3} value={segment.text} onChange={(event) => edit((next) => { next.segments[index].text = event.target.value.replace(/\n/g, ' '); next.segments[index].review = 'pending' })} /></label>
        <label className="check-row"><input type="checkbox" checked={segment.review === 'accepted'} onChange={(event) => edit((next) => { next.segments[index].review = event.target.checked ? 'accepted' : 'pending' })} /> I checked this narration</label>
      </div>)}
    </div>)}
    {definition.plan.claims.length > 0 && <div className="short-script-scene" role="group" aria-label="Claims to check">
      <strong>Check each claim against your source</strong>
      {definition.plan.claims.map((claim, index) => <label className="check-row" key={claim.id}><input type="checkbox" disabled={claim.kind === 'unresolved'} checked={claim.review === 'accepted'} onChange={(event) => edit((next) => { next.plan.claims[index].review = event.target.checked ? 'accepted' : 'pending' })} /><span>{claim.text}{claim.kind === 'unresolved' && ' (unresolved: correct or remove it in the full definition first)'}</span></label>)}
    </div>}
  </fieldset>
}
