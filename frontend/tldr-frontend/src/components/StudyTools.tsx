import { useId, useMemo, useState } from 'react'
import {
  IconBookmark,
  IconBrain,
  IconCheck,
  IconCircleCheck,
  IconHelpCircle,
  IconListCheck,
  IconPlus,
  IconRotate,
  IconTrash,
} from '../icons'
import { api } from '../lib/api'
import { checklistEntries, checklistFromLines, dueCards, itemAnswer, nextReview, quizAttempts, quizOptions, recordAttempt, recordReview } from '../lib/studyItems'
import { ConfirmDialog } from './ConfirmDialog'
import { MathText } from './MathText'
import { Modal } from './Modal'
import type { Course, StudyItem, StudyKind } from '../types'

type Props = {
  courseId: Course['id']
  items: StudyItem[]
  demo: boolean
  onItemsChange: (change: (items: StudyItem[]) => StudyItem[]) => void
  onNotice: (message: string) => void
}

type Draft = Pick<StudyItem, 'title' | 'data'> & { body: string }

const kinds: { kind: StudyKind; label: string; singular: string; icon: typeof IconBrain; hint: string }[] = [
  { kind: 'flashcard', label: 'Flashcards', singular: 'flashcard', icon: IconRotate, hint: 'Write a question and its answer, then review the cards that are due.' },
  { kind: 'quiz', label: 'Quizzes', singular: 'quiz question', icon: IconHelpCircle, hint: 'Write a question with a few choices and mark the right one.' },
  { kind: 'checklist', label: 'Checklists', singular: 'checklist', icon: IconListCheck, hint: 'List the steps or topics you want to work through.' },
  { kind: 'bookmark', label: 'Bookmarks', singular: 'bookmark', icon: IconBookmark, hint: 'Keep a note about something you want to come back to.' },
  { kind: 'confusion', label: 'Confusions', singular: 'confusion', icon: IconBrain, hint: 'Write down what does not make sense yet so you can ask about it.' },
]

export function StudyTools({ courseId, items, demo, onItemsChange, onNotice }: Props) {
  const [kind, setKind] = useState<StudyKind>('flashcard')
  const [form, setForm] = useState<{ item?: StudyItem }>()
  const [reviewing, setReviewing] = useState<StudyItem[]>()
  const [deleting, setDeleting] = useState<StudyItem>()
  const [busy, setBusy] = useState(false)
  const filtered = useMemo(() => items.filter((item) => item.kind === kind), [items, kind])
  const due = dueCards(items, new Date())
  const current = kinds.find((entry) => entry.kind === kind) ?? kinds[0]
  const replace = (next: StudyItem) => onItemsChange((entries) => entries.map((entry) => entry.id === next.id ? next : entry))

  const update = async (item: StudyItem, patch: Partial<StudyItem>) => {
    replace({ ...item, ...patch })
    if (demo) {
      onNotice('Demo study edits are local to this page and are not saved.')
      return true
    }
    try {
      replace(await api.updateStudyItem(item.id, patch))
      return true
    } catch (error) {
      replace(item)
      onNotice(error instanceof Error ? error.message : 'Study item could not be saved.')
      return false
    }
  }

  const remove = async (item: StudyItem) => {
    setBusy(true)
    try {
      if (!demo) await api.deleteStudyItem(item.id)
      onItemsChange((entries) => entries.filter((entry) => entry.id !== item.id))
      setDeleting(undefined)
      if (demo) onNotice('Removed from this demo view only.')
    } catch (error) {
      onNotice(error instanceof Error ? error.message : 'Study item could not be deleted.')
    } finally { setBusy(false) }
  }

  const save = async (draft: Draft) => {
    setBusy(true)
    try {
      if (form?.item) {
        if (await update(form.item, draft)) setForm(undefined)
        return
      }
      const item: Omit<StudyItem, 'id'> = { course: courseId, kind, completed: false, ...draft }
      const saved = demo ? { ...item, id: `demo-study-${Date.now()}` } : await api.createStudyItem(item)
      onItemsChange((entries) => [...entries, saved])
      setForm(undefined)
      if (demo) onNotice('Added to this demo view only.')
    } catch (error) {
      onNotice(error instanceof Error ? error.message : 'Study item could not be added.')
    } finally { setBusy(false) }
  }

  return (
    <section className="study-tools" aria-label="Study tools">
      <header className="workspace-header"><div><h1>Study tools</h1></div><div className="button-row">
        {kind === 'flashcard' && filtered.length > 0 && <button className="button" type="button" disabled={!due.length} onClick={() => setReviewing(due)}><IconRotate size={18} aria-hidden="true" /> {due.length ? `Review ${due.length} due` : 'Nothing due'}</button>}
        <button className="button primary" type="button" onClick={() => setForm({})}><IconPlus size={18} aria-hidden="true" /> New {current.singular}</button>
      </div></header>
      <nav className="study-kind-tabs" aria-label="Study item types">
        {kinds.map((entry) => {
          const Icon = entry.icon
          const count = items.filter((item) => item.kind === entry.kind).length
          return <button type="button" className={entry.kind === kind ? 'study-kind-tab active' : 'study-kind-tab'} aria-current={entry.kind === kind ? 'page' : undefined} onClick={() => setKind(entry.kind)} key={entry.kind}><Icon size={18} aria-hidden="true" /><span>{entry.label}</span><small>{count}</small></button>
        })}
      </nav>

      {filtered.length === 0 ? (
        <div className="empty-state compact"><IconCircleCheck size={31} aria-hidden="true" /><h2>No {current.label.toLowerCase()} yet</h2><p>{current.hint}</p><button className="button" type="button" onClick={() => setForm({})}><IconPlus size={18} aria-hidden="true" /> New {current.singular}</button></div>
      ) : (
        <div className="study-grid">
          {filtered.map((item) => <StudyCard item={item} onUpdate={(patch) => void update(item, patch)} onEdit={() => setForm({ item })} onDelete={() => setDeleting(item)} key={item.id} />)}
        </div>
      )}
      {form && <StudyItemForm kind={kind} singular={current.singular} item={form.item} busy={busy} onClose={() => setForm(undefined)} onSave={(draft) => void save(draft)} />}
      {reviewing && <ReviewSession cards={reviewing} onRate={(card, recalled) => void update(card, { data: recordReview(card, recalled, new Date()) })} onClose={() => setReviewing(undefined)} />}
      {deleting && <ConfirmDialog title={`Delete this ${current.singular}?`} message={`"${deleting.title}" will be removed from this course. This cannot be undone.`} confirmLabel="Delete" busy={busy} onCancel={() => setDeleting(undefined)} onConfirm={() => void remove(deleting)} />}
    </section>
  )
}

function StudyCard({ item, onUpdate, onEdit, onDelete }: { item: StudyItem; onUpdate: (patch: Partial<StudyItem>) => void; onEdit: () => void; onDelete: () => void }) {
  const answerId = useId()
  const [revealed, setRevealed] = useState(false)
  const [choice, setChoice] = useState<string>()
  const answer = itemAnswer(item)
  const options = quizOptions(item)
  const checklist = checklistEntries(item)
  const attempts = quizAttempts(item)
  const dueAt = nextReview(item)
  const done = checklist.filter((entry) => entry.done).length
  const status = item.completed ? 'Done'
    : item.kind === 'flashcard' ? dueAt === undefined ? 'Not reviewed' : dueAt <= Date.now() ? 'Due now' : `Next review ${new Date(dueAt).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}`
    : item.kind === 'checklist' && checklist.length ? `${done} of ${checklist.length} done`
    : item.kind === 'quiz' && attempts.length ? `${attempts.filter((entry) => entry.correct).length} of ${attempts.length} answers right` : ''

  return (
    <article className={`study-card ${item.completed ? 'completed' : ''}`}>
      <header><span className="study-status">{status}</span><div className="study-actions"><button className="icon-button" type="button" aria-label={item.completed ? `Mark ${item.title} not done` : `Mark ${item.title} done`} aria-pressed={item.completed} onClick={() => onUpdate({ completed: !item.completed })}><IconCheck size={17} /></button><button className="icon-button" type="button" aria-label={`Delete ${item.title}`} onClick={onDelete}><IconTrash size={17} /></button></div></header>
      <div className="study-card-main"><h2><MathText text={item.title} /></h2>{item.body && <p><MathText text={item.body} /></p>}{item.kind === 'flashcard' && <div id={answerId} className="flash-answer" hidden={!revealed}><MathText text={answer || 'No answer yet. Choose Edit to add one.'} /></div>}</div>
      {item.kind === 'quiz' && (options.length > 1 && options.includes(answer) ? <>
        <div className="quiz-options">{options.map((option) => <button type="button" className={choice === option ? (option === answer ? 'correct' : 'incorrect') : ''} aria-pressed={choice === option} onClick={() => { if (choice === option) return; setChoice(option); onUpdate({ data: recordAttempt(item, option, new Date()) }) }} key={option}><MathText text={option} /></button>)}</div>
        <p className="quiz-feedback" role="status">{choice === undefined ? '' : choice === answer ? 'Correct.' : 'Not quite. Try another choice.'}</p>
      </> : <p className="study-incomplete">This question has no answer choices yet. Choose Edit to add them.</p>)}
      {item.kind === 'checklist' && (checklist.length ? <div className="checklist">{checklist.map((entry, index) => <label key={`${entry.text}-${index}`}><input type="checkbox" checked={entry.done} onChange={() => onUpdate({ data: { ...item.data, items: checklist.map((candidate, candidateIndex) => candidateIndex === index ? { ...candidate, done: !candidate.done } : candidate) } })} /><MathText text={entry.text} /></label>)}</div> : <p className="study-incomplete">This checklist is empty. Choose Edit to add steps.</p>)}
      <footer>{item.kind === 'flashcard' && <button className="button compact" type="button" aria-expanded={revealed} aria-controls={answerId} onClick={() => setRevealed((value) => !value)}>{revealed ? 'Hide answer' : 'Show answer'}</button>}<button className="button compact" type="button" onClick={onEdit}>Edit</button></footer>
    </article>
  )
}

function StudyItemForm({ kind, singular, item, busy, onClose, onSave }: { kind: StudyKind; singular: string; item?: StudyItem; busy: boolean; onClose: () => void; onSave: (draft: Draft) => void }) {
  const headingId = useId()
  const [title, setTitle] = useState(item?.title ?? '')
  const [body, setBody] = useState(item?.body ?? '')
  const [answer, setAnswer] = useState(item ? itemAnswer(item) || item.body || '' : '')
  const savedOptions = item ? quizOptions(item) : []
  const [options, setOptions] = useState(() => [...savedOptions, '', '', ''].slice(0, Math.max(3, savedOptions.length)))
  const [correct, setCorrect] = useState(() => Math.max(0, savedOptions.indexOf(item ? itemAnswer(item) : '')))
  const [steps, setSteps] = useState(item ? checklistEntries(item).map((entry) => entry.text).join('\n') : '')
  const choices = options.map((option) => option.trim())
  const filled = choices.filter(Boolean)
  const problem = !title.trim() ? undefined
    : kind === 'flashcard' && !answer.trim() ? 'Add an answer.'
    : kind === 'checklist' && !steps.trim() ? 'Add at least one step.'
    : kind !== 'quiz' ? undefined
    : filled.length < 2 ? 'Add at least two choices.'
    : new Set(filled).size !== filled.length ? 'Each choice must be different.'
    : !choices[correct] ? 'Select the right choice.' : undefined

  const submit = () => {
    if (!title.trim() || problem || busy) return
    const data = item?.data ?? {}
    if (kind === 'flashcard') onSave({ title: title.trim(), body: '', data: { ...data, answer: answer.trim() } })
    else if (kind === 'quiz') onSave({ title: title.trim(), body: body.trim(), data: { ...data, options: filled, answer: choices[correct] } })
    else if (kind === 'checklist') onSave({ title: title.trim(), body: body.trim(), data: { ...data, items: checklistFromLines(steps, item ? checklistEntries(item) : []) } })
    else onSave({ title: title.trim(), body: body.trim(), data })
  }

  return <Modal small labelledBy={headingId} onClose={onClose}>
    <header><h2 id={headingId}>{item ? 'Edit' : 'New'} {singular}</h2></header>
    <form onSubmit={(event) => { event.preventDefault(); submit() }}>
      <label>{kind === 'flashcard' || kind === 'quiz' ? 'Question' : 'Title'}<input autoFocus maxLength={240} value={title} onChange={(event) => setTitle(event.target.value)} /></label>
      {kind === 'flashcard' && <label>Answer<textarea rows={4} value={answer} onChange={(event) => setAnswer(event.target.value)} /></label>}
      {kind === 'quiz' && <fieldset className="quiz-editor"><legend>Choices (select the right one)</legend>
        {options.map((option, index) => <div key={index}><input type="radio" name={`${headingId}-correct`} aria-label={`Choice ${index + 1} is right`} checked={correct === index} onChange={() => setCorrect(index)} /><input aria-label={`Choice ${index + 1}`} value={option} onChange={(event) => setOptions(options.map((entry, entryIndex) => entryIndex === index ? event.target.value : entry))} /></div>)}
        {options.length < 6 && <button className="text-button" type="button" onClick={() => setOptions([...options, ''])}>Add another choice</button>}
      </fieldset>}
      {kind === 'checklist' && <label>Steps, one per line<textarea rows={6} value={steps} onChange={(event) => setSteps(event.target.value)} /></label>}
      {kind !== 'flashcard' && <label>Notes{(kind === 'quiz' || kind === 'checklist') && ' (optional)'}<textarea rows={kind === 'quiz' || kind === 'checklist' ? 2 : 5} value={body} onChange={(event) => setBody(event.target.value)} /></label>}
      <MathEditPreview parts={kind === 'flashcard' ? [title, answer] : kind === 'quiz' ? [title, ...filled, body] : [title, body]} />
      <p className="form-hint" role="status">{problem ?? ''}</p>
      <div className="button-row end"><button className="button" type="button" onClick={onClose}>Cancel</button><button className="button primary" type="submit" disabled={busy || !title.trim() || Boolean(problem)}>{busy ? 'Saving' : 'Save'}</button></div>
    </form>
  </Modal>
}

function ReviewSession({ cards, onRate, onClose }: { cards: StudyItem[]; onRate: (card: StudyItem, recalled: boolean) => void; onClose: () => void }) {
  const headingId = useId()
  const [queue, setQueue] = useState(cards)
  const [revealed, setRevealed] = useState(false)
  const [missed, setMissed] = useState<ReadonlySet<StudyItem['id']>>(new Set())
  const card = queue[0]
  const rate = (recalled: boolean) => {
    // A card missed in this session comes back at the end, and returns tomorrow rather than at a longer interval.
    onRate(missed.has(card.id) ? { ...card, data: { ...card.data, review_streak: 0 } } : card, recalled)
    if (!recalled) setMissed(new Set([...missed, card.id]))
    setQueue(recalled ? queue.slice(1) : [...queue.slice(1), card])
    setRevealed(false)
  }
  return <Modal small labelledBy={headingId} onClose={onClose}>
    <header><h2 id={headingId}>{card ? 'Review flashcards' : 'Review finished'}</h2>{card && <span className="review-count">{queue.length} left</span>}</header>
    {card ? <div className="review-card">
      <p className="review-question"><MathText text={card.title} /></p>
      <div className="review-answer" aria-live="polite">{revealed && <MathText text={itemAnswer(card)} />}</div>
      {/* Remounting moves focus with the next action, so the whole review works from the keyboard. */}
      <div className="button-row end" key={`${revealed}-${queue.length}-${card.id}-${missed.size}`}>{revealed
        ? <><button className="button" type="button" onClick={() => rate(false)}>Missed it</button><button className="button primary" type="button" autoFocus onClick={() => rate(true)}>Got it</button></>
        : <button className="button primary" type="button" autoFocus onClick={() => setRevealed(true)}>Show answer</button>}</div>
    </div> : <div className="review-card">
      <p>{cards.length - missed.size} of {cards.length} recalled the first time.{missed.size > 0 && ' The ones you missed come back tomorrow.'}</p>
      <div className="button-row end"><button className="button primary" type="button" autoFocus onClick={onClose}>Done</button></div>
    </div>}
  </Modal>
}

function MathEditPreview({ parts }: { parts: string[] }) {
  return <details className="math-edit-preview"><summary>Preview math</summary><small>{String.raw`Use \(x^2\) inline or \[\frac{1}{2}\] for a display equation.`}</small>{parts.filter(Boolean).map((part, index) => <div key={index}><MathText text={part} /></div>)}</details>
}
