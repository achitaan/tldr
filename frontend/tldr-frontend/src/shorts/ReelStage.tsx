import { useEffect, useRef, type ReactNode } from 'react'

type Props = {
  children: ReactNode
  title: string
  enabled: boolean
  onMove: (direction: -1 | 1) => void
}

export function ReelStage({ children, title, enabled, onMove }: Props) {
  const stage = useRef<HTMLDivElement>(null)
  const start = useRef<{ x: number; y: number; id: number }>()
  const navigate = useRef(onMove)
  navigate.current = onMove
  useEffect(() => {
    const element = stage.current
    if (!element || !enabled) return
    let distance = 0
    let last = -Infinity
    let moved = false
    function wheel(event: WheelEvent) {
      if (event.ctrlKey || Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return
      event.preventDefault()
      if (event.timeStamp - last > 220) {
        distance = 0
        moved = false
      }
      last = event.timeStamp
      if (moved) return
      distance += event.deltaY * (event.deltaMode === 1 ? 18 : event.deltaMode === 2 ? 500 : 1)
      if (Math.abs(distance) >= 48) {
        moved = true
        navigate.current(distance > 0 ? 1 : -1)
      }
    }
    element.addEventListener('wheel', wheel, { passive: false })
    return () => element.removeEventListener('wheel', wheel)
  }, [enabled])

  return <div ref={stage} className="shorts-stage" role="region" aria-label={title} tabIndex={enabled ? 0 : -1}
    onKeyDown={event => {
      if (!enabled || event.altKey || event.ctrlKey || event.metaKey) return
      if (!['ArrowDown', 'ArrowUp', 'PageDown', 'PageUp'].includes(event.key)) return
      event.preventDefault()
      if (!event.repeat) onMove(event.key.endsWith('Down') ? 1 : -1)
    }}
    onPointerDown={event => {
      if (!enabled || !event.isPrimary || event.button !== 0) return
      start.current = { x: event.clientX, y: event.clientY, id: event.pointerId }
      event.currentTarget.setPointerCapture(event.pointerId)
    }}
    onPointerCancel={() => { start.current = undefined }}
    onPointerUp={event => {
      const origin = start.current
      if (!enabled || !origin || origin.id !== event.pointerId) return
      start.current = undefined
      const distance = origin.y - event.clientY
      if (Math.abs(distance) >= 48 && Math.abs(distance) > Math.abs(origin.x - event.clientX)) onMove(distance > 0 ? 1 : -1)
    }}
  >{children}</div>
}
