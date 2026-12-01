<template>
  <div class="survey-renderer" :class="{ 'survey-renderer--compact': compact }" aria-live="polite">
    <v-progress-linear v-if="loading || saving" indeterminate />
    <v-alert v-if="error" type="error" class="mb-3">{{ error }}</v-alert>
    <v-btn v-if="error && !model" @click="load">Erneut laden</v-btn>
    <v-alert v-if="mode !== 'use' && !compact" type="info" variant="tonal" class="mb-3">
      {{ mode === 'preview' ? 'Vorschau: Es werden keine Antworten gespeichert.' : 'Test: Antworten werden als Testdaten gespeichert.' }}
    </v-alert>
    <v-alert v-if="releaseChanged" type="info" variant="tonal" class="mb-3">Eine neue Version wurde veröffentlicht. Bitte fülle den aktuellen Fragebogen aus. Der bisherige Entwurf wird für diese Version nicht übernommen.</v-alert>
    <p v-if="activity && draftStatus && (!compact || draftFailed)" class="text-caption mb-2" role="status">{{ draftStatus }}</p>
    <p v-if="model && !completed && introduction" class="survey-introduction mb-5"><em>{{ introduction }}</em></p>
    <SurveyComponent v-if="model && !completed" :model="model" />
    <template v-if="model && !completed">
      <v-tooltip v-for="choice in disabledTargets" :key="`${choice.question}:${choice.value}`" :activator="choice.element" :text="choice.reason" location="top" max-width="260" open-on-hover />
    </template>
    <Teleport v-if="newChoiceTarget && newChoice && model && !completed" :to="newChoiceTarget">
      <v-tooltip :text="newChoice.hint" location="top" max-width="260" open-on-click>
        <template #activator="{ props: tooltipProps }">
          <button v-bind="tooltipProps" type="button" class="survey-choice-hint" :aria-label="`Neu: ${newChoice.label}`" @click.stop>
            <v-badge tag="span" dot inline color="info" aria-hidden="true" />
          </button>
        </template>
      </v-tooltip>
    </Teleport>
    <v-btn v-if="error && pendingAnswers && !completed" :loading="saving" @click="submit">Speichern erneut versuchen</v-btn>
    <template v-if="completed && !compact">
      <v-alert :type="skipped ? 'info' : 'success'">{{ skipped ? 'Fragebogen übersprungen. Es wurden keine Antworten abgegeben.' : mode === 'preview' ? 'Vorschau abgeschlossen. Diese Daten würden gespeichert:' : 'Vielen Dank! Die Antworten wurden gespeichert.' }}</v-alert>
      <pre v-if="mode === 'preview'" class="preview-data mt-3">{{ JSON.stringify(completed, null, 2) }}</pre>
    </template>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, shallowRef, ref, watch } from 'vue'
import { Model, QuestionMatrixModel, QuestionRankingModel, QuestionRatingModel, QuestionRadiogroupModel } from 'survey-core'
import { SurveyComponent } from 'survey-vue3-ui'
import 'survey-core/survey-core.css'
import 'survey-core/i18n/german'
import paths, { helpFeedbackOptions, type SurveyPhase, type HelpSurveyPhase, type HelpTourAnswer } from '@/services/learningPaths'
import surveys, { surveyError, type SurveyDefinition, type SurveyMode, type SurveyResponse } from '@/services/surveys'

const props = withDefaults(defineProps<{ surveyId: string; versionId?: string; mode?: SurveyMode; compact?: boolean; localDefinition?: SurveyDefinition; questionPerPage?: boolean; completeText?: string; newChoice?: { question: string; value: string; label: string; hint: string }; disabledChoices?: Record<string, Record<string, string>>; answersOf?: { runId: string; stepId: string; phase?: 'before' | 'after' }; activity?: { runId: string; stepId: string; phase?: SurveyPhase; helpRequestId?: string; helpPhase?: HelpSurveyPhase } }>(), { mode: 'use', compact: false })
const emit = defineEmits<{ completed: [response?: SurveyResponse]; 'question-change': [name: string | null]; 'tour-answer-change': [answer: HelpTourAnswer] }>()
// Frequency tables shown as one circle scale per row instead of a table.
const circleMatrices = ['P_support_wish', 'P_support_frequency']
const model = shallowRef<Model | null>(null)
const newChoiceTarget = shallowRef<HTMLElement | null>(null)
const disabledTargets = shallowRef<{ question: string; value: string; reason: string; element: HTMLElement }[]>([])
const loading = ref(false),
  saving = ref(false),
  error = ref('')
const completed = ref<SurveyResponse | Record<string, unknown> | null>(null)
const skipped = ref(false)
const introduction = ref('')
const draftStatus = ref('')
const releaseChanged = ref(false)
let loadedSessionId = ''
let revision = 0,
  draftKey = '',
  draftQueue: Promise<void> = Promise.resolve(),
  draftFailed = false
let lastAnswers: Record<string, unknown> = {}
let inFlightAnswers: Record<string, unknown> | null = null
const storeLocal = (answers: Record<string, unknown>) => {
  try {
    localStorage.setItem(draftKey, JSON.stringify({ answers, revision, inFlightAnswers }))
  } catch {
    error.value = 'Der lokale Entwurf konnte nicht gesichert werden. Bitte vor dem Verlassen speichern.'
  }
}
let draftTimer: ReturnType<typeof setTimeout> | undefined
let savedAnswers = '{}'
const appendDraft = () => {
  clearTimeout(draftTimer)
  const activity = props.activity
  if (!activity || !draftKey) return
  draftQueue = draftQueue.then(async () => {
    if (draftFailed) return
    const answers = lastAnswers
    const serialized = JSON.stringify(answers)
    if (serialized === savedAnswers) return
    try {
      inFlightAnswers = answers
      storeLocal(lastAnswers)
      const result = (await (activity.helpRequestId && activity.helpPhase
        ? paths.saveHelpSurveyDraft(activity.runId, activity.stepId, activity.helpRequestId, activity.helpPhase, answers, revision, loadedSessionId)
        : paths.saveSurveyDraft(activity.runId, activity.stepId, answers, revision, loadedSessionId, activity.phase))).data
      revision = result.revision
      savedAnswers = serialized
      inFlightAnswers = null
      storeLocal(lastAnswers)
      draftStatus.value = answers === lastAnswers ? 'Entwurf gespeichert' : 'Entwurf wird gespeichert ...'
    } catch (e) {
      draftFailed = true
      error.value = surveyError(e)
      draftStatus.value = 'Entwurf nur lokal gespeichert. Bitte erneut versuchen.'
    }
  })
}
const queueDraft = (answers: Record<string, unknown>) => {
  lastAnswers = answers
  storeLocal(answers)
  draftStatus.value = 'Entwurf wird gespeichert ...'
  clearTimeout(draftTimer)
  draftTimer = setTimeout(appendDraft, 500)
}
async function saveDraft() {
  appendDraft()
  await draftQueue
  if (draftFailed) {
    draftFailed = false
    appendDraft()
    await draftQueue
  }
  return !draftFailed
}

defineExpose({ saveDraft, saving, getSessionReference: () => ({ sessionId: loadedSessionId, revision, draftKey }) })
const pendingAnswers = ref<Record<string, unknown> | null>(null)
let generation = 0,
  loadedVersionId = ''
async function submit() {
  if (!pendingAnswers.value || saving.value) return
  const current = generation
  // Keep the submitted payload stable while the draft save is in flight.
  const answers = JSON.parse(JSON.stringify(pendingAnswers.value)) as Record<string, unknown>
  const activity = props.activity
  const surveyId = props.surveyId
  const mode = props.mode
  const versionId = loadedVersionId
  saving.value = true
  error.value = ''
  try {
    let result: SurveyResponse
    if (activity) {
      if (!(await saveDraft()) || current !== generation) return
      result = (await (activity.helpRequestId && activity.helpPhase
        ? paths.submitHelpSurvey(activity.runId, activity.stepId, activity.helpRequestId, activity.helpPhase, answers, revision, loadedSessionId)
        : paths.submitSurvey(activity.runId, activity.stepId, answers, revision, loadedSessionId, activity.phase))).data
      try {
        localStorage.removeItem(draftKey)
      } catch {
        /* Already stored on the server. */
      }
    } else result = (await surveys.submit(surveyId, versionId, answers, mode)).data
    if (current !== generation) return
    completed.value = result
    emit('completed', result)
  } catch (e) {
    if (current === generation) error.value = surveyError(e)
  } finally {
    if (current === generation) saving.value = false
  }
}
async function load() {
  const current = ++generation
  newChoiceTarget.value = null
  disabledTargets.value = []
  model.value?.dispose()
  model.value = null
  introduction.value = ''
  completed.value = null
  skipped.value = false
  pendingAnswers.value = null
  error.value = ''
  loading.value = true
  saving.value = false
  try {
    const activity = props.activity
    const session = activity ? (activity.helpRequestId && activity.helpPhase
      ? (await paths.openHelpSurvey(activity.runId, activity.stepId, activity.helpRequestId, activity.helpPhase)).data
      : activity.phase?.startsWith('pulse:') ? (await paths.openPulse(activity.runId, activity.phase.slice(6))).data : (await paths.openSurvey(activity.runId, activity.stepId, activity.phase)).data) : null
    const answered = props.answersOf ? (await paths.surveyAnswers(props.answersOf.runId, props.answersOf.stepId, props.answersOf.phase)).data : null
    const survey = props.localDefinition && props.mode === 'preview' ? { id: 'local-preview', title: '', definition: props.localDefinition } : session ? session.version : answered ? answered.version : (await surveys.render(props.surveyId, props.mode, props.versionId)).data
    if (current !== generation) return
    releaseChanged.value = session?.releaseChanged ?? false
    loadedVersionId = survey.id
    const pulse = activity?.phase?.startsWith('pulse:')
    introduction.value = survey.definition.introduction ?? ''
    // SurveyJS keeps answers of hidden questions, so a follow-up also needs its source's condition.
    const visibility = (q: SurveyDefinition['elements'][number]): string | undefined => {
      const condition = q.visibleIf
      const sourceName = condition?.match(/^\{([a-zA-Z][a-zA-Z0-9_-]{0,79})\} /)?.[1]
      if (!condition || !sourceName) return condition
      const own = /^\{[^}]+\} (?:!=|notcontains) /.test(condition) ? `(${condition}) and {${sourceName}} notempty` : condition
      const source = survey.definition.elements.find(item => item.name === sourceName)
      const inherited = source && visibility(source)
      return inherited ? `(${own}) and (${inherited})` : own
    }
    const displayQuestion = (q: SurveyDefinition['elements'][number]) => {
      const question = { ...q }
      delete question.page
      delete question.exclusiveChoices
      delete question.visibleWhen
      delete question.exampleImages
      if (question.visibleIf) question.visibleIf = visibility(q)
      if (q.type === 'ranking' && q.choicesFromQuestion) {
        const multipleChoices = `{${q.choicesFromQuestion}.length} >= 2`
        question.visibleIf = question.visibleIf ? `(${question.visibleIf}) and (${multipleChoices})` : multipleChoices
      }
      const disabled = props.disabledChoices?.[q.name] ?? {}
      return { ...question, ...(q.type === 'rating' ? { displayMode: 'buttons', rateDescriptionLocation: 'bottom' } : {}), ...(q.choices ? { choices: q.choices.map(value => ({ value, ...(String(value) in disabled ? { enableIf: 'false' } : {}), text: props.newChoice?.question === q.name && props.newChoice.value === value ? props.newChoice.label : q.choiceLabels?.[value] ?? value, isExclusive: q.exclusiveChoices?.includes(value) ?? false })) } : {}) }
    }
    const { elements, pages, ...settings } = survey.definition
    delete settings.introduction
    const displayedDefinition = pages?.length
      ? { ...settings, pages: pages.filter(page => elements.some(q => q.page === page.name)).map(page => ({ ...page, elements: elements.filter(q => q.page === page.name).map(displayQuestion) })), showProgressBar: 'top', progressBarType: 'pages' }
      : { ...settings, elements: elements.map(displayQuestion) }
    const instance = new Model({ ...displayedDefinition, widthMode: 'responsive', title: pulse || activity?.helpRequestId ? '' : survey.title, ...(pulse || activity?.helpRequestId ? { completeText: activity?.helpPhase === 'action' ? 'Hilfe auswählen' : 'Weiter' } : {}), ...(props.completeText ? { completeText: props.completeText } : {}), locale: 'de', showCompletedPage: false, textUpdateMode: 'onTyping' })
    // Bold the help type inside its answer; the stored texts stay free of markup.
    const supportLabels = survey.definition.elements.find(item => item.name === 'support_need')?.choiceLabels
    const boldLabels = new Map<string, string>()
    for (const option of helpFeedbackOptions) {
      const text = supportLabels?.[option.choice]
      const keyword = option.keyword ?? option.title
      // Labels are teacher-editable, so escape them before they are rendered as HTML.
      if (text?.includes(keyword)) boldLabels.set(text, text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(keyword, `<strong>${keyword}</strong>`))
    }
    instance.onTextMarkdown.add((_sender, options) => {
      const html = boldLabels.get(options.text)
      if (html) options.html = html
    })
    instance.onAfterRenderQuestion.add((_sender, { question, htmlElement }) => {
      const definition = survey.definition.elements.find(item => item.name === question.name)
      if (definition?.exampleImages?.length && !htmlElement.querySelector('.survey-example-images')) {
        const images = document.createElement('div')
        images.className = 'survey-example-images'
        for (const { src, alt, caption } of definition.exampleImages) {
          const figure = document.createElement('figure')
          figure.className = 'survey-example-image'
          const link = document.createElement('a')
          link.href = src
          link.target = '_blank'
          link.rel = 'noopener noreferrer'
          link.title = 'Beispielbild in Originalgröße öffnen'
          const image = document.createElement('img')
          image.src = src
          image.alt = alt
          const label = document.createElement('figcaption')
          label.textContent = `${caption} Zum Vergrößern öffnen.`
          link.append(image)
          figure.append(link, label)
          images.append(figure)
        }
        const content = htmlElement.querySelector('.sd-question__content') ?? htmlElement
        content.prepend(images)
      }
      if (question instanceof QuestionRadiogroupModel && definition?.minRateDescription && definition.maxRateDescription) {
        htmlElement.style.setProperty('--survey-scale-min-label', JSON.stringify(definition.minRateDescription))
        htmlElement.style.setProperty('--survey-scale-max-label', JSON.stringify(definition.maxRateDescription))
      }
      if (question instanceof QuestionMatrixModel && circleMatrices.includes(question.name)) {
        // The table header is hidden, so each circle carries its own caption.
        for (const input of htmlElement.querySelectorAll<HTMLInputElement>('.sd-matrix__label input')) {
          input.closest<HTMLElement>('.sd-matrix__label')!.dataset.caption = input.value
        }
      }
      if (question.name === 'support_need') {
        // Same icons as the help buttons; the choice IDs exist only in the help questionnaire.
        for (const option of helpFeedbackOptions) {
          const label = htmlElement.querySelector(`input[value="${option.choice}"]`)?.closest('.sd-item')?.querySelector('.sd-item__control-label')
          if (!label || label.querySelector('.survey-choice-icon')) continue
          const icon = document.createElement('i')
          icon.className = `mdi ${option.icon} survey-choice-icon mr-1`
          icon.setAttribute('aria-hidden', 'true')
          label.prepend(icon)
        }
      }
      const reasons = Object.entries(props.disabledChoices?.[question.name] ?? {})
      if (reasons.length) {
        const targets = reasons.flatMap(([value, reason]) => {
          const element = htmlElement.querySelector(`input[value="${CSS.escape(value)}"]`)?.closest<HTMLElement>('.sd-item')
          if (!element) return []
          element.classList.add('survey-choice-disabled')
          const label = element.querySelector('.sd-item__control-label')
          if (label && !label.querySelector('.survey-choice-reason')) {
            // Disabled answers cannot be focused, so the reason is also part of their label.
            const text = document.createElement('span')
            text.className = 'survey-choice-reason'
            text.textContent = ` (${reason})`
            label.append(text)
          }
          return [{ question: question.name, value, reason, element }]
        })
        disabledTargets.value = [...disabledTargets.value.filter(target => target.question !== question.name), ...targets]
      }
      if (activity?.helpRequestId) htmlElement.dataset.helpTourQuestion = question.name
      if (activity?.helpRequestId && question.name === 'support_need') {
        const choice = htmlElement.querySelector<HTMLInputElement>('input[value="support_need_4"]')?.closest<HTMLElement>('.sd-item')
        if (choice) choice.dataset.helpTourChoice = 'support_need'
      }
      if (!props.newChoice || question.name !== props.newChoice.question) return
      const input = htmlElement.querySelector<HTMLInputElement>(`input[value="${CSS.escape(props.newChoice.value)}"]`)
      const item = input?.closest<HTMLElement>('.sd-item')
      if (item) {
        item.classList.add('survey-choice-with-hint')
        if (activity?.helpRequestId && question.name === 'next_action') item.dataset.helpTourChoice = 'next_action'
        newChoiceTarget.value = item
      }
    })
    for (const question of instance.getAllQuestions()) {
      if (question instanceof QuestionRankingModel) {
        // Show positions before an answer exists without pre-filling a ranking.
        question.getNumberByIndex = (index: number) => String(index + 1)
      }
    }
    instance.onUpdateQuestionCssClasses.add((_sender, { question, cssClasses }) => {
      if (question instanceof QuestionMatrixModel && circleMatrices.includes(question.name)) {
        cssClasses.mainRoot += ' survey-circle-matrix'
      }
      if (question instanceof QuestionRatingModel && question.visibleRateValues.length === 5) {
        cssClasses.mainRoot += ' survey-rating-five'
      }
      if (question instanceof QuestionRadiogroupModel && question.choices.length >= 5 &&
        question.choices.slice(0, 5).every((choice, index) => String(choice.value) === String(index + 1) && choice.text === String(index + 1))) {
        cssClasses.mainRoot += ' survey-radio-scale'
        if (question.choices[5]?.value === 'cannot_judge') cssClasses.mainRoot += ' survey-radio-scale--cannot-judge'
      }
    })
    if (props.questionPerPage || activity?.helpRequestId && activity.helpPhase === 'reflection') {
      instance.questionsOnPageMode = 'questionPerPage'
      instance.pageNextText = 'Weiter'
    }
    if (activity?.helpRequestId && activity.helpPhase === 'reflection') {
      instance.onCurrentPageChanged.add((survey, event) => {
        emit('question-change', event.newCurrentQuestion?.name ?? survey.currentSingleQuestion?.name ?? null)
      })
    }
    if (props.compact) {
      instance.widthMode = 'responsive'
      instance.showQuestionNumbers = 'off'
      instance.applyTheme({
        isPanelless: true,
        cssVariables: {
          '--sjs-font-size': '12px', '--sjs-base-unit': '4px', '--sjs-corner-radius': '5px',
          '--sjs-general-backcolor': '#fffdf8', '--sjs-general-backcolor-dim': '#fffdf8',
          '--sjs-primary-backcolor': '#81ba24', '--sjs-primary-forecolor': '#ffffff',
          '--sjs-shadow-small': 'none', '--sjs-shadow-medium': 'none'
        }
      })
    }
    if (session) {
      loadedSessionId = session.sessionId
      revision = session.revision
      draftFailed = false
      draftKey = `learning-path-survey:${session.sessionId}:${survey.id}${activity?.helpPhase ? `:${activity.helpPhase}` : ''}`
      if (session.status === 'submitted' || session.status === 'skipped') {
        skipped.value = session.status === 'skipped'
        completed.value = session.answers
        draftStatus.value = session.status === 'skipped' ? 'Fragebogen übersprungen.' : 'Fragebogen bereits abgeschlossen.'
        instance.dispose()
        if (session.status === 'submitted') emit('completed')
        return
      }
      savedAnswers = JSON.stringify(session.answers)
      instance.data = session.answers
      try {
        const local = JSON.parse(localStorage.getItem(draftKey) ?? 'null')
        if (local && (local.revision === revision || (local.revision + 1 === revision && JSON.stringify(local.inFlightAnswers) === JSON.stringify(session.answers)))) instance.data = local.answers
      } catch {
        /* Server draft remains available. */
      }
      // A draft may still hold an answer whose quota has been used up since.
      for (const [name, reasons] of Object.entries(props.disabledChoices ?? {})) {
        if (String(instance.getValue(name)) in reasons) instance.clearValue(name)
      }
      lastAnswers = JSON.parse(JSON.stringify(instance.data))
      instance.onValueChanged.add((sender) => queueDraft(JSON.parse(JSON.stringify(sender.data))))
      if (JSON.stringify(instance.data) !== JSON.stringify(session.answers)) queueDraft(lastAnswers)
    }
    if (activity?.helpRequestId && (activity.helpPhase === 'reflection' || activity.helpPhase === 'action')) {
      const question = activity.helpPhase === 'reflection' ? 'support_need' : 'next_action'
      const expected = question === 'support_need' ? 'support_need_4' : 'automatic_feedback'
      instance.onValueChanged.add((_survey, event) => {
        if (event.name === question) emit('tour-answer-change', { question, selected: event.value === expected })
      })
      emit('tour-answer-change', { question, selected: instance.getValue(question) === expected })
    }
    if (answered) {
      instance.data = answered.answers
      instance.readOnly = true
    }
    instance.onComplete.add((sender) => {
      if (props.localDefinition && props.mode === 'preview') {
        const response: SurveyResponse = { id: 'preview', surveyId: props.surveyId, version: 0, versionId: 'local-preview', userId: '', answers: JSON.parse(JSON.stringify(sender.data)), isTest: true, createdAt: new Date().toISOString() }
        completed.value = response
        emit('completed', response)
        return
      }
      pendingAnswers.value = JSON.parse(JSON.stringify(sender.data))
      void submit()
    })
    model.value = instance
    if (activity?.helpRequestId && activity.helpPhase === 'reflection') {
      emit('question-change', instance.currentSingleQuestion?.name ?? null)
    }
  } catch (e) {
    if (current === generation) error.value = surveyError(e)
  } finally {
    if (current === generation) loading.value = false
  }
}
// Parent renders create a new activity object; reload only if its IDs change.
watch([() => props.surveyId, () => props.versionId, () => props.mode, () => props.localDefinition, () => props.activity?.runId, () => props.activity?.stepId, () => props.activity?.phase, () => props.activity?.helpRequestId, () => props.activity?.helpPhase], load, { immediate: true })
onBeforeUnmount(() => {
  clearTimeout(draftTimer)
  if (props.activity && !completed.value) appendDraft()
  generation++
  model.value?.dispose()
})
</script>

<style scoped>
.survey-renderer { width: 100%; min-width: 0; }
:deep(.survey-choice-disabled), :deep(.survey-choice-disabled *) { cursor: not-allowed; }
:deep(.survey-choice-disabled .sd-item__control-label) { opacity: 0.45; }
/* The disabled input would swallow the pointer events that open the explanation. */
:deep(.survey-choice-disabled input) { pointer-events: none; }
:deep(.survey-choice-reason) { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
/* SurveyJS renders the label text as a block, which would wrap below the icon. */
:deep(.sd-item__control-label:has(> .survey-choice-icon)) { display: flex; align-items: flex-start; }
:deep(.survey-choice-with-hint) { display: flex; align-items: center; }
:deep(.survey-choice-with-hint .sd-selectbase__label) { flex: 1; min-width: 0; }
.survey-choice-hint { display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; flex-shrink: 0; border-radius: 50%; cursor: help; }
.survey-choice-hint:focus-visible { outline: 2px solid rgb(var(--v-theme-info)); outline-offset: 2px; }
:deep(.sd-rating fieldset) { flex-wrap: wrap; }
:deep(.survey-example-images) { display: flex; align-items: flex-start; gap: 16px; margin-bottom: 24px; }
:deep(.survey-example-image) { flex: 0 1 auto; min-width: 0; margin: 0; }
:deep(.survey-example-image img) { display: block; max-width: 100%; height: auto; }
:deep(.survey-example-image figcaption) { margin-top: 8px; font-size: 0.875rem; color: var(--sjs-general-forecolor-light, #909090); }
@media (max-width: 600px) {
  :deep(.survey-example-images) { flex-direction: column; }
}
:deep(.survey-rating-five .sd-rating.sd-rating--labels-bottom fieldset) {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px clamp(4px, 2vw, 24px);
  width: min(100%, 40rem);
  box-sizing: border-box;
  padding-bottom: 0;
}
:deep(.survey-rating-five .sd-rating--labels-bottom .sd-rating__item) {
  grid-row: 1;
  justify-self: center;
  min-width: 0;
  max-width: 100%;
}
:deep(.survey-rating-five .sd-rating.sd-rating--labels-bottom fieldset .sd-rating__min-text),
:deep(.survey-rating-five .sd-rating.sd-rating--labels-bottom fieldset .sd-rating__max-text) {
  position: static;
  grid-row: 2;
  white-space: normal;
  overflow-wrap: anywhere;
  min-width: 0;
}
:deep(.survey-rating-five .sd-rating--labels-bottom .sd-rating__min-text) { grid-column: 1 / 3; }
:deep(.survey-rating-five .sd-rating--labels-bottom .sd-rating__max-text) {
  grid-column: 4 / -1;
  text-align: right;
}
:deep(.survey-radio-scale .sd-selectbase) {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px clamp(4px, 2vw, 24px);
  width: min(100%, 40rem);
  min-width: 0;
}
:deep(.survey-radio-scale .sd-item:nth-of-type(-n+5)) {
  width: min(100%, var(--sjs2-size-x600, 48px));
  min-width: 0;
  justify-self: center;
  padding: 0;
  margin: 0;
}
:deep(.survey-radio-scale .sd-item:nth-of-type(-n+5) .sd-selectbase__label) {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  width: 100%;
  aspect-ratio: 1;
  box-sizing: border-box;
  border: 0;
  box-shadow: var(--sjs2-border-effect-surface-default, inset 0 0 0 1px #ddd);
  border-radius: 50%;
}
:deep(.survey-radio-scale .sd-item:nth-of-type(-n+5) .sd-item__decorator) { display: none; }
:deep(.survey-radio-scale .sd-item:nth-of-type(-n+5) .sd-item__control-label) {
  margin: 0;
  width: 100%;
  text-align: center;
}
:deep(.survey-radio-scale .sd-item:nth-of-type(-n+5) .sd-selectbase__label:has(input:checked)) {
  background: var(--sjs2-color-bg-brand-primary, #19b394);
  box-shadow: none;
}
:deep(.survey-radio-scale .sd-item:nth-of-type(-n+5) .sd-selectbase__label:has(input:checked) .sd-item__control-label) {
  color: var(--sjs2-color-fg-brand-on-primary, #fff);
  font-weight: 600;
}
:deep(.survey-radio-scale .sd-item:nth-of-type(-n+5) .sd-selectbase__label:has(input:focus-visible)) {
  outline: 2px solid var(--sjs2-color-bg-brand-primary, #19b394);
  outline-offset: 3px;
}
:deep(.survey-radio-scale .sd-item:nth-of-type(n+6)) { grid-column: 1 / -1; }
:deep(.survey-radio-scale .sd-selectbase::before),
:deep(.survey-radio-scale .sd-selectbase::after) {
  grid-row: 2;
  color: var(--sjs-general-forecolor-light, #909090);
  white-space: normal;
  overflow-wrap: anywhere;
}
:deep(.survey-radio-scale .sd-selectbase::before) {
  content: var(--survey-scale-min-label, none);
  grid-column: 1 / 3;
}
:deep(.survey-radio-scale .sd-selectbase::after) {
  content: var(--survey-scale-max-label, none);
  grid-column: 4 / -1;
  text-align: right;
}
/* "Cannot judge" is a sixth circle beside the scale, with its label below. */
:deep(.survey-radio-scale--cannot-judge .sd-selectbase) {
  --survey-scale-circle: 48px;
  grid-template-columns: repeat(5, minmax(0, 1fr)) minmax(5rem, 1fr);
  grid-template-rows: auto 1fr;
  width: min(100%, 48rem);
}
:deep(.survey-radio-scale--cannot-judge .sd-selectbase::after) { grid-column: 4 / 6; }
:deep(.survey-radio-scale--cannot-judge.survey-radio-scale .sd-item:nth-of-type(-n+5)) {
  width: min(100%, var(--survey-scale-circle));
}
:deep(.survey-radio-scale--cannot-judge.survey-radio-scale .sd-item:nth-of-type(6)) {
  grid-area: 1 / 6 / 3 / 7;
  justify-content: center;
  min-width: 0;
  padding: 0;
  margin: 0;
}
:deep(.survey-radio-scale--cannot-judge .sd-item:nth-of-type(6) .sd-selectbase__label) {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 0;
}
:deep(.survey-radio-scale--cannot-judge .sd-item:nth-of-type(6) .sd-item__decorator) {
  width: var(--survey-scale-circle);
  height: var(--survey-scale-circle);
  margin: 0;
  border-radius: 50%;
  background: transparent;
  box-shadow: var(--sjs2-border-effect-surface-default, inset 0 0 0 1px #ddd);
}
:deep(.survey-radio-scale--cannot-judge .sd-item:nth-of-type(6) .sd-item__decorator svg) { display: none; }
:deep(.survey-radio-scale--cannot-judge .sd-item:nth-of-type(6) .sd-selectbase__label:has(input:checked) .sd-item__decorator) {
  background: var(--sjs2-color-bg-brand-primary, #19b394);
  box-shadow: none;
}
:deep(.survey-radio-scale--cannot-judge .sd-item:nth-of-type(6) .sd-selectbase__label:has(input:focus-visible) .sd-item__decorator) {
  outline: 2px solid var(--sjs2-color-bg-brand-primary, #19b394);
  outline-offset: 3px;
}
:deep(.survey-radio-scale--cannot-judge .sd-item:nth-of-type(6) .sd-item__control-label) {
  margin: 0;
  font-size: 0.875rem;
  text-align: center;
}
@media (max-width: 600px) {
  :deep(.survey-radio-scale--cannot-judge .sd-selectbase) { --survey-scale-circle: 36px; }
  :deep(.survey-radio-scale--cannot-judge .sd-selectbase::before),
  :deep(.survey-radio-scale--cannot-judge .sd-selectbase::after),
  :deep(.survey-radio-scale--cannot-judge .sd-item:nth-of-type(6) .sd-item__control-label) { font-size: 0.75rem; line-height: 1.3; }
}
/* Each matrix row becomes its own circle scale: row text above, caption below each circle. */
:deep(.survey-circle-matrix .sd-matrix__table),
:deep(.survey-circle-matrix .sd-matrix__table > tbody) { display: block; width: 100%; }
:deep(.survey-circle-matrix .sd-matrix__table > thead) { display: none; }
:deep(.survey-circle-matrix .sd-matrix__table .sd-matrix__row) {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr)) minmax(10rem, 1.5fr);
  gap: 12px clamp(4px, 2vw, 24px);
  max-width: 56rem;
  padding: 20px 0;
}
:deep(.survey-circle-matrix .sd-matrix) { padding: 0 var(--sd-question-header-padding-inline, 40px); }
:deep(.survey-circle-matrix .sd-matrix > fieldset) { min-width: 0; }
/* SurveyJS cells are 10000px wide, which only a real table layout shrinks. */
:deep(.survey-circle-matrix .sd-matrix__table .sd-matrix__cell) {
  display: block;
  width: auto;
  min-width: 0;
  margin: 0;
  padding: 0;
}
:deep(.survey-circle-matrix .sd-matrix__table .sd-table__cell--row-text) {
  position: static;
  grid-column: 1 / -1;
}
:deep(.survey-circle-matrix .sd-matrix__table .sd-matrix__label) {
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 0;
}
:deep(.survey-circle-matrix .sd-matrix__table .sd-matrix__label .sd-item__decorator) {
  width: 48px;
  height: 48px;
  margin: 0;
  border-radius: 50%;
}
:deep(.survey-circle-matrix .sd-matrix__table .sd-matrix__label:not(.sd-item--error) .sd-item__decorator) {
  background: transparent;
  box-shadow: var(--sjs2-border-effect-surface-default, inset 0 0 0 1px #ddd);
}
:deep(.survey-circle-matrix .sd-matrix__label .sd-item__decorator svg),
:deep(.survey-circle-matrix .sd-matrix__label .sd-matrix__responsive-title) { display: none; }
:deep(.survey-circle-matrix .sd-matrix__table .sd-matrix__row .sd-matrix__label:has(input:checked) .sd-item__decorator) {
  background: var(--sjs2-color-bg-brand-primary, #19b394);
  box-shadow: none;
}
:deep(.survey-circle-matrix .sd-matrix__label:has(input:focus-visible) .sd-item__decorator) {
  outline: 2px solid var(--sjs2-color-bg-brand-primary, #19b394);
  outline-offset: 3px;
}
/* Display only: the stored answers stay the captions. The last column is not part of the scale. */
:deep(.survey-circle-matrix .sd-matrix__row) { counter-reset: scale-point; }
:deep(.survey-circle-matrix .sd-matrix__cell:not(.sd-table__cell--row-text)) { counter-increment: scale-point; }
:deep(.survey-circle-matrix .sd-matrix__cell:not(:last-of-type) .sd-item__decorator::after) {
  content: counter(scale-point);
  color: var(--sjs2-color-component-label-default-text);
}
:deep(.survey-circle-matrix .sd-matrix__cell:not(:last-of-type) .sd-matrix__label:has(input:checked) .sd-item__decorator::after) {
  color: var(--sjs2-color-fg-brand-on-primary, #fff);
  font-weight: 600;
}
:deep(.survey-circle-matrix .sd-matrix__label::after) {
  content: attr(data-caption);
  max-width: 100%;
  font-size: 0.875rem;
  line-height: 1.3;
  text-align: center;
  overflow-wrap: anywhere;
}
@media (max-width: 600px) {
  :deep(.survey-circle-matrix .sd-matrix__table .sd-matrix__row) { grid-template-columns: repeat(5, minmax(0, 1fr)); }
  :deep(.survey-circle-matrix .sd-matrix__table .sd-matrix__label .sd-item__decorator) { width: 36px; height: 36px; }
  :deep(.survey-circle-matrix .sd-matrix__label::after) { font-size: 0.6875rem; }
  :deep(.survey-circle-matrix .sd-matrix__table .sd-matrix__cell:last-of-type) { grid-column: 1 / -1; }
  :deep(.survey-circle-matrix .sd-matrix__table .sd-matrix__cell:last-of-type .sd-matrix__label) {
    flex-direction: row;
    justify-content: flex-start;
  }
  :deep(.survey-circle-matrix .sd-matrix__cell:last-of-type .sd-matrix__label::after) { font-size: 0.875rem; text-align: start; }
}
.survey-introduction {
  line-height: 1.6;
  white-space: pre-line;
}
:deep(.sd-page__description) {
  white-space: pre-line;
}
.preview-data {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.survey-renderer--compact { min-width: 0; }
.survey-renderer--compact :deep(.sd-root-modern) { background: transparent; min-width: 0; }
.survey-renderer--compact :deep(.sd-container-modern),
.survey-renderer--compact :deep(.sd-body),
.survey-renderer--compact :deep(.sd-body--static),
.survey-renderer--compact :deep(.sd-page) { min-width: 0 !important; max-width: 100%; padding: 0 !important; background: transparent; row-gap: 0; }
.survey-renderer--compact :deep(.sd-body > .sv-components-column) { row-gap: 0; }
.survey-renderer--compact :deep(.sd-page__content),
.survey-renderer--compact :deep(.sd-question__container),
.survey-renderer--compact :deep(.sd-question__header-and-content-container) { padding: 0 !important; row-gap: 0; column-gap: 0; }
.survey-renderer--compact :deep(.sd-row) { margin-top: 12px; }
.survey-renderer--compact :deep(.sd-row:first-child) { margin-top: 0; }
.survey-renderer--compact :deep(.sd-question),
.survey-renderer--compact :deep(.sd-question__content),
.survey-renderer--compact :deep(.sd-element--with-frame) { min-width: 0; max-width: 100%; padding: 0; box-shadow: none; border: 0; background: transparent; }
.survey-renderer--compact :deep(.sd-question__header) { padding: 0; margin-bottom: 6px; }
.survey-renderer--compact :deep(.sd-question__title) { font-size: 12px; font-weight: 600; line-height: 1.45; }
.survey-renderer--compact :deep(.sd-item__control-label) { font-size: 12px; line-height: 1.4; }
.survey-renderer--compact :deep(.sd-item__control-label .sv-string-viewer) { overflow: visible; overflow-wrap: anywhere; }
.survey-renderer--compact :deep(.sd-selectbase__label) { padding-block: 5px; }
.survey-renderer--compact :deep(.sd-item) { padding: 0 !important; margin: 0; }
.survey-renderer--compact :deep(.sd-body__navigation) { padding: 8px 0 0; }
.survey-renderer--compact :deep(.sd-btn) { min-height: 30px; padding: 5px 12px; font-size: 12px; line-height: 1.4; box-shadow: none; }
.survey-renderer--compact :deep(.sd-input),
.survey-renderer--compact :deep(.sd-comment__input) { font-size: 12px; line-height: 1.4; }
.survey-renderer--compact :deep(.sd-comment__input) { min-height: 64px; }
</style>
