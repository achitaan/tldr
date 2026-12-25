import { useEffect, useRef, useState } from 'react'
import { ReelStage } from './ReelStage'
import { adjacentFeedIndex } from './state'

const clips = [
  { file: 'ghosted', title: 'CPU got left on read', summary: 'In this example the CPU waits for memory to signal valid data before reading 42.' },
  { file: 'delivery', title: 'Bro ate the address', summary: 'The address specifies where to read. The data bus carries the value back.' },
  { file: 'binary', title: '42 in binary looks cursed', summary: 'In 00101010 the set bits represent 32, 8 and 2. Together they make 42.' },
]

export function SampleReels({ active }: { active: boolean }) {
  const [index, setIndex] = useState(0)
  const [muted, setMuted] = useState(true)
  const [playing, setPlaying] = useState(false)
  const [paused, setPaused] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  const video = useRef<HTMLVideoElement>(null)
  const clip = clips[index]
  const move = (direction: -1 | 1) => setIndex(current => adjacentFeedIndex(clips.length, current, direction))
  useEffect(() => {
    const player = video.current
    if (!player || !active) return
    if (!paused) void player.play().catch(() => setPlaying(false))
    return () => player.pause()
  }, [active, index, paused])

  return <div className="shorts-feed sample-reels">
    <ReelStage enabled={active} title={clip.title} onMove={move}>
      <video ref={video} src={active ? `/sample/reels/${clip.file}.mp4` : undefined}
        muted={muted} playsInline loop aria-label={clip.summary}
        onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} />
    </ReelStage>
    <div className="shorts-controls">
      <button type="button" onClick={() => move(-1)} aria-label="Previous short">↑</button>
      <button type="button" className="shorts-play" onClick={() => {
        setPaused(playing)
        if (!playing && !paused) void video.current?.play().catch(() => setPlaying(false))
      }}>{playing ? 'Pause' : 'Play'}</button>
      <button type="button" aria-pressed={!muted} onClick={() => setMuted(!muted)}>Sound {muted ? 'off' : 'on'}</button>
      <button type="button" onClick={() => move(1)} aria-label="Next short">↓</button>
    </div>
    <div aria-live="polite"><strong>{clip.title}</strong> · Sample {index + 1} of {clips.length}</div>
  </div>
}
