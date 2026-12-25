import { useId, useState } from 'react'
import { api } from '../lib/api'
import { Modal } from './Modal'
import type { Course, Source } from '../types'

export type AddSourceMode = 'file' | 'text' | 'web'

const MAX_BYTES = 20 * 1024 * 1024
const modes: { mode: AddSourceMode; label: string }[] = [
  { mode: 'file', label: 'Upload files' },
  { mode: 'text', label: 'Paste text' },
  { mode: 'web', label: 'Import webpage' },
]

export function AddSource({ initialMode = 'file', courseId, demo, onClose, onAdded, onNotice }: {
  initialMode?: AddSourceMode
  courseId: Course['id']
  demo: boolean
  onClose: () => void
  /** Called with at least one new source. */
  onAdded: (sources: Source[]) => void
  onNotice: (message: string) => void
}) {
  const headingId = useId()
  const [mode, setMode] = useState(initialMode)
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const [url, setUrl] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const tooLarge = files.filter((file) => file.size > MAX_BYTES)
  const valid = mode === 'file' ? files.length > 0 && !tooLarge.length : mode === 'web' ? url.trim().startsWith('https://') : Boolean(title.trim() && text.trim())

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!valid || busy || demo) return
    setBusy(true)
    setError('')
    const added: Source[] = []
    const failed: File[] = []
    let message = ''
    const attempt = async (create: () => Promise<Source>) => {
      try { added.push(await create()); return true }
      catch (nextError) { message = nextError instanceof Error ? nextError.message : 'The source could not be added.'; return false }
    }
    if (mode === 'file') for (const file of files) { if (!await attempt(() => api.uploadSource(courseId, file))) failed.push(file) }
    else if (mode === 'web') await attempt(() => api.createWebSource(courseId, url.trim(), title))
    else await attempt(() => api.createTextSource(courseId, title.trim(), text))
    setBusy(false)
    if (added.length) {
      onAdded(added)
      onNotice(added.length === 1 ? `Added ${added[0].title}. Its pages appear once it has been read.` : `Added ${added.length} sources. Their pages appear once they have been read.`)
    }
    if (!message) { onClose(); return }
    setFiles(failed)
    setError(failed.length ? `${failed.map((file) => file.name).join(', ')}: ${message}` : message)
  }

  return <Modal labelledBy={headingId} onClose={() => { if (!busy) onClose() }}>
    <header><h2 id={headingId}>Add a source</h2><button className="button compact" type="button" disabled={busy} onClick={onClose}>Close</button></header>
    <div className="source-mode-switch add-source-modes" role="group" aria-label="Source type">{modes.map((entry) => <button type="button" className={mode === entry.mode ? 'segmented active' : 'segmented'} aria-pressed={mode === entry.mode} disabled={busy} onClick={() => { setMode(entry.mode); setError('') }} key={entry.mode}>{entry.label}</button>)}</div>
    <form onSubmit={(event) => void submit(event)}>
      {mode === 'file' ? <label className="file-drop">Choose or drop PDFs, images, text or Markdown files
        <input type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.md" onChange={(event) => { setFiles(Array.from(event.target.files ?? [])); setError('') }} />
        <small>{files.length ? files.map((file) => `${file.name} (${Math.ceil(file.size / 1024)} KB)`).join(', ') : 'Up to 20 MB each. PDFs can have up to 100 pages.'}</small>
      </label> : mode === 'web' ? <>
        <label>Webpage address<input type="url" required maxLength={2048} placeholder="https://" value={url} onChange={(event) => setUrl(event.target.value)} /></label>
        <label>Title (optional)<input maxLength={240} value={title} onChange={(event) => setTitle(event.target.value)} /></label>
        <p className="inline-note">Imports the text of one public https page. Pictures and interactive parts are left out, so upload a PDF when the diagrams matter.</p>
      </> : <>
        <label>Title<input maxLength={240} value={title} onChange={(event) => setTitle(event.target.value)} /></label>
        <label>Text<textarea value={text} onChange={(event) => setText(event.target.value)} rows={10} /></label>
      </>}
      {tooLarge.length > 0 && <p className="field-error" role="alert">{tooLarge.map((file) => file.name).join(', ')} {tooLarge.length === 1 ? 'is' : 'are'} over 20 MB.</p>}
      {error && <p className="field-error" role="alert">{error}</p>}
      {demo && <p className="inline-note">This demo does not upload files. Open the local app to add your own sources.</p>}
      <div className="button-row end"><button className="button primary" type="submit" disabled={!valid || busy || demo}>{busy ? 'Adding' : files.length > 1 && mode === 'file' ? `Add ${files.length} sources` : 'Add source'}</button></div>
    </form>
  </Modal>
}
