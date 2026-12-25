import { describe, expect, it } from 'vitest'
import type { Job } from '../types'
import { shortJobNote } from './jobNote'

const job = (id: number, status: Job['status'], extra: Partial<Job> = {}): Job => ({ id, course: 1, kind: 'short_compile', status, progress: 40, short_id: 7, ...extra })
const forShort = (item: Job) => item.short_id === 7

describe('shortJobNote', () => {
  it('reports why the newest build failed', () => {
    expect(shortJobNote([job(2, 'failed', { error: 'Too short.' }), job(1, 'complete')], forShort)).toEqual({ text: 'Too short.', failed: true })
  })
  it('lets a later success replace an earlier failure', () => {
    expect(shortJobNote([job(1, 'failed'), job(2, 'complete')], forShort)).toBeUndefined()
  })
  it('shows progress and ignores other Shorts', () => {
    expect(shortJobNote([job(3, 'failed', { short_id: 8 }), job(2, 'running')], forShort)).toEqual({ text: 'Building this Short: 40%', failed: false })
  })
})
