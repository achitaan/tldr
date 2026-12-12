import { describe, expect, it } from 'vitest'
import { downloadUrl } from './jobMedia'

describe('downloadUrl', () => {
  it('offers finished live and short exports only', () => {
    expect(downloadUrl({ kind: 'live_export', status: 'complete', result: { video_url: '/media/live_exports/1/a.mp4' } })).toBe('/media/live_exports/1/a.mp4')
    expect(downloadUrl({ kind: 'short_export', status: 'complete', result: { video_url: '/media/short_exports/2/b/b.mp4' } })).toBe('/media/short_exports/2/b/b.mp4')
  })
  it('rejects unfinished jobs, other kinds, foreign prefixes and traversal', () => {
    expect(downloadUrl({ kind: 'short_export', status: 'running', result: { video_url: '/media/short_exports/x.mp4' } })).toBeUndefined()
    expect(downloadUrl({ kind: 'render', status: 'complete', result: { video_url: '/media/short_exports/x.mp4' } })).toBeUndefined()
    expect(downloadUrl({ kind: 'short_export', status: 'complete', result: { video_url: '/media/live_exports/x.mp4' } })).toBeUndefined()
    expect(downloadUrl({ kind: 'short_export', status: 'complete', result: { video_url: '/media/short_exports/../x.mp4' } })).toBeUndefined()
    expect(downloadUrl({ kind: 'short_export', status: 'complete' })).toBeUndefined()
  })
})
