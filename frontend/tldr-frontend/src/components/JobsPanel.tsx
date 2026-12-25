import { useEffect, useRef } from 'react'
import { IconAlertTriangle, IconCheck, IconClockPause, IconPlayerPlay, IconRefresh, IconX } from '../icons'
import { api } from '../lib/api'
import { downloadUrl } from '../lib/jobMedia'
import type { Job, Lesson, ServiceStatus, Source } from '../types'

const jobNames: Record<Job['kind'], string> = {
  ingest: 'Read source', chat: 'Answer question', lesson: 'Draft lesson', render: 'Render video',
  live_compile: 'Build live lesson', live_export: 'Export live lesson', live_generate: 'Draft live lesson',
  short_compile: 'Build Short', short_export: 'Export Short', short_propose: 'Plan Shorts', youtube_upload: 'Upload to YouTube',
}
const statusNames: Record<Job['status'], string> = { queued: 'Waiting', running: 'Working', complete: 'Done', failed: 'Failed', cancelled: 'Cancelled', paused: 'Paused' }

export function JobsPanel({ jobs, sources, lessons, status, demo, onClose, onJobsChange, onStatusChange, onNotice }: {
  jobs: Job[]
  sources: Source[]
  lessons: Lesson[]
  status?: ServiceStatus
  demo: boolean
  onClose: () => void
  onJobsChange: (jobs: Job[]) => void
  onStatusChange: (status: ServiceStatus) => void
  onNotice: (message: string) => void
}) {
  const closeRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    closeRef.current?.focus()
    return () => previousFocus?.focus()
  }, [])
  const update = (next: Job) => onJobsChange(jobs.map((job) => job.id === next.id ? next : job))
  const act = async (job: Job, action: 'cancel' | 'retry') => {
    if (demo) { onNotice('Demo jobs are static examples.'); return }
    try {
      update(action === 'cancel' ? await api.cancelJob(job.id) : await api.retryJob(job.id))
    } catch (error) {
      onNotice(error instanceof Error ? error.message : 'Job could not be updated.')
    }
  }
  const resume = async () => {
    if (demo) return
    try {
      await api.resumeService()
      onStatusChange(await api.status())
      onNotice('Generation resumed. Retry each paused job when ready.')
    } catch (error) {
      onNotice(error instanceof Error ? error.message : 'Generation could not be resumed.')
    }
  }

  const subject = (job: Job) => job.kind === 'ingest'
    ? sources.find((source) => String(source.id) === String(job.source_id))?.title
    : lessons.find((lesson) => String(lesson.id) === String(job.lesson))?.title
  const recent = [...jobs].sort((a, b) => (Date.parse(b.updated_at ?? '') || 0) - (Date.parse(a.updated_at ?? '') || 0))

  return (
    <div className="drawer-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <aside className="jobs-panel" role="dialog" aria-modal="true" aria-labelledby="activity-heading" onKeyDown={(event) => { if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); onClose() } }}>
        <header><div><span className="quiet-label">Background work</span><h2 id="activity-heading">Activity</h2></div><button ref={closeRef} className="icon-button" type="button" aria-label="Close activity" onClick={onClose}><IconX size={19} /></button></header>
        {status?.quota_paused && <div className="service-warning"><IconClockPause size={20} aria-hidden="true" /><div><strong>Generation is paused</strong><p>Review the configuration, then explicitly resume before retrying jobs.</p><button className="button compact" type="button" onClick={resume}>Resume generation</button></div></div>}
        {status && !status.generation_enabled && !demo && <div className="service-warning"><IconAlertTriangle size={20} aria-hidden="true" /><div><strong>AI is not set up</strong><p>{status.configuration_issues.join(' ') || 'Check the local service configuration.'}</p></div></div>}
        <div className="job-list">
          {jobs.length === 0 ? <p className="empty-copy">Nothing has run in this course yet.</p> : recent.map((job) => (
            <article className="job-row" key={job.id}>
              <div className={`job-icon ${job.status}`}>{job.status === 'complete' ? <IconCheck size={18} /> : job.status === 'failed' ? <IconAlertTriangle size={18} /> : <IconRefresh size={18} />}</div>
              <div><strong>{jobNames[job.kind] ?? job.kind}{subject(job) && `: ${subject(job)}`}</strong><span>{statusNames[job.status] ?? job.status}{job.status === 'running' ? `, ${Math.round(job.progress)}%` : ''}</span>{job.error && <small>{job.error}</small>}{downloadUrl(job) && <a href={downloadUrl(job)} download>Download MP4</a>}</div>
              <div className="job-actions">{(['queued', 'running'] as Job['status'][]).includes(job.status) && <button className="button compact" type="button" onClick={() => void act(job, 'cancel')}>Cancel</button>}{(['failed', 'paused'] as Job['status'][]).includes(job.status) && <button className="button compact" type="button" onClick={() => void act(job, 'retry')}><IconPlayerPlay size={15} aria-hidden="true" /> Retry</button>}</div>
            </article>
          ))}
        </div>
      </aside>
    </div>
  )
}
