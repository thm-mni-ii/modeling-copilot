import type { EvaluationStep } from '@/services/api/types/evaluation'

const FINISHED = ['succeeded', 'failed', 'cancelled']

export const isFinished = (status: string) => FINISHED.includes(status)
export const finishedSteps = (steps: EvaluationStep[]) => steps.filter(step => isFinished(step.status)).length
export const stepLabel = (status: string) => ({ pending: 'Queued', queued: 'Queued', running: 'Running', waiting: 'Waiting for you', succeeded: 'Completed', failed: 'Failed', cancelled: 'Cancelled', unknown: 'Status unknown' }[status] ?? status)
export const stepColor = (status: string) => ({ running: 'info', waiting: 'warning', succeeded: 'success', failed: 'error', cancelled: 'warning' }[status])
export const stepIcon = (status: string) => ({ running: 'mdi-progress-clock', waiting: 'mdi-account-edit-outline', succeeded: 'mdi-check-circle', failed: 'mdi-close-circle' }[status] ?? 'mdi-clock-outline')
