import { useEffect, useState, type KeyboardEvent } from 'react'
import type { Source } from '../types'
import { scopeForModeChange, type ReadingScope } from '../lib/studyScope'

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
  const hasUnapplied = selection.mode !== 'document' && (start !== String(selection.start) || end !== String(selection.end) || (selection.mode === 'chapter' && label !== selection.label))
  const applyOnEnter = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault()
      apply()
    }
  }
  return <div className="source-scope-picker">
    <label>Source<select aria-label="Source" value={String(source?.id ?? '')} onChange={event => { const next = sources.find(item => String(item.id) === event.target.value); if (next) onSource(next.id) }}>{sources.length ? sources.map(item => <option key={item.id} value={String(item.id)}>{item.title}</option>) : <option value="">No sources</option>}</select></label>
    <label>Study selection<select aria-label="Study selection" value={selection.mode} onChange={event => onSelection(scopeForModeChange(selection, event.target.value as ReadingScope['mode'], source))}><option value="document">This document / lecture</option><option value="pages">Selected page or slides</option><option value="chapter">Chapter / page range</option></select></label>
    {selection.mode !== 'document' && <div className="source-page-range"><label>From page<input inputMode="numeric" value={start} onChange={event => setStart(event.target.value)} onKeyDown={applyOnEnter} /></label><label>To page<input inputMode="numeric" value={end} onChange={event => setEnd(event.target.value)} onKeyDown={applyOnEnter} /></label>{selection.mode === 'chapter' && <label>Chapter title<input maxLength={240} value={label} onChange={event => setLabel(event.target.value)} onKeyDown={applyOnEnter} /></label>}<button className={hasUnapplied ? 'study-button compact primary' : 'study-button compact'} type="button" onClick={apply}>Apply range</button>{hasUnapplied && <span className="scope-unapplied-hint" role="status">Apply range to update selection</span>}</div>}
    {error && <p className="field-error" role="alert">{error}</p>}
  </div>
}
