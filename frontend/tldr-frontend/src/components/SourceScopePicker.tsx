import { useEffect, useState } from 'react'
import type { Source } from '../types'
import type { ReadingScope } from '../lib/studyScope'

type Props = { sources: Source[]; source?: Source; selection: ReadingScope; onSource: (id: Source['id']) => void; onSelection: (selection: ReadingScope) => void }

export function SourceScopePicker({ sources, source, selection, onSource, onSelection }: Props) {
  const [start, setStart] = useState(String(selection.start))
  const [end, setEnd] = useState(String(selection.end))
  const [label, setLabel] = useState(selection.label)
  const [error, setError] = useState('')
  useEffect(() => { setStart(String(selection.start)); setEnd(String(selection.end)); setLabel(selection.label); setError('') }, [source?.id, selection])
  const apply = () => {
    const first = Number(start), last = Number(end)
    if (!/^[1-9]\d*$/.test(start) || !/^[1-9]\d*$/.test(end) || !Number.isSafeInteger(first) || !Number.isSafeInteger(last) || first > last || last > Math.max(0, ...source?.pages.map(page => page.number) ?? [])) { setError('Choose an ordered page range within this document.'); return }
    setError('')
    onSelection({ ...selection, start: first, end: last, label })
  }
  return <div className="source-scope-picker">
    <label>Source<select aria-label="Source" value={String(source?.id ?? '')} onChange={event => { const next = sources.find(item => String(item.id) === event.target.value); if (next) onSource(next.id) }}>{sources.length ? sources.map(item => <option key={item.id} value={String(item.id)}>{item.title}</option>) : <option value="">No sources</option>}</select></label>
    <label>Study selection<select aria-label="Study selection" value={selection.mode} onChange={event => onSelection({ ...selection, mode: event.target.value as ReadingScope['mode'] })}><option value="document">This document / lecture</option><option value="pages">Selected page or slides</option><option value="chapter">Chapter / page range</option></select></label>
    {selection.mode !== 'document' && <div className="source-page-range"><label>From page<input inputMode="numeric" value={start} onChange={event => setStart(event.target.value)} /></label><label>To page<input inputMode="numeric" value={end} onChange={event => setEnd(event.target.value)} /></label>{selection.mode === 'chapter' && <label>Chapter title<input maxLength={240} value={label} onChange={event => setLabel(event.target.value)} /></label>}<button className="study-button compact" type="button" onClick={apply}>Apply range</button></div>}
    {error && <p className="field-error" role="alert">{error}</p>}
  </div>
}
