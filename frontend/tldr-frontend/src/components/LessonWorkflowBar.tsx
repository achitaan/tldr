import { useEffect, useRef } from 'react'
import {
  IconActivity,
  IconAlertTriangle,
  IconCheck,
  IconClockPause,
  IconMovie,
  IconPlayerPlay,
  IconRefresh,
  IconX,
} from '../icons'
import type { Job } from '../types'
import type { LessonWorkflowState } from '../lib/lessonWorkflow'

type Props = {
  workflow: LessonWorkflowState
  demo: boolean
  busy: boolean
  onRetryJob?: (job: Job) => Promise<void> | void
  onCancelJob?: (job: Job) => Promise<void> | void
  onResumeQuota?: () => Promise<void> | void
  onRefreshStatus?: () => Promise<void> | void
  onRequeueRender?: () => Promise<void> | void
  onEditStoryboard?: () => void
  onOpenGenerate?: () => void
  onOpenActivity?: () => void
}

export function LessonWorkflowBar({
  workflow,
  demo,
  busy,
  onRetryJob,
  onCancelJob,
  onResumeQuota,
  onRefreshStatus,
  onRequeueRender,
  onEditStoryboard,
  onOpenGenerate,
  onOpenActivity,
}: Props) {
  const { scopeSummary, steps, currentStepId, currentStepSummary, activeJob, issueJob } = workflow
  const barRef = useRef<HTMLElement>(null)
  const issueKey = issueJob ? `${issueJob.id}:${issueJob.status}` : ''

  useEffect(() => {
    if (issueKey) {
      barRef.current?.scrollIntoView({ behavior: 'auto', block: 'nearest' })
    }
  }, [issueKey])

  return (
    <section ref={barRef} className="lesson-workflow-bar" aria-label="Chapter to video workflow">
      <div className="workflow-selection-row">
        <div className="workflow-selection-copy">
          <span className="quiet-label">Lesson selection</span>
          <div className="workflow-selection-details">
            <strong>{scopeSummary.sourceTitle}</strong>
            <span className="workflow-scope-badge">{scopeSummary.kindLabel}</span>
            <span>{scopeSummary.pagesSummary}</span>
            {scopeSummary.hasScope && scopeSummary.label && scopeSummary.label !== scopeSummary.sourceTitle && (
              <span className="workflow-scope-label">· {scopeSummary.label}</span>
            )}
          </div>
        </div>
        {scopeSummary.hasScope && <span className="workflow-separate-tag">Separate lesson</span>}
      </div>

      <ol className="workflow-steps" aria-label="Workflow progress">
        {steps.map((step) => (
          <li
            key={step.id}
            className={`workflow-step ${step.state}`}
            aria-current={step.id === currentStepId ? 'step' : undefined}
          >
            <span className="workflow-step-marker" aria-hidden="true">
              {step.state === 'complete' ? (
                <IconCheck size={14} />
              ) : step.state === 'error' ? (
                <IconAlertTriangle size={14} />
              ) : step.state === 'active' ? (
                <IconRefresh size={14} />
              ) : (
                step.number
              )}
            </span>
            <span className="workflow-step-label">{step.label}</span>
          </li>
        ))}
      </ol>

      <p className="workflow-summary">{currentStepSummary}</p>

      {activeJob && (
        <div className="workflow-progress-card" role="status" aria-live="polite">
          <div className="workflow-progress-header">
            <div>
              <strong>{activeJob.kind === 'render' ? 'Rendering video and captions' : 'Generating lesson draft'}</strong>
              <p>{workflow.activeJobStage}</p>
            </div>
            <span className="workflow-progress-percent">{Math.round(activeJob.progress)}%</span>
          </div>
          <progress
            className="workflow-progress-bar"
            value={Math.max(5, Math.min(100, activeJob.progress))}
            max={100}
            aria-label={workflow.activeJobStage}
          />
          {workflow.workerStoppedWarning && (
            <p className="workflow-worker-note">The local background worker has not reported a recent heartbeat. Make sure the study worker is running so queued jobs start.</p>
          )}
          <div className="button-row">
            {!demo && onCancelJob && (
              <button className="button compact" type="button" disabled={busy} onClick={() => void onCancelJob(activeJob)}>
                <IconX size={15} aria-hidden="true" /> Cancel job
              </button>
            )}
            {onOpenActivity && (
              <button className="button compact" type="button" onClick={onOpenActivity}>
                <IconActivity size={15} aria-hidden="true" /> Open Activity
              </button>
            )}
          </div>
        </div>
      )}

      {issueJob && (
        <div className="workflow-recovery-card" role="alert">
          <div className="workflow-recovery-icon" aria-hidden="true">
            {issueJob.status === 'paused' ? <IconClockPause size={20} /> : <IconAlertTriangle size={20} />}
          </div>
          <div className="workflow-recovery-body">
            <strong>{workflow.issueTitle}</strong>
            <p>{workflow.issueMessage}</p>
            {workflow.missingRendererDeps.length > 0 && issueJob.kind === 'render' && (
              <p className="workflow-recovery-deps">Missing local renderer dependencies: {workflow.missingRendererDeps.join(', ')}.</p>
            )}
            <div className="button-row">
              {!demo && workflow.canResumeQuota && onResumeQuota && (
                <button className="button compact primary" type="button" disabled={busy} onClick={() => void onResumeQuota()}>
                  <IconPlayerPlay size={15} aria-hidden="true" /> Resume generation
                </button>
              )}
              {!demo && workflow.canRetry && onRetryJob && (
                <button className="button compact primary" type="button" disabled={busy} onClick={() => void onRetryJob(issueJob)}>
                  <IconRefresh size={15} aria-hidden="true" /> {issueJob.kind === 'render' ? 'Retry render' : 'Retry generation'}
                </button>
              )}
              {!demo && workflow.canRequeueRender && onRequeueRender && (
                <button className="button compact primary" type="button" disabled={busy} onClick={() => void onRequeueRender()}>
                  <IconMovie size={15} aria-hidden="true" /> Render video again
                </button>
              )}
              {!demo && workflow.canGenerateAgain && onOpenGenerate && (
                <button className="button compact primary" type="button" disabled={busy} onClick={onOpenGenerate}>
                  <IconRefresh size={15} aria-hidden="true" /> Generate new draft
                </button>
              )}
              {!demo && workflow.canCheckSetup && onRefreshStatus && (
                <button className="button compact" type="button" disabled={busy} onClick={() => void onRefreshStatus()}>
                  <IconRefresh size={15} aria-hidden="true" /> Check setup again
                </button>
              )}
              {workflow.canEditStoryboard && onEditStoryboard && (
                <button className="button compact" type="button" onClick={onEditStoryboard}>
                  Edit storyboard
                </button>
              )}
              {!demo && workflow.canChangeSelection && onOpenGenerate && !workflow.canGenerateAgain && (
                <button className="button compact" type="button" onClick={onOpenGenerate}>
                  Change selection
                </button>
              )}
              {onOpenActivity && (
                <button className="button compact" type="button" onClick={onOpenActivity}>
                  <IconActivity size={15} aria-hidden="true" /> Open Activity
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
