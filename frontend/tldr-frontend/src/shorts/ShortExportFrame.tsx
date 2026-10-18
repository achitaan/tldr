import { useEffect, useState } from 'react'
import { flushSync } from 'react-dom'
import { ShortComposition, type PortraitManifest } from './ShortComposition'
import type { LiveDefinition } from '../study/types'
import { evaluate } from '../study/model'

type Frame = { definition: LiveDefinition; manifest: PortraitManifest; time: number }
declare global { interface Window { tldrRenderShort?: (payload: Partial<Frame> & { time: number }) => Promise<unknown> } }

export function ShortExportFrame() {
  const [frame, setFrame] = useState<Frame>()
  useEffect(() => {
    let saved: Frame | undefined
    window.tldrRenderShort = async payload => {
      if (!saved && (!payload.definition || !payload.manifest)) throw new Error('First portrait frame requires definition and manifest.')
      saved = { ...saved, ...payload } as Frame
      const next = saved
      flushSync(() => setFrame(next))
      await document.fonts.ready
      const video = document.querySelector('video')!
      const waitFor = (ready: () => boolean, label: string) => new Promise<void>((resolve, reject) => {
        const started = performance.now()
        const poll = () => {
          if (video.error) { reject(new Error(`Background video failed: ${video.error.code}`)); return }
          if (ready()) { resolve(); return }
          if (performance.now() - started > 20000) { reject(new Error(label)); return }
          requestAnimationFrame(poll)
        }
        poll()
      })
      await waitFor(() => video.readyState >= 1, 'Background metadata could not load.')
      video.pause()
      const target = (next.manifest.background.offset_seconds + next.time) % next.manifest.background.duration_seconds
      if (Math.abs(video.currentTime - target) > .00001) video.currentTime = target
      // loadeddata fires only for the first frame. Loop-boundary seeks need a
      // ready-state check, otherwise capture waits forever for a second event.
      await waitFor(() => !video.seeking && video.readyState >= 2, 'Background frame could not decode.')
      await new Promise<void>(resolve => requestAnimationFrame(() => resolve()))
      return { state: evaluate(next.definition, next.manifest, next.time), background_time: video.currentTime }
    }
    return () => { delete window.tldrRenderShort }
  }, [])
  return <main className="short-export-root">{frame ? <ShortComposition {...frame} /> : <p>Preparing portrait frame…</p>}</main>
}
