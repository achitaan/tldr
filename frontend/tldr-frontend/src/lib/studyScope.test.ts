import { describe, expect, it } from 'vitest'
import { documentScope, lessonMatchesScope, resolveStudyScope, scopeForModeChange } from './studyScope'
import type { Lesson, Source } from '../types'
import type { ContentRevision } from '../study/types'

const source = { id: 10, title: 'Lecture 2', pages: [{ id: 21, number: 1 }, { id: 22, number: 2 }, { id: 23, number: 3 }] } as Source
const lesson = (value: Partial<Lesson>) => ({ id: 1, course: 1, title: 'Example', revisions: [], ...value }) as Lesson

describe('study material scope', () => {
  it('resolves document and named chapter to exact source/page identities', () => {
    expect(resolveStudyScope(source, documentScope)).toEqual({ source_id: 10, page_ids: [21,22,23], label: 'Lecture 2', kind: 'document' })
    expect(resolveStudyScope(source, { mode: 'chapter', start: 2, end: 3, label: 'Timing' })).toEqual({ source_id: 10, page_ids: [22,23], label: 'Timing', kind: 'chapter' })
    expect(resolveStudyScope(source, { mode: 'pages', start: 2, end: 2, label: '' })?.page_ids).toEqual([22])
  })
  it('rejects inverted, fractional, missing and out-of-range selections', () => {
    for (const [start,end] of [[3,2],[1.5,2],[1,4],[0,2]]) expect(resolveStudyScope(source, { mode:'pages', start,end,label:'' })).toBeUndefined()
    expect(resolveStudyScope(undefined, documentScope)).toBeUndefined()
  })
  it('keeps videos for separate chapters and sources isolated without rewriting legacy citations', () => {
    const scope = resolveStudyScope(source, { mode:'pages',start:2,end:2,label:'' })!
    expect(lessonMatchesScope(lesson({ study_scope:{source_id:10,page_ids:[22],label:'Part2',kind:'chapter'} }),scope)).toBe(true)
    expect(lessonMatchesScope(lesson({ study_scope:{source_id:10,page_ids:[21],label:'Part1',kind:'chapter'} }),scope)).toBe(false)
    expect(lessonMatchesScope(lesson({ study_scope:{source_id:11,page_ids:[22],label:'Foreign',kind:'document'} }),scope)).toBe(false)
    expect(lessonMatchesScope(lesson({ revisions:[{id:5,citations:[{source_id:10,page_id:22}]} as never] }),scope)).toBe(true)
  })
  it('resolves existing live examples through exact content revision/block bindings', () => {
    const scope = resolveStudyScope(source, { mode:'pages',start:2,end:2,label:'' })!
    const live = lesson({ revisions:[{id:5,citations:[],live_definition:{content_refs:[{content_revision_id:7,block_ids:['equation']}]} } as never] })
    const notes = [{id:7,source:10,document:{blocks:[{id:'equation',page_id:22},{id:'other',page_id:21}]}}] as ContentRevision[]
    expect(lessonMatchesScope(live,scope,notes)).toBe(true)
    expect(lessonMatchesScope(live,scope,[{...notes[0],source:11}])).toBe(false)
    expect(lessonMatchesScope(live,scope,[{...notes[0],document:{version:1,title:'Same revision',blocks:[{id:'other',page_id:22} as never]}}])).toBe(false)
  })

  it('keeps the whole document selected when switching to a page range', () => {
    expect(scopeForModeChange(documentScope, 'chapter', source)).toEqual({ mode: 'chapter', start: 1, end: 3, label: '' })
    expect(scopeForModeChange(documentScope, 'pages', source)).toMatchObject({ mode: 'pages', start: 1, end: 3 })
    const narrowed = { mode: 'chapter', start: 2, end: 3, label: 'Timing' } as const
    expect(scopeForModeChange(narrowed, 'pages', source)).toEqual({ ...narrowed, mode: 'pages' })
    expect(scopeForModeChange(narrowed, 'document', source)).toMatchObject({ mode: 'document' })
  })
})
