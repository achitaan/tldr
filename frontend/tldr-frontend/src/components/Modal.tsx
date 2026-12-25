import { useEffect, useRef, type ReactNode } from 'react'

const focusable = 'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), summary, a[href]'

/** Shared dialog behaviour: Escape closes, Tab stays inside, and focus returns to the opener. */
export function Modal({ labelledBy, small = false, onClose, children }: { labelledBy: string; small?: boolean; onClose: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLElement>(null)
  // Captured during the first render, before an autoFocus field inside the dialog takes focus.
  const opener = useRef(document.activeElement)
  useEffect(() => {
    const previous = opener.current
    if (!dialog.current?.contains(document.activeElement)) dialog.current?.querySelector<HTMLElement>(focusable)?.focus()
    return () => { if (previous instanceof HTMLElement) previous.focus() }
  }, [])
  return <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
    <section ref={dialog} className={small ? 'modal small' : 'modal'} role="dialog" aria-modal="true" aria-labelledby={labelledBy} onKeyDown={(event) => {
      if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); onClose(); return }
      if (event.key !== 'Tab') return
      const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>(focusable) ?? []).filter((element) => element.getClientRects().length)
      const first = controls[0]
      const last = controls[controls.length - 1]
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
    }}>{children}</section>
  </div>
}
