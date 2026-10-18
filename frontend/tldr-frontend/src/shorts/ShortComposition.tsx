import { useEffect, useRef, useState } from 'react'
import { evaluate } from '../study/model'
import { PortraitDiagram } from './PortraitDiagram'
import type { LiveDefinition, LiveManifest } from '../study/types'
import '../study/study.css'
import './composition.css'

export type PortraitManifest = LiveManifest & {
  caption_phrases: Array<{ text: string; start_seconds: number; end_seconds: number }>
  background: { url: string; offset_seconds: number; duration_seconds: number; muted: true }
}

/** Shared production composition for the feed and fixed-time movie capture. */
export function ShortComposition({ definition, manifest, time, playing = false, captions = true }: {
  definition: LiveDefinition; manifest: PortraitManifest; time: number; playing?: boolean; captions?: boolean
}) {
  const background = useRef<HTMLVideoElement>(null)
  const [failed, setFailed] = useState(false)
  const state = evaluate(definition, manifest, time)
  const phrase = manifest.caption_phrases.find(item => time >= item.start_seconds && time < item.end_seconds)
  useEffect(() => { setFailed(false) }, [manifest.background.url])
  useEffect(() => {
    const video = background.current
    if (!video) return
    const target = (manifest.background.offset_seconds + time) % manifest.background.duration_seconds
    if (video.readyState >= 1 && Math.abs(video.currentTime - target) > .15) video.currentTime = target
    if (playing) void video.play().catch(() => { /* Narration can continue while the user retries video. */ })
    else video.pause()
  }, [time, playing, manifest.background])
  return <div className="short-composition" aria-label={definition.title}>
    <section className="short-education">
      <span className="short-brand">TLDR · One useful idea</span>
      <h2>{definition.title}</h2>
      <PortraitDiagram state={state} />
      <p className="short-scene-title">{state.scene?.title}</p>
    </section>
    <div className="short-gameplay" aria-hidden="true">
      <video ref={background} src={manifest.background.url} muted playsInline loop preload="auto" onError={() => setFailed(true)} onLoadedMetadata={() => {
        if (background.current) background.current.currentTime = (manifest.background.offset_seconds + time) % manifest.background.duration_seconds
      }} />
      {failed && <span className="short-background-error">Background unavailable</span>}
    </div>
    {captions && <div className="short-caption" aria-hidden="true"><span>{phrase?.text ?? ''}</span></div>}
    <div className="short-footer">Source-linked course explanation</div>
  </div>
}
