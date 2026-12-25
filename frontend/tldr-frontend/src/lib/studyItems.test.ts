import { describe, expect, it } from 'vitest'
import type { StudyItem } from '../types'
import { checklistFromLines, dueCards, nextReview, quizOptions, recordAttempt, recordReview } from './studyItems'

const now = new Date('2026-01-10T12:00:00Z')
const item = (data: StudyItem['data'], extra: Partial<StudyItem> = {}): StudyItem => ({ id: 1, course: 1, kind: 'flashcard', title: 'Q', data, completed: false, ...extra })

describe('study items', () => {
  it('lengthens the wait after each recalled answer and resets after a miss', () => {
    const first = item(recordReview(item({ answer: 'A' }), true, now))
    expect(nextReview(first)).toBe(Date.parse('2026-01-11T12:00:00Z'))
    const second = item(recordReview(first, true, now))
    expect(nextReview(second)).toBe(Date.parse('2026-01-13T12:00:00Z'))
    const missed = item(recordReview(second, false, now))
    expect(nextReview(missed)).toBe(now.getTime())
    expect(missed.data.answer).toBe('A')
  })

  it('reviews only unfinished cards that have an answer and are due', () => {
    const later = item({ answer: 'A', review_due: '2026-02-01T00:00:00Z' }, { id: 2 })
    const cards = [item({ answer: 'A' }), later, item({ answer: ' ' }, { id: 3 }), item({ answer: 'A' }, { id: 4, completed: true })]
    expect(dueCards(cards, now).map((card) => card.id)).toEqual([1])
  })

  it('ignores the blank options saved by earlier versions', () => {
    expect(quizOptions(item({ options: ['', '', ''] }, { kind: 'quiz' }))).toEqual([])
  })

  it('records quiz attempts without losing other data', () => {
    const data = recordAttempt(item({ options: ['A', 'B'], answer: 'B' }, { kind: 'quiz' }), 'A', now)
    expect(data).toMatchObject({ answer: 'B', attempts: [{ answer: 'A', correct: false }] })
  })

  it('keeps finished steps when a checklist is edited', () => {
    expect(checklistFromLines('Read\n\n Practise ', [{ text: 'Read', done: true }])).toEqual([{ text: 'Read', done: true }, { text: 'Practise', done: false }])
  })
})
