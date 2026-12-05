import type { Job } from '../types'

const DOWNLOAD_PREFIXES: Partial<Record<Job['kind'], string>> = {
  live_export: '/media/live_exports/',
  short_export: '/media/short_exports/',
}

/** The finished-MP4 URL for an export job, or undefined when there is nothing safe to download. */
export function downloadUrl(job: Pick<Job, 'kind' | 'status' | 'result'>): string | undefined {
  const prefix = DOWNLOAD_PREFIXES[job.kind]
  const url = job.result?.video_url
  return prefix && job.status === 'complete' && typeof url === 'string' && url.startsWith(prefix) && !url.includes('..') ? url : undefined
}
