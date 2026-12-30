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
  /** hidden: learners only hear that something is still wrong, never what or where. */
  feedback: 'full' | 'hidden'
}

export interface TaskGuide {
  referenceXml: string
  steps: TaskGuideStep[]
}

export interface TaskStartModel {
  xml: string
  /** Given elements can only be moved and connected. */
  protected: boolean
}

/** One way to work on the complete task. The complete solution, the start model and the steps share their cell ids. */
export interface TaskVariant extends TaskGuide {
  id: string
  name: string
  learningGoal: string
  /** Null uses the complete task text. */
  contentHtml: string | null
  /** Whether learners see the text next to the steps; it always appears once they are finished. */
  showText: boolean
  startModel: TaskStartModel | null
}
