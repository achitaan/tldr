import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import type { Job } from '../types'
import { shortsApi } from './api'
import type { ShortRevision, YouTubePreview, YouTubeStatus, YouTubeUpload } from './types'

type Props = {
  courseId: number
  active: boolean
  revision?: ShortRevision
  onClose: () => void
  onReview: (shortId: number) => void
  onJobCreated: (job: Job) => void
  onNotice: (message: string) => void
}

type Prepared = { revision: ShortRevision; preview: YouTubePreview }
const movieUrl = (revision: ShortRevision) => revision.manifest.export?.video_url ?? revision.video_url

export function YouTubePublisher({ courseId, active, revision, onClose, onReview, onJobCreated, onNotice }: Props) {
  const [status, setStatus] = useState<YouTubeStatus>()
  const [prepared, setPrepared] = useState<Prepared>()
  const [renderJob, setRenderJob] = useState<Job>()
  const [upload, setUpload] = useState<YouTubeUpload>()
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  // This is the user's requested visibility preference. The API keeps Private
  // as its fail-safe for other clients which omit an explicit privacy value.
  const [privacy, setPrivacy] = useState<'private' | 'unlisted' | 'public'>('unlisted')
  const [madeForKids, setMadeForKids] = useState(false)
  const [synthetic, setSynthetic] = useState(false)
  const [confirmed, setConfirmed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const panelRef = useRef<HTMLElement>(null)
  const operation = useRef(0)
  const connectionEpoch = useRef(0)
  const revisionId = revision?.id
  const renderJobId = renderJob?.id

  useEffect(() => {
    operation.current += 1
    setPrepared(undefined)
    setRenderJob(undefined)
    setConfirmed(false)
    setBusy(false)
    setError('')
    if (revisionId) {
      panelRef.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })
      panelRef.current?.focus({ preventScroll: true })
    }
    return () => { operation.current += 1 }
  }, [revisionId])

  useEffect(() => {
    if (!revisionId) return
    let cancelled = false
    const refresh = () => {
      const epoch = connectionEpoch.current
      void shortsApi.youtubeStatus().then(next => {
        if (!cancelled && epoch === connectionEpoch.current) setStatus(next)
      }).catch(nextError => { if (!cancelled) setError(nextError instanceof Error ? nextError.message : 'YouTube status unavailable.') })
    }
    refresh()
    // Refresh after returning from Google's separate account-connection tab.
    window.addEventListener('focus', refresh)
    const timer = window.setInterval(refresh, 5000)
    return () => { cancelled = true; window.clearInterval(timer); window.removeEventListener('focus', refresh) }
  }, [revisionId])

  useEffect(() => {
    if (prepared && (!status?.connected || status.channel?.id !== prepared.preview.channel.id)) {
      setPrepared(undefined)
      setConfirmed(false)
      setError('The connected channel changed. Prepare a new preview for that channel.')
    }
  }, [prepared, status])

  useEffect(() => {
    const controller = new AbortController()
    let saved: string | null = null
    try { saved = localStorage.getItem('tldr-youtube-upload:' + courseId) } catch { /* Session still works without local storage. */ }
    if (saved) void shortsApi.youtubeUploadStatus(saved, controller.signal).then(next => {
      if (!controller.signal.aborted) setUpload(next)
    }).catch(() => undefined)
    return () => controller.abort()
  }, [courseId])

  useEffect(() => {
    if (!upload || !['queued', 'running', 'uploading', 'reconciling'].includes(upload.status)) return
    const controller = new AbortController()
    const timer = window.setInterval(() => void shortsApi.youtubeUploadStatus(upload.id, controller.signal).then(next => {
      if (!controller.signal.aborted) setUpload(next)
    }).catch(() => undefined), 3000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [upload])

  useEffect(() => {
    if (!active || !revisionId) panelRef.current?.querySelector('video')?.pause()
  }, [active, revisionId])

  const acceptPreview = useCallback((next: Prepared) => {
    setPrepared(next)
    setTitle(next.preview.title)
    setDescription(next.preview.description)
    setPrivacy('unlisted')
    setMadeForKids(false)
    setSynthetic(false)
    setConfirmed(false)
  }, [])

  useEffect(() => {
    if (!renderJobId || !revisionId) return
    const token = operation.current
    const jobId = renderJobId
    let cancelled = false
    let timer: number | undefined
    const poll = async () => {
      try {
        const jobs = await api.jobs(courseId)
        if (cancelled || token !== operation.current) return
        const job = jobs.find(item => item.id === jobId)
        if (!job) throw new Error('Video preparation job unavailable. Check Activity, then prepare again.')
        if (job.status === 'complete') {
          const exactRevision = await shortsApi.revision(revisionId)
          const preview = await shortsApi.youtubePreview(revisionId)
          if (cancelled || token !== operation.current) return
          if (!movieUrl(exactRevision)) throw new Error('The prepared video is unavailable. Retry preparation from Activity.')
          acceptPreview({ revision: exactRevision, preview })
          setRenderJob(undefined)
          setBusy(false)
          return
        }
        if (['failed', 'cancelled', 'paused'].includes(job.status)) throw new Error(job.error || `Video preparation ${job.status}. Retry or cancel it in Activity.`)
        setRenderJob(current => current ? { ...current, progress: job.progress } : current)
        timer = window.setTimeout(poll, 2000)
      } catch (nextError) {
        if (!cancelled && token === operation.current) {
          setError(nextError instanceof Error ? nextError.message : 'Video preparation failed.')
          setRenderJob(undefined)
          setBusy(false)
        }
      }
    }
    void poll()
    return () => { cancelled = true; window.clearTimeout(timer) }
  }, [renderJobId, revisionId, courseId, acceptPreview])

  const prepare = async () => {
    if (!revision || !status?.connected || busy) return
    const token = ++operation.current
    setError('')
    setPrepared(undefined)
    setConfirmed(false)
    setBusy(true)
    try {
      if (revision.manifest.evidence?.reviewer_type !== 'human') throw new Error('Review this Short in the studio and compile that approved version before uploading.')
      const exactRevision = await shortsApi.revision(revision.id)
      if (token !== operation.current) return
      if (!movieUrl(exactRevision)) {
        const { job } = await shortsApi.exportRevision(revision.id)
        onJobCreated(job)
        if (token !== operation.current) return
        setRenderJob(job)
        return
      }
      const preview = await shortsApi.youtubePreview(revision.id)
      if (token !== operation.current) return
      acceptPreview({ revision: exactRevision, preview })
      setBusy(false)
    } catch (nextError) {
      if (token === operation.current) { setError(nextError instanceof Error ? nextError.message : 'YouTube preview unavailable.'); setBusy(false) }
    }
  }

  const connect = () => {
    const popup = window.open('', '_blank')
    if (popup) { popup.opener = null; popup.document.title = 'Connect YouTube'; popup.document.body.textContent = 'Opening Google sign-in…' }
    void shortsApi.youtubeConnect().then(({ authorization_url }) => {
      if (popup) popup.location.assign(authorization_url)
      else window.location.assign(authorization_url)
    }).catch(nextError => { popup?.close(); setError(nextError instanceof Error ? nextError.message : 'Could not connect YouTube.') })
  }

  const disconnect = async () => {
    connectionEpoch.current += 1
    operation.current += 1
    setPrepared(undefined)
    setConfirmed(false)
    setRenderJob(undefined)
    setBusy(false)
    try {
      await shortsApi.youtubeDisconnect()
      setStatus(current => current ? { ...current, connected: false, channel: null } : current)
      onNotice('YouTube disconnected.')
    } catch (nextError) { setError(nextError instanceof Error ? nextError.message : 'Could not disconnect YouTube.') }
  }

  const submit = async () => {
    if (!prepared || !confirmed || busy || !status?.connected || status.channel?.id !== prepared.preview.channel.id) return
    const token = operation.current
    setBusy(true)
    setError('')
    try {
      const result = await shortsApi.youtubeUpload({ preview_id: prepared.preview.preview_id, title, description, privacy, made_for_kids: madeForKids, contains_synthetic_media: synthetic, confirmed: true })
      onJobCreated(result.job)
      setUpload(result.upload)
      try { localStorage.setItem('tldr-youtube-upload:' + courseId, String(result.upload.id)) } catch { /* Upload remains visible this session. */ }
      if (token === operation.current) setConfirmed(false)
      onNotice('Your confirmed YouTube upload was added to Activity.')
    } catch (nextError) { if (token === operation.current) setError(nextError instanceof Error ? nextError.message : 'Upload could not start.') }
    finally { if (token === operation.current) setBusy(false) }
  }

  const reconcile = async (action: 'probe' | 'restart') => {
    if (!upload || (action === 'restart' && !window.confirm('Restart only after probing confirmed the previous upload session expired?'))) return
    const token = operation.current
    setBusy(true)
    try { const result = await shortsApi.reconcileYouTubeUpload(upload.id, action); setUpload(result.upload); if (result.job) onJobCreated(result.job) }
    catch (nextError) { if (token === operation.current) setError(nextError instanceof Error ? nextError.message : 'Upload status could not be reconciled.') }
    finally { if (token === operation.current) setBusy(false) }
  }

  const needsReview = revision?.manifest.evidence?.reviewer_type !== 'human'
  return <section ref={panelRef} className="youtube-panel youtube-publisher" hidden={!revision} tabIndex={-1} aria-label="Upload to YouTube">
    <header><div><h2>Upload to YouTube</h2><p>{revision?.title} · revision {revisionId}</p></div><button className="study-button" type="button" onClick={onClose}>Close upload</button></header>
    <p>Prepare the video here, review it, then upload to your channel. No manual download is needed.</p>
    {error && <p role="alert" className="field-error">{error}</p>}
    {status?.connected ? <><p>Connected channel: <strong>{status.channel?.title}</strong> · {status.channel?.id}</p><div className="study-actions"><button className="study-button" type="button" disabled={busy} onClick={() => void disconnect()}>Disconnect</button><button className="study-button" type="button" disabled={busy} onClick={connect}>Change account</button></div></> : <><p>{status?.setup_message || 'Checking YouTube connection…'}</p>{status?.configured ? <button className="study-button primary" type="button" onClick={connect}>Connect YouTube</button> : status && <details><summary>One-time Google setup</summary><ol><li>Create a Desktop OAuth client in a Google Cloud project with YouTube Data API v3 enabled.</li><li>Keep its client JSON outside this repository. Set <code>TLDR_YOUTUBE_OAUTH_CLIENT_FILE</code> to that file and restart TLDR.</li><li>Return here, choose Connect YouTube, and sign in to the account with your channel.</li></ol><p><a href="https://developers.google.com/youtube/v3/guides/auth/installed-apps" target="_blank" rel="noreferrer">Google’s setup instructions</a></p></details>}</>}
    {needsReview && revision && <div className="youtube-review-needed"><p>Publishing needs your review of this exact Short. Review it in the studio, then compile the approved version.</p><button className="study-button" type="button" onClick={() => onReview(revision.short_id)}>Review this Short</button></div>}
    {!prepared && <button className="study-button primary" type="button" disabled={!status?.connected || busy || needsReview} onClick={() => void prepare()}>{busy ? 'Preparing video…' : 'Prepare upload'}</button>}
    {renderJob && <p role="status">Preparing the portrait video · {Math.round(renderJob.progress)}%. You can keep studying; Activity has progress and cancellation. Nothing is uploaded yet.</p>}
    {prepared && <div className="youtube-confirm"><p>Uploading <strong>{prepared.revision.title}</strong> to <strong>{prepared.preview.channel.title}</strong></p><video controls preload="metadata" src={movieUrl(prepared.revision) ?? undefined} /><label>Title<input maxLength={100} value={title} onChange={event => { setTitle(event.target.value); setConfirmed(false) }} /></label><label>Description<textarea rows={4} maxLength={5000} value={description} onChange={event => { setDescription(event.target.value); setConfirmed(false) }} /></label><label>Visibility<select aria-label="Visibility" value={privacy} onChange={event => { setPrivacy(event.target.value as typeof privacy); setConfirmed(false) }}><option value="unlisted">Unlisted</option><option value="private">Private</option><option value="public">Public</option></select></label><p>{privacy === 'unlisted' ? 'Anyone with the link can watch and share it.' : privacy === 'public' ? 'Anyone can find and watch this video.' : 'Only you and people you choose can watch.'}</p><label><input type="checkbox" checked={madeForKids} onChange={event => { setMadeForKids(event.target.checked); setConfirmed(false) }} /> Made for kids</label><label><input type="checkbox" checked={synthetic} onChange={event => { setSynthetic(event.target.checked); setConfirmed(false) }} /> Contains synthetic media</label><details><summary>Exact video identity</summary><code>{prepared.preview.media_sha256}</code></details><label className="youtube-explicit"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} /> I reviewed this video, channel, title, description, audience, disclosure, and {privacy} visibility.</label><button className="study-button primary" type="button" disabled={!confirmed || !title.trim() || busy} onClick={() => void submit()}>{busy ? 'Queuing upload…' : `Upload ${privacy} to YouTube`}</button></div>}
    {upload && <div className="youtube-upload-status" role="status"><strong>{upload.title} · {upload.status}</strong><span>{Math.round(upload.progress)}%</span><span>{upload.privacy}</span>{upload.video_url && <a href={upload.video_url} target="_blank" rel="noreferrer">Open on YouTube</a>}{upload.error && <p>{upload.error}</p>}{upload.needs_reconciliation && <div className="study-actions"><button className="study-button" type="button" disabled={busy} onClick={() => void reconcile('probe')}>Probe YouTube</button><button className="study-button" type="button" disabled={busy} onClick={() => void reconcile('restart')}>Restart expired session</button></div>}</div>}
  </section>
}
