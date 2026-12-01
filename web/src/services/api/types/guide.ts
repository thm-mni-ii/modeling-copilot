import type { AutonomyMode } from '@/model/Autonomy'
import type { GuideTone } from '@/services/learningPaths'

export interface TaskGuideCell {
  cellId: string
  /** Accept every label on an element of this type. */
  anyLabel: boolean
}

export interface TaskGuideStep {
  id: string
  html: string
  tone: GuideTone
  hint: string | null
  success: string | null
  validation: { mode: AutonomyMode; reportIncomplete: boolean }
  trigger: 'auto' | 'button'
  button: string
  /** Everything the step expects on the canvas, not only what is new. */
  cells: TaskGuideCell[]
  allowExtras: boolean
}

export interface TaskGuide {
  referenceXml: string
  steps: TaskGuideStep[]
}
