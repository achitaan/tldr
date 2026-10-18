import type { VisualEvaluation } from './model'

function visible(evaluation: VisualEvaluation, id: string): boolean {
  const reveal = evaluation.segment?.visual.reveal ?? []
  return !evaluation.hidden_objects.includes(id) && (!reveal.includes(id) || evaluation.revealed.includes(id))
}

export function objectClass(evaluation: VisualEvaluation, id: string, base = ''): string {
  return `${base} diagram-reveal${visible(evaluation, id) ? ' shown' : ''}${evaluation.focus === id ? ' diagram-focused' : ''}`.trim()
}
