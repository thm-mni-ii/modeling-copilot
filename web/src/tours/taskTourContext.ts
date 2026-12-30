import type { Ref } from 'vue'
import type { TaskConnectionOption, TaskElementOption } from '@/components/tasks/taskEditorExtensions'
import type { TaskVariant } from '@/services/api/types/guide'
import { plainText } from '@/utils/taskGuide'

/** The state of the tasks page that the learning-by-doing tours watch and fill with examples. */
export interface TaskTourPage {
  currentTaskId: () => string | null
  taskReady: () => boolean
  createDialog: Ref<boolean>
  newTaskName: Ref<string>
  languageOptions: Readonly<Ref<{ title: string; value: string }[]>>
  selectedLanguageKeys: Ref<string[]>
  loadSelectedLanguages: () => Promise<void>
  elementOptions: Readonly<Ref<TaskElementOption[]>>
  connectionOptions: Readonly<Ref<TaskConnectionOption[]>>
  content: Ref<string>
  saved: () => boolean
  editorTab: Ref<'task' | 'solution' | 'variants' | 'publish'>
  solutionReady: () => boolean
  variants: Readonly<Ref<TaskVariant[]>>
  openedVariant: Readonly<Ref<TaskVariant | null>>
  /** `part`: @about, @start or the id of a step. */
  openVariant: (id: string, part?: string) => void
  closeVariant: () => void
  writeGuideText: (html: string) => void
}

export const EXAMPLE_TEXT = '<h2>Library</h2><p>Model a small library: a member borrows books. Every member has a number and a name, every book has a title.</p>'
export const EXAMPLE_BUBBLES = ['<p>Start with the <strong>member</strong>: add it to your model.</p>', '<p>Now add the <strong>book</strong> and connect it to the member.</p>']

const escape = (value: string) => value.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;')

/** Marks the first occurrence of `word` in the text, or appends a paragraph with it. */
const mark = (html: string, word: string, attributes: string, cssClass: string) => {
  const span = (text: string) => `<span class="${cssClass}" ${attributes}>${text}</span>`
  // Only match text, never tag names or attribute values.
  const pattern = new RegExp(`\\b${word}\\b(?![^<>]*>)`, 'i')
  return pattern.test(html) ? html.replace(pattern, (found) => span(found)) : `${html}<p>${span(word)}</p>`
}

export const createTaskTourContext = (page: TaskTourPage) => {
  let taskBefore: string | null = null
  const steps = () => page.openedVariant.value?.steps ?? []
  const stepCells = (index: number) => steps()[index]?.cells.length ?? 0
  const withStart = () => page.variants.value.find((variant) => variant.startModel)
  const exampleLanguage = () => {
    const options = page.languageOptions.value
    return options.find((option) => /\bSERM\b/i.test(option.title)) ?? options.find((option) => /class/i.test(option.title)) ?? options[0]
  }

  return {
    /** Remembers which task was open, so that the tour notices the new one. */
    beginNewTask: () => {
      taskBefore = page.currentTaskId()
      page.closeVariant()
      page.createDialog.value = false
    },
    hasNewTask: () => !page.createDialog.value && page.currentTaskId() !== null && page.currentTaskId() !== taskBefore && page.taskReady(),
    createDialogOpen: () => page.createDialog.value,
    fillName: (name: string) => {
      page.newTaskName.value = name
    },
    hasLanguage: () => page.selectedLanguageKeys.value.length > 0 && page.elementOptions.value.length > 0,
    pickLanguage: async () => {
      const language = exampleLanguage()
      if (!language) throw new Error('No modeling language release is available.')
      page.selectedLanguageKeys.value = [language.value]
      await page.loadSelectedLanguages()
    },
    hasText: () => Boolean(plainText(page.content.value)),
    fillText: () => {
      page.content.value = EXAMPLE_TEXT
    },
    hasLink: () => /data-task-(element|connection)-language-id/.test(page.content.value),
    linkExample: () => {
      const element = page.elementOptions.value.find((option) => /entity|class|function/i.test(option.label)) ?? page.elementOptions.value[0]
      if (!element) throw new Error('Select a modeling language first.')
      let html = mark(page.content.value, 'member', `data-task-element-language-id="${escape(element.languageId)}" data-task-element-type="${escape(element.elementType)}"`, 'task-element-mark')
      const connection = page.connectionOptions.value[0]
      if (connection) html = mark(html, 'borrows', `data-task-connection-language-id="${escape(connection.languageId)}" data-task-connection-type="${escape(connection.connectionType)}"`, 'task-connection-mark')
      page.content.value = html
    },
    saved: page.saved,
    showTab: (tab: 'task' | 'solution' | 'variants' | 'publish') => {
      page.closeVariant()
      page.editorTab.value = tab
    },
    tabOpen: (tab: 'task' | 'solution' | 'variants' | 'publish') => page.editorTab.value === tab,
    solutionReady: page.solutionReady,
    variantOpen: () => page.openedVariant.value !== null,
    openStartVariant: () => {
      const variant = withStart()
      if (variant) page.openVariant(variant.id, '@start')
    },
    hasStartVariant: () => Boolean(withStart()),
    openGuidedVariant: () => {
      const checked = (variant: TaskVariant | null) => variant?.steps.find((step) => step.trigger === 'auto')
      const variant = checked(page.openedVariant.value) ? page.openedVariant.value : page.variants.value.find(checked)
      if (variant) page.openVariant(variant.id, checked(variant)?.id)
    },
    hasSteps: () => page.variants.value.some((variant) => variant.steps.some((step) => step.trigger === 'auto')),
    stepCount: () => steps().length,
    hasBubble: (index: number) => Boolean(plainText(steps()[index]?.html ?? '')),
    writeBubble: (index: number) => page.writeGuideText(EXAMPLE_BUBBLES[index]),
    hasDrawing: (index: number) => stepCells(index) > (index ? stepCells(index - 1) : 0)
  }
}

export type TaskTourContext = ReturnType<typeof createTaskTourContext>
