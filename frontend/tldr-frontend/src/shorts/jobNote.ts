import type { Job } from '../types'

const working: Partial<Record<Job['kind'], string>> = {
  short_propose: 'Planning topics',
  short_compile: 'Building this Short',
  short_export: 'Preparing the download',
}

/** What the studio should say about the newest matching job, or nothing once it has finished. */
export function shortJobNote(jobs: Job[], matches: (job: Job) => boolean): { text: string; failed: boolean } | undefined {
  const latest = jobs.filter(matches).sort((a, b) => Number(b.id) - Number(a.id))[0]
  if (!latest) return undefined
  if (latest.status === 'failed') return { text: latest.error || 'That did not finish. Try again.', failed: true }
  if (latest.status !== 'queued' && latest.status !== 'running') return undefined
  const label = working[latest.kind] ?? 'Working'
  return { text: latest.status === 'queued' ? `${label}: waiting to start.` : `${label}: ${latest.progress}%`, failed: false }
}
