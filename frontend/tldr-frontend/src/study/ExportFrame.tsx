import { useEffect, useState } from 'react'
import { flushSync } from 'react-dom'
import { evaluate } from './model'
import { StudyDiagram } from './StudyDiagram'
import type { LiveDefinition, LiveManifest } from './types'
import './study.css'

type RenderPayload = { definition?: LiveDefinition; manifest?: LiveManifest; time: number }
type RenderResult = { state: ReturnType<typeof evaluate> }

declare global {
  interface Window {
    tldrRender?: (payload: RenderPayload) => Promise<RenderResult>
  }
}

export function ExportFrame() {
  const [frame, setFrame] = useState<{ definition: LiveDefinition; manifest: LiveManifest; time: number }>()

  useEffect(() => {
    let definition: LiveDefinition | undefined
    let manifest: LiveManifest | undefined
    window.tldrRender = async (payload) => {
      definition = payload.definition ?? definition
      manifest = payload.manifest ?? manifest
      if (!definition || !manifest) throw new Error('The first render call must include definition and manifest.')
      const next = { definition, manifest, time: payload.time }
      flushSync(() => setFrame(next))
      await document.fonts.ready
      await new Promise<void>((resolve) => window.requestAnimationFrame(() => resolve()))
      return { state: evaluate(definition!, manifest!, payload.time) }
    }
    return () => { delete window.tldrRender }
  }, [])

  const state = frame ? evaluate(frame.definition, frame.manifest, frame.time) : undefined
  return <main className="export-frame" data-testid="export-stage">{state && frame ? <><StudyDiagram evaluation={state} /><div className="export-caption"><strong>{state.scene?.title ?? frame.definition.title}</strong><span>{state.segment?.text ?? ''}</span></div></> : <p>Awaiting deterministic frame data.</p>}</main>
}
