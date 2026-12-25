import type { StudyItem } from '../types'

export type ChecklistEntry = { text: string; done: boolean }
export type QuizAttempt = { answer: string; correct: boolean; at: string }

const DAY = 86_400_000
/** Days until the next review after each consecutive recalled answer. */
export const REVIEW_INTERVALS = [1, 3, 7, 14, 30, 60]
const MAX_ATTEMPTS = 50

export const quizOptions = (item: StudyItem): string[] => Array.isArray(item.data.options)
  ? [...new Set(item.data.options.filter((option): option is string => typeof option === 'string' && option.trim().length > 0))] : []

export const checklistEntries = (item: StudyItem): ChecklistEntry[] => Array.isArray(item.data.items)
  ? item.data.items.filter((entry): entry is ChecklistEntry => typeof entry === 'object' && entry !== null && typeof (entry as ChecklistEntry).text === 'string' && (entry as ChecklistEntry).text.trim().length > 0) : []

export const itemAnswer = (item: StudyItem) => typeof item.data.answer === 'string' ? item.data.answer : ''

export const quizAttempts = (item: StudyItem): QuizAttempt[] => Array.isArray(item.data.attempts)
  ? item.data.attempts.filter((entry): entry is QuizAttempt => typeof entry === 'object' && entry !== null && typeof (entry as QuizAttempt).correct === 'boolean') : []

export const recordAttempt = (item: StudyItem, answer: string, now: Date): StudyItem['data'] => ({
  ...item.data,
  attempts: [...quizAttempts(item), { answer, correct: answer === itemAnswer(item), at: now.toISOString() }].slice(-MAX_ATTEMPTS),
})

/** Turn edited lines into checklist entries, keeping the state of lines that did not change. */
export function checklistFromLines(text: string, previous: ChecklistEntry[]): ChecklistEntry[] {
  const remaining = [...previous]
  return text.split('\n').map((line) => line.trim()).filter(Boolean).map((line) => {
    const index = remaining.findIndex((entry) => entry.text === line)
    return { text: line, done: index >= 0 ? remaining.splice(index, 1)[0].done : false }
  })
}

const reviewStreak = (item: StudyItem) => typeof item.data.review_streak === 'number' && Number.isInteger(item.data.review_streak) && item.data.review_streak > 0 ? item.data.review_streak : 0

export function nextReview(item: StudyItem): number | undefined {
  const due = typeof item.data.review_due === 'string' ? Date.parse(item.data.review_due) : NaN
  return Number.isNaN(due) ? undefined : due
}

/** Cards never reviewed, or whose next review has arrived. A card marked complete is set aside. */
export function dueCards(items: StudyItem[], now: Date): StudyItem[] {
  return items.filter((item) => item.kind === 'flashcard' && !item.completed && itemAnswer(item).trim() && (nextReview(item) ?? 0) <= now.getTime())
    .sort((a, b) => (nextReview(a) ?? 0) - (nextReview(b) ?? 0))
}

export function recordReview(item: StudyItem, recalled: boolean, now: Date): StudyItem['data'] {
  const streak = recalled ? reviewStreak(item) + 1 : 0
  const wait = recalled ? REVIEW_INTERVALS[Math.min(streak, REVIEW_INTERVALS.length) - 1] * DAY : 0
  return { ...item.data, review_streak: streak, review_due: new Date(now.getTime() + wait).toISOString() }
}
