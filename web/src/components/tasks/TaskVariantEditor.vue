<template>
  <v-dialog :model-value="true" fullscreen persistent no-click-animation :transition="false">
    <v-card class="guide-editor">
      <header class="guide-editor__header">
        <div class="guide-editor__title">
          <h1 class="text-h6 text-truncate">{{ draft.name || 'Variant without a name' }}</h1>
          <div class="text-body-2 text-medium-emphasis text-truncate">Variant of {{ taskName }}</div>
        </div>
        <v-spacer />
        <TourBeacon tour-id="tasks-guided-advanced" />
        <span v-if="blockers.length" class="text-body-2 text-error" role="status">{{ blockers.length === 1 ? blockers[0] : `${blockers.length} things are incomplete.` }}</span>
        <span v-else-if="canSave || canPublish" class="text-body-2 text-medium-emphasis" role="status">{{ canSave ? 'Unsaved changes' : 'Saved, not published yet' }}</span>
        <v-menu location="bottom end">
          <template #activator="{ props: menuProps }">
            <v-btn v-bind="menuProps" prepend-icon="mdi-play" append-icon="mdi-chevron-down" variant="tonal" color="primary-dark" :disabled="!draft.steps.length || blockers.length > 0" :title="draft.steps.length ? undefined : 'Add a step to test it'">Test run</v-btn>
          </template>
          <v-list density="compact">
            <v-list-item title="From the first step" @click="startTest(0)" />
            <v-list-item v-if="index > 0" :title="`From step ${index + 1}`" subtitle="Starts with the model after the steps before" @click="startTest(index)" />
          </v-list>
        </v-menu>
        <v-btn data-tour="guide-save" prepend-icon="mdi-content-save-outline" variant="tonal" color="success" :loading="saving" :disabled="!canSave || blockers.length > 0" @click="saveStep('save')">Save checkpoint</v-btn>
        <v-btn prepend-icon="mdi-tag-outline" variant="tonal" color="medium-gray" :loading="saving" :disabled="!canPublish || blockers.length > 0" @click="saveStep('publish')">Publish…</v-btn>
        <v-btn data-tour="guide-back" prepend-icon="mdi-arrow-left" variant="text" @click="close">Back to task</v-btn>
      </header>
      <v-divider />

      <div class="guide-editor__body">
        <SidebarFrame :width="stepsWidth" side="left" :min-width="STEPS_MIN" :max-width="stepsMax" @update:width="storedStepsWidth = $event">
          <nav class="guide-steps" aria-label="Parts of the variant" data-tour="guide-steps">
            <div class="guide-steps__parts">
              <button type="button" class="guide-part" data-tour="variant-about" :aria-current="selectedId === ABOUT ? 'step' : undefined" @click="select(ABOUT)">
                <v-icon size="18" icon="mdi-text-box-outline" />
                <span><span class="guide-step__text">Goal and task text</span><span class="guide-step__meta">{{ draft.contentHtml === null ? 'Complete task text' : 'Own text' }}</span></span>
              </button>
              <button type="button" class="guide-part" data-tour="variant-start" :aria-current="selectedId === START ? 'step' : undefined" @click="select(START)">
                <v-icon size="18" icon="mdi-vector-square" />
                <span><span class="guide-step__text">Start model</span><span class="guide-step__meta">{{ startSummary }}</span></span>
              </button>
            </div>
            <div v-if="step" class="guide-steps__controls">
              <div class="d-flex align-center">
                <v-btn icon="mdi-chevron-left" size="small" density="comfortable" variant="text" title="Previous step" aria-label="Previous step" :disabled="index === 0" @click="browse(-1)" />
                <h2 class="guide-steps__current">Step {{ index + 1 }} of {{ draft.steps.length }}</h2>
                <v-btn icon="mdi-chevron-right" size="small" density="comfortable" variant="text" title="Next step" aria-label="Next step" :disabled="index === draft.steps.length - 1" @click="browse(1)" />
              </div>
              <div class="d-flex align-center justify-center">
                <v-btn data-tour="guide-insert" icon="mdi-plus" size="small" density="comfortable" variant="tonal" color="primary-dark" class="mr-1" title="Insert step after this one" aria-label="Insert step after this one" @click="insert()" />
                <v-btn icon="mdi-arrow-up" size="small" density="comfortable" variant="text" title="Move step up" aria-label="Move step up" :disabled="index === 0" @click="move(-1)" />
                <v-btn icon="mdi-arrow-down" size="small" density="comfortable" variant="text" title="Move step down" aria-label="Move step down" :disabled="index === draft.steps.length - 1" @click="move(1)" />
                <v-btn icon="mdi-content-copy" size="small" density="comfortable" variant="text" title="Duplicate step" aria-label="Duplicate step" @click="insert(step)" />
                <v-btn icon="mdi-delete-outline" size="small" density="comfortable" variant="text" title="Delete step" aria-label="Delete step" @click="deleteDialog = true" />
              </div>
            </div>
            <div ref="stepList" class="guide-steps__list">
              <draggable :model-value="draft.steps" item-key="id" handle=".guide-step__handle" :animation="150" @update:model-value="reorder">
                <template #item="{ element, index: at }">
                  <div class="guide-step" :class="{ 'guide-step--active': element.id === selectedId }">
                    <span class="guide-step__handle" title="Drag to reorder"><v-icon size="18">mdi-drag-vertical</v-icon></span>
                    <button type="button" class="guide-step__select" :aria-current="element.id === selectedId ? 'step' : undefined" @click="select(element.id)">
                      <span class="guide-step__text">{{ at + 1 }}. {{ summaries[at].text || 'No text yet' }}</span>
                      <span class="guide-step__meta">
                        <v-icon v-if="element.tone !== 'normal'" size="14" :icon="TONE_ICONS[element.tone as GuideTone]" />
                        <span v-if="element.trigger === 'button'">Button “{{ element.button }}”</span>
                        <template v-else>
                          <span>{{ element.feedback === 'hidden' ? 'Checked on request' : 'Checked' }}</span>
                          <span v-if="summaries[at].added" class="guide-step__added">+{{ summaries[at].added }}</span>
                          <span v-if="summaries[at].changed" class="guide-step__changed" title="Given elements to change">~{{ summaries[at].changed }}</span>
                          <span v-if="summaries[at].removed" class="guide-step__removed">−{{ summaries[at].removed }}</span>
                        </template>
                        <v-icon v-if="summaries[at].blocking" size="16" color="error" icon="mdi-alert-circle-outline" title="Incomplete" />
                        <v-icon v-else-if="summaries[at].advice" size="16" color="warning" icon="mdi-alert-outline" title="Please review" />
                      </span>
                    </button>
                  </div>
                </template>
              </draggable>
              <div v-if="!draft.steps.length" class="pa-3">
                <p class="text-body-2 text-medium-emphasis mb-3">The pirate leads learners through the task step by step. Each step has a speech bubble and waits for a drawing or a button.</p>
                <v-btn data-tour="guide-add-first" variant="tonal" color="primary-dark" prepend-icon="mdi-plus" @click="insert()">Add first step</v-btn>
                <p class="text-caption text-medium-emphasis mt-3 mb-0">Without steps, learners work on their own and the evaluation compares with the sample solution.</p>
              </div>
              <v-btn v-else-if="!step" variant="text" size="small" prepend-icon="mdi-plus" class="mt-1" @click="insert()">Add step at the end</v-btn>
            </div>
          </nav>
        </SidebarFrame>

        <section v-if="selectedId === ABOUT" class="variant-about" aria-label="Goal and task text">
          <v-text-field :model-value="draft.name" label="Name" hint="Only administrators see it, e.g. when they assign the variant to a learning path." persistent-hint density="compact" variant="outlined" maxlength="256" :error-messages="draft.name.trim() ? [] : ['Enter a name.']" @update:model-value="set({ ...draft, name: $event })" />
          <v-textarea :model-value="draft.learningGoal" label="Learning goal (optional)" hint="What should learners practise with this variant? Helps to compare the variants of a task." persistent-hint rows="2" auto-grow density="compact" variant="outlined" maxlength="2000" @update:model-value="set({ ...draft, learningGoal: $event })" />
          <div>
            <h2 class="text-subtitle-1 mb-1">Task text</h2>
            <v-btn-toggle :model-value="draft.contentHtml === null ? 'complete' : 'own'" mandatory density="compact" variant="outlined" color="primary-dark" aria-label="Task text of this variant" @update:model-value="setTextSource">
              <v-btn value="complete">Complete task text</v-btn>
              <v-btn value="own">Own text</v-btn>
            </v-btn-toggle>
            <p class="text-body-2 text-medium-emphasis mt-2 mb-2">{{ draft.contentHtml === null ? 'Learners read the text of the task. Changes there apply here as well.' : 'Only for this variant. Highlight or link terms in all or some sentences, leave one out, or describe what has changed; the complete text of the task stays as it is.' }}</p>
            <TaskRichEditor :key="String(draft.contentHtml === null)" :model-value="draft.contentHtml ?? content.data.contentHtml" :readonly="draft.contentHtml === null" :element-options="elementOptions" :connection-options="connectionOptions" class="variant-about__text" @update:model-value="setOwnText" />
            <v-switch v-if="draft.steps.length" :model-value="draft.showText" label="Show this text next to the steps" density="compact" color="primary" hide-details class="mt-2" @update:model-value="set({ ...draft, showText: Boolean($event) })" />
            <p v-if="draft.steps.length && !draft.showText" class="text-caption text-medium-emphasis mb-0">It appears once learners have finished the steps.</p>
          </div>
        </section>

        <section v-else class="guide-canvas" :aria-label="selectedId === START ? 'Start model' : 'Expected drawing'" data-tour="guide-canvas">
          <div class="guide-canvas__hint">
            <template v-if="selectedId === START">{{ draft.startModel ? 'This is what learners find. Take something away, change it or build in errors; the steps keep what they expect.' : 'Learners start with an empty canvas.' }}</template>
            <template v-else-if="step?.trigger === 'auto'">Draw how the model looks <strong>after</strong> this step. New and deleted elements also apply to all later steps.</template>
            <template v-else-if="step">This step has a button and expects no drawing. The canvas shows the state before it.</template>
            <v-spacer />
            <v-switch v-if="step" v-model="previewVisible" data-tour="guide-preview" label="Pirate preview" density="compact" color="primary" hide-details />
          </div>
          <div class="guide-canvas__drawing">
            <DrawingCanvas ref="canvas" :allow-edit="canDraw" :languages="canvasLanguages" :language-connections="connections" :connection-groups="connectionGroups" :language-syntax="syntax" :autonomy-mode="step?.validation.mode ?? 'free'" :ignore-incomplete="!step?.validation.reportIncomplete" lock-autonomy-mode @update:model="onCanvasChange">
              <template v-if="selectedId === START && !draft.startModel" #canvas-top-right>
                <v-card class="pa-4" max-width="380">
                  <p class="mb-3">Give learners a model to change, complete, continue or check.</p>
                  <div class="d-flex flex-column ga-2">
                    <v-btn color="primary" variant="flat" prepend-icon="mdi-content-copy" :disabled="!solutionXml" @click="setStart(solutionXml!)">Copy the sample solution</v-btn>
                    <v-btn v-if="firstChecked >= 0" variant="tonal" prepend-icon="mdi-content-copy" @click="setStart(stepXml(draft, firstChecked))">Copy the drawing of step {{ firstChecked + 1 }}</v-btn>
                    <v-btn variant="text" prepend-icon="mdi-pencil-outline" @click="setStart(EMPTY_REFERENCE)">Draw it myself</v-btn>
                  </div>
                  <p v-if="!solutionXml" class="text-caption text-medium-emphasis mt-2 mb-0">The task has no sample solution yet.</p>
                </v-card>
              </template>
              <template v-if="step && previewVisible" #[previewSlot]>
                <PirateGuide v-model:placement="placement" :guide="preview" :completing="false" />
              </template>
            </DrawingCanvas>
          </div>
        </section>

        <SidebarFrame v-if="selectedId === START && draft.startModel" :width="settingsWidth" side="right" :min-width="SETTINGS_MIN" :max-width="settingsMax" @update:width="storedSettingsWidth = $event">
          <section class="guide-settings" aria-label="Start model settings">
            <v-alert v-for="problem in startProblems" :key="problem" type="warning" variant="tonal" density="compact">{{ problem }}</v-alert>
            <div data-tour="variant-protect">
              <v-switch :model-value="draft.startModel.protected" label="Protect given elements" density="compact" color="primary" hide-details @update:model-value="set({ ...draft, startModel: { ...draft.startModel!, protected: Boolean($event) } })" />
              <p class="text-caption text-medium-emphasis mb-0">{{ draft.startModel.protected ? 'Learners can move and connect them, but not rename or delete them.' : 'Learners can change and delete them, and restore them at any time.' }}</p>
            </div>
            <div data-tour="variant-work">
              <h3 class="text-subtitle-2 mb-1">What learners have to do</h3>
              <template v-if="work.changes">
                <template v-for="group in workGroups" :key="group.title">
                  <h4 v-if="group.rows.length" class="text-body-2 font-weight-medium mt-2"><span :class="group.class">{{ group.sign }}{{ group.rows.length }}</span> {{ group.title }}</h4>
                  <div v-for="row in group.rows" :key="row.id" class="guide-expected">
                    <button type="button" class="guide-expected__name" :title="row.onCanvas ? 'Show on the canvas' : undefined" :disabled="!row.onCanvas" @click="showOnCanvas(row.id)">
                      <span class="text-truncate">{{ row.label }}</span>
                      <span class="text-caption text-medium-emphasis">{{ row.type }}</span>
                    </button>
                  </div>
                </template>
                <p v-if="!changeCount(work.changes)" class="text-body-2 mb-0">Nothing yet. The start model already is the goal.</p>
              </template>
              <p v-else class="text-body-2 mb-0">Add a step or a sample solution to see the difference.</p>
              <p class="text-caption text-medium-emphasis mt-2 mb-0">Compared with {{ draft.steps.some((row) => row.trigger === 'auto') ? 'the last checked step' : 'the sample solution' }}. Given elements that stay as they are do not count as achievement.</p>
            </div>
            <div class="d-flex flex-column align-start ga-1">
              <v-btn v-if="solutionXml" size="small" variant="text" prepend-icon="mdi-restore" @click="startDialog = 'reset'">Start over from the sample solution</v-btn>
              <v-btn size="small" variant="text" prepend-icon="mdi-delete-outline" @click="startDialog = 'remove'">Remove start model</v-btn>
            </div>
          </section>
        </SidebarFrame>

        <SidebarFrame v-if="step" :width="settingsWidth" side="right" :min-width="SETTINGS_MIN" :max-width="settingsMax" @update:width="storedSettingsWidth = $event">
          <section class="guide-settings" aria-label="Step settings" data-tour="guide-settings">
            <v-alert v-for="problem in problems.blocking" :key="problem" type="error" variant="tonal" density="compact">{{ problem }}</v-alert>
            <v-alert v-for="problem in problems.advice" :key="problem" type="warning" variant="tonal" density="compact">{{ problem }}</v-alert>

            <div data-tour="guide-text">
              <v-btn-toggle v-model="textPart" mandatory density="compact" variant="outlined" color="primary-dark" class="guide-settings__toggle" aria-label="Text to edit">
                <v-btn value="html">Speech bubble</v-btn>
                <v-btn value="hint" :append-icon="step.hint ? 'mdi-check' : undefined">Hint</v-btn>
                <v-btn value="success" :append-icon="step.success ? 'mdi-check' : undefined" :disabled="step.trigger === 'button'">Praise</v-btn>
              </v-btn-toggle>
              <TaskRichEditor :key="`${step.id}:${textPart}`" compact :model-value="step[textPart] ?? '<p></p>'" :placeholder="TEXT_PLACEHOLDERS[textPart]" :element-options="elementOptions" :connection-options="connectionOptions" class="mt-2" @update:model-value="setText" />
              <p class="text-caption text-medium-emphasis mt-1 mb-0">{{ TEXT_HINTS[textPart] }}</p>
            </div>

            <v-select data-tour="guide-tone" :model-value="step.tone" :items="TONES" label="Kind of message" class="guide-settings__tone" density="compact" variant="outlined" hide-details @update:model-value="patch({ tone: $event })" />

            <div data-tour="guide-continue">
              <h3 class="text-subtitle-2 mb-1">Learners continue when</h3>
              <v-btn-toggle :model-value="step.trigger" mandatory density="compact" variant="outlined" color="primary-dark" class="guide-settings__toggle" aria-label="Learners continue when" @update:model-value="setTrigger">
                <v-btn value="auto">the drawing matches</v-btn>
                <v-btn value="button">they press a button</v-btn>
              </v-btn-toggle>
              <v-text-field v-if="step.trigger === 'button'" :model-value="step.button" label="Button label" density="compact" variant="outlined" maxlength="60" hide-details class="mt-3" @update:model-value="patch({ button: $event })" />
              <template v-else>
                <p class="text-body-2 mt-2 mb-1">{{ expectedSummary }}</p>
                <p v-if="gap" class="text-caption text-medium-emphasis mb-1">The variant ends here, {{ gap }} {{ gap === 1 ? 'part' : 'parts' }} away from the complete solution.</p>
                <v-btn v-if="solutionXml" data-tour="guide-from-solution" size="small" variant="tonal" prepend-icon="mdi-format-list-checks" class="mb-1" @click="openParts">Choose from the solution</v-btn>
                <div v-for="row in expectedRows" :key="row.cell.cellId" class="guide-expected">
                  <button type="button" class="guide-expected__name" title="Show on the canvas" @click="showOnCanvas(row.cell.cellId)">
                    <span class="text-truncate">{{ row.label }}</span>
                    <span class="text-caption text-medium-emphasis">{{ row.type }}<template v-if="row.isNew"> · new</template></span>
                  </button>
                  <v-checkbox :model-value="row.cell.anyLabel" label="Any name" density="compact" hide-details class="flex-grow-0" :aria-label="`Accept any name for ${row.label}`" @update:model-value="setAnyLabel(row.cell.cellId, Boolean($event))" />
                </div>
                <v-btn v-if="hiddenRows || showAll" size="small" variant="text" class="px-1" @click="showAll = !showAll">{{ showAll ? 'Show fewer elements' : `Show ${hiddenRows} from earlier steps` }}</v-btn>
                <v-switch :model-value="step.allowExtras" label="Allow additional elements" density="compact" color="primary" hide-details @update:model-value="patch({ allowExtras: Boolean($event) })" />
                <p class="text-caption text-medium-emphasis mb-0">{{ draft.startModel ? 'Given elements that do not belong in the model always have to go.' : 'Switch this off if learners have to remove something.' }}</p>
              </template>
            </div>

            <div v-if="step.trigger === 'auto'" data-tour="guide-feedback">
              <h3 class="text-subtitle-2 mb-1">If something is wrong</h3>
              <v-btn-toggle :model-value="step.feedback" mandatory density="compact" variant="outlined" color="primary-dark" class="guide-settings__toggle" aria-label="Feedback if something is wrong" @update:model-value="patch({ feedback: $event })">
                <v-btn value="full">Say what</v-btn>
                <v-btn value="hidden">Only that</v-btn>
              </v-btn-toggle>
              <p class="text-caption text-medium-emphasis mt-1 mb-0">{{ step.feedback === 'hidden' ? 'The pirate only says that there is still a mistake, never what or where. It checks when learners press “Prüfen”.' : 'The pirate names the element and checks by itself while learners draw.' }}</p>
            </div>

            <div data-tour="guide-syntax">
              <h3 class="text-subtitle-2 mb-1">Syntax check during this step</h3>
              <AutonomyControls :mode="step.validation.mode" @update:mode="patch({ validation: { ...step.validation, mode: $event } })" />
              <v-switch :model-value="step.validation.reportIncomplete" label="Report missing connections" density="compact" color="primary" hide-details :disabled="step.validation.mode === 'free'" @update:model-value="patch({ validation: { ...step.validation, reportIncomplete: Boolean($event) } })" />
            </div>
          </section>
        </SidebarFrame>
      </div>
    </v-card>

    <SolutionPartsDialog v-if="partsOpen && solutionXml && step" :title="`Step ${index + 1}: parts of the solution`" :solution-xml="solutionXml" :selected="step.cells.map((cell) => cell.cellId)" :type-names="typeNames" @apply="applyParts" @close="partsOpen = false" />

    <v-dialog :model-value="Boolean(startDialog)" max-width="480" @update:model-value="!$event && (startDialog = null)">
      <v-card>
        <v-card-title>{{ startDialog === 'remove' ? 'Remove start model?' : 'Start over from the sample solution?' }}</v-card-title>
        <v-card-text>{{ startDialog === 'remove' ? 'Learners will start with an empty canvas. The steps are kept.' : 'Your changes to the start model are replaced by a copy of the sample solution. The steps are kept.' }}</v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="startDialog = null">Cancel</v-btn><v-btn color="error" @click="confirmStart">{{ startDialog === 'remove' ? 'Remove' : 'Replace' }}</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <TaskGuideTest v-if="testStart !== null" :key="testRun" :task-id="taskId" :content="content" :variant="draft" :packaged-languages="languages" :start-index="testStart" @restart="testRun++" @close="testStart = null" />

    <v-dialog v-model="deleteDialog" max-width="480">
      <v-card>
        <v-card-title>Delete step {{ index + 1 }}</v-card-title>
        <v-card-text>The text of this step is deleted. Its drawing is kept in the steps that also expect it.</v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="deleteDialog = false">Cancel</v-btn><v-btn color="error" @click="removeStep">Delete</v-btn></v-card-actions>
      </v-card>
    </v-dialog>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import { useLocalStorage, useTimeoutFn, useWindowSize } from '@vueuse/core'
import type { Graph } from '@maxgraph/core'
import draggable from 'vuedraggable'
import DrawingCanvas from '@/components/modeling/canvas/DrawingCanvas.vue'
import AutonomyControls from '@/components/modeling/controls/AutonomyControls.vue'
import SidebarFrame from '@/components/modeling/sidebars/SidebarFrame.vue'
import PirateGuide from '@/components/learningPaths/PirateGuide.vue'
import SolutionPartsDialog from './SolutionPartsDialog.vue'
import TaskGuideTest from './TaskGuideTest.vue'
import TaskRichEditor from './TaskRichEditor.vue'
import TourBeacon from '@/components/tours/TourBeacon.vue'
import { buildTaskConnectionOptions, buildTaskElementOptions } from './taskEditorExtensions'
import { provideModelFileContext } from '@/composables/useModelFileContext'
import type { PirateGuide as PirateGuideState } from '@/composables/usePirateGuide'
import type { GuideStep, GuideTone } from '@/services/learningPaths'
import type { JsonObject } from '@/services/api/types/common'
import type { TaskGuideStep, TaskVariant } from '@/services/api/types/guide'
import type { TaskVersionContent } from '@/services/api/types/task'
import type { PackagedLanguage } from '@/utils/modelPackage'
import { applyCanvas, EMPTY_REFERENCE, guideElements, newStep, plainText, pruned, shownCells, stepXml, withAnyLabel } from '@/utils/taskGuide'
import { changeCount, contents, releaseBlockers, solutionGap, stepChanges, stepProblems, variantBlockers, variantWork, withSolutionCells, withStart } from '@/utils/taskVariants'

const props = defineProps<{ variant: TaskVariant; solutionXml: string | null; initialPart?: string; languages: PackagedLanguage[]; taskId: string; content: TaskVersionContent; taskName: string; saving: boolean; canSave: boolean; canPublish: boolean }>()
const emit = defineEmits<{ 'update:variant': [variant: TaskVariant]; save: []; publish: []; close: [] }>()

type TextPart = 'html' | 'hint' | 'success'
const TONE_ICONS: Record<GuideTone, string> = { normal: '', note: 'mdi-information-outline', tip: 'mdi-lightbulb-on-outline', important: 'mdi-star-outline', attention: 'mdi-alert-outline' }
const TONES = [
  { title: 'Plain', value: 'normal' },
  { title: 'Note (“Hinweis”)', value: 'note' },
  { title: 'Tip (“Tipp”)', value: 'tip' },
  { title: 'Important (“Wichtig”)', value: 'important' },
  { title: 'Attention (“Achtung”)', value: 'attention' }
]
const TEXT_PLACEHOLDERS: Record<TextPart, string> = { html: 'What does the pirate say?', hint: 'No hint', success: 'No praise of its own' }
const TEXT_HINTS: Record<TextPart, string> = {
  html: 'Select text to link it to a model element. Learners can drag linked elements from the bubble.',
  hint: 'Optional. Learners can open it at any time; the pirate offers it when a mistake repeats.',
  success: 'Optional. Without text, a short praise appears and the next step follows by itself. With text, the pirate waits for “Weiter”.'
}

// The props only follow after the next update, so consecutive changes work on the local state.
const draft = shallowRef<TaskVariant>(props.variant)
const set = (variant: TaskVariant) => {
  draft.value = variant
  emit('update:variant', variant)
}
// The two parts that are no steps
const ABOUT = '@about'
const START = '@start'
const selectedId = ref(props.initialPart ?? ABOUT)
const index = computed(() => draft.value.steps.findIndex((row) => row.id === selectedId.value))
const step = computed<TaskGuideStep | null>(() => draft.value.steps[index.value] ?? null)
const textPart = ref<TextPart>('html')
const showAll = ref(false)
const deleteDialog = ref(false)
const testStart = ref<number | null>(null)
const testRun = ref(0)
const startTest = (at: number) => {
  flush()
  if (!blockers.value.length) testStart.value = at
}

const patch = (changes: Partial<TaskGuideStep>) => set({ ...draft.value, steps: draft.value.steps.map((row) => (row.id === selectedId.value ? { ...row, ...changes } : row)) })
const setText = (html: string) => patch(textPart.value === 'html' ? { html } : { [textPart.value]: plainText(html) ? html : null })
const setAnyLabel = (cellId: string, anyLabel: boolean) => set(withAnyLabel(draft.value, index.value, cellId, anyLabel))

const firstChecked = computed(() => draft.value.steps.findIndex((row) => row.trigger === 'auto'))

// Goal and task text
let parkedText: string | null = null
const setTextSource = (source: string) => {
  if ((source === 'own') === (draft.value.contentHtml !== null)) return
  if (source === 'complete') parkedText = draft.value.contentHtml
  set({ ...draft.value, contentHtml: source === 'own' ? parkedText ?? props.content.data.contentHtml : null })
}
const setOwnText = (html: string) => {
  if (draft.value.contentHtml !== null) set({ ...draft.value, contentHtml: html })
}

// Start model
const startDialog = ref<'reset' | 'remove' | null>(null)
const setStart = (xml: string) => {
  set(withStart(draft.value, xml))
  loadCanvas()
  void nextTick(() => canvas.value?.fitToWindow())
}
const confirmStart = () => {
  captureTimer.stop()
  if (startDialog.value === 'remove') {
    set({ ...draft.value, startModel: null })
    loadCanvas()
  } else if (props.solutionXml) setStart(props.solutionXml)
  startDialog.value = null
}
const work = computed(() => variantWork(draft.value, props.solutionXml))
const startSummary = computed(() => {
  if (!draft.value.startModel) return 'Empty canvas'
  return `${work.value.given} given${draft.value.startModel.protected ? ' · protected' : ''}`
})
const startProblems = computed(() => releaseBlockers(draft.value, props.solutionXml).filter((problem) => !blockers.value.includes(problem)))
const workGroups = computed(() => {
  const given = guideElements(draft.value.startModel?.xml ?? EMPTY_REFERENCE)
  const goal = new Map([...(props.solutionXml ? guideElements(props.solutionXml) : []), ...elements.value])
  const changes = work.value.changes
  const named = (id: string, from: typeof given) => {
    const element = from.get(id)
    const label = !element?.connection ? element?.label : `${from.get(element.source)?.label || '…'} → ${from.get(element.target)?.label || '…'}`
    const type = typeNames.value.get(element?.type ?? '') ?? element?.type ?? ''
    return { id, label: label || type, type, onCanvas: given.has(id) }
  }
  return [
    { title: 'to change', sign: '~', class: 'guide-step__changed', rows: (changes?.changed ?? []).map((id) => {
      const before = named(id, given)
      const after = named(id, goal)
      return { ...before, label: before.label === after.label ? before.label : `${before.label} ⇒ ${after.label}`, type: before.type === after.type ? before.type : `${before.type} ⇒ ${after.type}` }
    }) },
    { title: 'to add', sign: '+', class: 'guide-step__added', rows: (changes?.added ?? []).map((id) => named(id, goal)) },
    { title: 'to remove', sign: '−', class: 'guide-step__removed', rows: (changes?.removed ?? []).map((id) => named(id, given)) }
  ]
})

// Parts of the complete solution that a step expects
const partsOpen = ref(false)
const openParts = () => {
  flush()
  partsOpen.value = true
}
const applyParts = (ids: string[]) => {
  partsOpen.value = false
  if (!props.solutionXml) return
  set(withSolutionCells(draft.value, index.value, props.solutionXml, new Set(ids)))
  loadCanvas()
  void nextTick(() => canvas.value?.fitToWindow())
}

/** Lets the guided tour fill in an example speech bubble; changes must go through the editor's own draft. */
defineExpose({
  select: (part: string) => select(part),
  writeText: (html: string) => {
    textPart.value = 'html'
    setText(html)
  }
})

// Both sidebars can be resized as long as the canvas keeps enough room.
const STEPS_MIN = 200
const SETTINGS_MIN = 300
const CANVAS_MIN = 420
const { width: windowWidth } = useWindowSize()
const storedStepsWidth = useLocalStorage('task-guide-steps-width', 260)
const storedSettingsWidth = useLocalStorage('task-guide-settings-width', 380)
const settingsMax = computed(() => Math.max(SETTINGS_MIN, windowWidth.value - CANVAS_MIN - STEPS_MIN))
const settingsWidth = computed(() => Math.min(storedSettingsWidth.value, settingsMax.value))
const stepsMax = computed(() => Math.max(STEPS_MIN, windowWidth.value - CANVAS_MIN - (step.value ? settingsWidth.value : 0)))
const stepsWidth = computed(() => Math.min(storedStepsWidth.value, stepsMax.value))

// Canvas
const canvas = ref<{ graph?: Graph; serializeModel: () => JsonObject; loadPersistedModel: (data: JsonObject) => void; resetUndoHistory: () => void; fitToWindow: () => void } | null>(null)
const canDraw = computed(() => (selectedId.value === START ? Boolean(draft.value.startModel) : step.value?.trigger === 'auto'))
let baseline = draft.value
let loadingCanvas = false
let loads = 0
const captureTimer = useTimeoutFn(() => capture(), 250, { immediate: false })
const capture = () => {
  if (!canvas.value) return
  if (selectedId.value === START && draft.value.startModel) set(withStart(draft.value, String(canvas.value.serializeModel().xml ?? '')))
  else if (step.value) set(applyCanvas(baseline, draft.value, selectedId.value, String(canvas.value.serializeModel().xml ?? '')))
}
const flush = () => {
  if (!captureTimer.isPending.value) return
  captureTimer.stop()
  capture()
}
const onCanvasChange = () => {
  if (!loadingCanvas && canDraw.value) captureTimer.start()
}
const loadCanvas = () => {
  const view = canvas.value
  if (!view) return
  captureTimer.stop()
  baseline = draft.value
  loadingCanvas = true
  try {
    view.loadPersistedModel({ xml: step.value ? stepXml(baseline, index.value) : draft.value.startModel?.xml ?? EMPTY_REFERENCE })
    // New IDs must not repeat those of elements that only other parts show.
    if (view.graph) view.graph.getDataModel().prefix = `g${Date.now().toString(36)}${loads++}-`
    view.resetUndoHistory()
  } finally {
    loadingCanvas = false
  }
}
watch(canvas, async (view) => {
  if (!view) return
  loadCanvas()
  await nextTick()
  if (step.value || draft.value.startModel) view.fitToWindow()
})
const showOnCanvas = (cellId: string) => {
  const graph = canvas.value?.graph
  const cell = graph?.getDataModel().getCell(cellId)
  if (!graph || !cell) return
  graph.setSelectionCell(cell)
  graph.scrollCellToVisible(cell)
}

// Steps
const stepList = ref<HTMLElement | null>(null)
watch(selectedId, () => stepList.value?.querySelector('[aria-current="step"]')?.scrollIntoView({ block: 'nearest' }), { flush: 'post' })
const browse = (offset: -1 | 1) => select(draft.value.steps[index.value + offset].id)
const select = (id: string) => {
  if (id === selectedId.value) return
  flush()
  selectedId.value = id
  textPart.value = 'html'
  showAll.value = false
  loadCanvas()
}
/** Changes to the list of steps: the canvas starts anew from the result. */
const restructure = (change: (guide: TaskVariant) => TaskVariant, nextId = selectedId.value) => {
  flush()
  set(change(draft.value))
  selectedId.value = nextId
  if (step.value?.trigger === 'button' && textPart.value === 'success') textPart.value = 'html'
  loadCanvas()
}
const insert = (source?: TaskGuideStep) => {
  flush()
  const current = source && draft.value.steps.find((row) => row.id === source.id)
  const at = index.value < 0 ? draft.value.steps.length : index.value + 1
  const added = current ? { ...current, id: globalThis.crypto.randomUUID(), cells: current.cells.map((cell) => ({ ...cell })) } : newStep(shownCells(draft.value, at - 1))
  restructure((guide) => {
    const next = { ...guide, steps: [...guide.steps.slice(0, at), added, ...guide.steps.slice(at)] }
    // With a start model, the first step begins with the whole solution: authors only take away what comes later.
    const goal = props.solutionXml ?? guide.startModel?.xml
    return guide.startModel && goal && !added.cells.length ? withSolutionCells(next, at, goal, new Set(contents(goal).keys())) : next
  }, added.id)
  textPart.value = 'html'
}
const reorder = (steps: TaskGuideStep[]) => restructure((guide) => ({ ...guide, steps: steps.map((row) => guide.steps.find((item) => item.id === row.id)!) }))
const move = (offset: -1 | 1) => {
  const steps = [...draft.value.steps]
  steps.splice(index.value + offset, 0, ...steps.splice(index.value, 1))
  reorder(steps)
}
const removeStep = () => {
  deleteDialog.value = false
  const next = draft.value.steps[index.value + 1] ?? draft.value.steps[index.value - 1]
  restructure((guide) => pruned({ ...guide, steps: guide.steps.filter((row) => row.id !== selectedId.value) }), next?.id ?? START)
}
// Switching back to a check restores what the step expected before.
const parkedCells = new Map<string, TaskGuideStep['cells']>()
const setTrigger = (trigger: TaskGuideStep['trigger']) => {
  flush()
  const current = step.value
  if (!current || current.trigger === trigger) return
  if (trigger === 'button') parkedCells.set(current.id, current.cells)
  restructure((guide) => {
    const known = guideElements(guide.referenceXml)
    const parked = parkedCells.get(current.id) ?? shownCells(guide, index.value)
    const changes: Partial<TaskGuideStep> = trigger === 'button' ? { trigger, cells: [], success: null } : { trigger, cells: parked.filter((cell) => known.has(cell.cellId)) }
    return { ...guide, steps: guide.steps.map((row) => (row.id === current.id ? { ...row, ...changes } : row)) }
  })
}
const saveStep = (action: 'save' | 'publish') => {
  flush()
  if (action === 'save') emit('save')
  else emit('publish')
}
const close = () => {
  flush()
  emit('close')
}

// Overview
const summaries = computed(() =>
  draft.value.steps.map((row, at) => {
    const changes = stepChanges(draft.value, at)
    const problems = stepProblems(draft.value, at, elements.value)
    return { text: plainText(row.html), added: changes.added.length, changed: changes.changed.length, removed: changes.removed.length, blocking: problems.blocking.length > 0, advice: problems.advice.length > 0 }
  })
)
/** Only shown on the last checked step: ending early can be intended. */
const gap = computed(() => {
  if (!step.value || draft.value.steps.slice(index.value + 1).some((row) => row.trigger === 'auto')) return 0
  const changes = solutionGap(draft.value, props.solutionXml)
  return changes ? changeCount(changes) : 0
})
const blockers = computed(() => variantBlockers(draft.value))
const problems = computed(() => (step.value ? stepProblems(draft.value, index.value, elements.value) : { blocking: [], advice: [] }))
const elements = computed(() => guideElements(draft.value.referenceXml))
const typeNames = computed(() => new Map(props.languages.flatMap(({ data }) => [...data.elements.map((element) => [element.type, element.defaultLabel || element.type] as const), ...data.connections.map((connection) => [connection.type, connection.label || connection.type] as const)])))
const allRows = computed(() => {
  const added = step.value ? new Set(stepChanges(draft.value, index.value).added) : new Set<string>()
  const anyNameBefore = new Set(shownCells(draft.value, index.value - 1).filter((cell) => cell.anyLabel).map((cell) => cell.cellId))
  return (step.value?.cells ?? []).flatMap((cell) => {
    const element = elements.value.get(cell.cellId)
    if (!element || element.connection) return []
    const type = typeNames.value.get(element.type) ?? element.type
    return [{ cell, type, label: element.label || type, isNew: added.has(cell.cellId), relevant: added.has(cell.cellId) || cell.anyLabel || anyNameBefore.has(cell.cellId) }]
  })
})
// What the step is about: new elements and those whose name starts to matter.
const relevantRows = computed(() => allRows.value.filter((row) => row.relevant))
const expectedRows = computed(() => (showAll.value ? allRows.value : relevantRows.value))
const hiddenRows = computed(() => allRows.value.length - relevantRows.value.length)
const expectedSummary = computed(() => {
  const connections = (step.value?.cells.length ?? 0) - allRows.value.length
  return `Expected: ${allRows.value.length} ${allRows.value.length === 1 ? 'element' : 'elements'}, ${connections} ${connections === 1 ? 'connection' : 'connections'}`
})

// Modeling languages
const canvasLanguages = computed(() => props.languages.map(({ languageId, name, data }) => ({ ...data, id: languageId, name })))
const connections = computed(() => canvasLanguages.value.flatMap((language) => language.connections))
const syntax = computed(() => canvasLanguages.value.flatMap((language) => language.syntax))
const connectionGroups = computed(() => canvasLanguages.value.map(({ id, name, connections: items }) => ({ id, label: name, connections: items })))
const elementOptions = computed(() => buildTaskElementOptions(canvasLanguages.value))
const connectionOptions = computed(() => buildTaskConnectionOptions(canvasLanguages.value))
// Export and import in the left sidebar work on the drawing of the selected step.
provideModelFileContext({
  disabledReason: computed(() => (canDraw.value ? '' : 'Select the start model or a step that is checked against the drawing.')),
  learningPath: ref(false),
  completionGate: ref(null),
  languages: computed(() => props.languages),
  workspaceLanguages: computed(() => props.languages.map(({ languageId, versionId }) => ({ languageId, versionId }))),
  importModel: async (model) => {
    const unknown = [...guideElements(model.model.xml).values()].filter((element) => !typeNames.value.has(element.type) && !childTypes.value.has(element.type))
    if (unknown.length) throw new Error('The model uses elements of a modeling language that is not selected for this task.')
    canvas.value?.loadPersistedModel({ xml: model.model.xml })
    canvas.value?.fitToWindow()
    captureTimer.start()
    flush()
    loadCanvas()
  }
})
const childTypes = computed(() => {
  const typesOf = (children: { type: string; children?: unknown[] }[]): string[] => children.flatMap((child) => [child.type, ...typesOf((child.children ?? []) as typeof children)])
  return new Set(props.languages.flatMap(({ data }) => data.elements.flatMap((element) => typesOf(element.children ?? []))))
})

// The learner's view of the selected step, with the real component
const previewVisible = ref(true)
const placement = useLocalStorage<'float' | 'footer'>('pirate-guide-placement', 'float')
const previewSlot = computed(() => (placement.value === 'footer' ? 'canvas-footer' : 'canvas-bottom'))
const previewSteps = computed<GuideStep[]>(() => draft.value.steps.map((row, at) => ({ ...row, required: {}, minChanges: 0, done: at < index.value, hintShown: at === index.value && textPart.value === 'hint' })))
const goOn = () => {
  const next = draft.value.steps[index.value + 1]
  if (next) select(next.id)
  else textPart.value = 'html'
}
const praising = computed(() => textPart.value === 'success')
const preview: PirateGuideState = {
  steps: previewSteps,
  step: computed(() => previewSteps.value[index.value] ?? null),
  praise: computed(() => step.value?.success ?? 'Sehr gut!') as unknown as PirateGuideState['praise'],
  message: ref(null),
  offerHint: ref(false),
  checking: ref(false),
  slow: ref(false),
  busy: ref(false),
  offline: ref(false),
  error: ref(''),
  praising,
  waitsForLearner: praising,
  check: async () => {
    if (step.value?.success) textPart.value = 'success'
    else goOn()
  },
  advance: goOn,
  act: async (action) => {
    if (action === 'hint') textPart.value = 'hint'
    else goOn()
    return true
  }
}
</script>

<style scoped>
.guide-editor { display: flex; flex-direction: column; overflow: hidden; }
.guide-editor__header { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; padding: 8px 16px; }
.guide-editor__title { min-width: 0; max-width: 40%; }
.guide-editor__body { display: flex; flex: 1; min-height: 0; }
.guide-steps { display: flex; flex-direction: column; gap: 8px; flex: 1; min-height: 0; padding: 8px 10px 8px 8px; }
.guide-steps__controls { display: flex; flex-direction: column; gap: 4px; flex: none; padding-bottom: 8px; border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.12); }
.guide-steps__parts { display: flex; flex-direction: column; gap: 2px; flex: none; padding-bottom: 8px; border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.12); }
.guide-part { display: flex; align-items: center; gap: 8px; padding: 6px 8px; border-radius: 8px; text-align: left; }
.guide-part:hover { background: rgba(var(--v-theme-on-surface), 0.04); }
.guide-part[aria-current] { background: rgba(var(--v-theme-primary), 0.16); }
.variant-about { display: flex; flex-direction: column; gap: 16px; flex: 1; min-width: 0; min-height: 0; max-width: 960px; overflow-y: auto; padding: 16px 24px 32px; }
.variant-about > * { flex: none; }
.variant-about__text { min-height: 280px; }
.guide-steps__current { flex: 1; min-width: 0; font-size: 16px; font-weight: 500; line-height: 1.3; text-align: center; font-variant-numeric: tabular-nums; }
.guide-steps__list { flex: 1; min-height: 0; overflow-y: auto; }
.guide-step { display: flex; align-items: stretch; border-radius: 8px; }
.guide-step--active { background: rgba(var(--v-theme-primary), 0.16); }
.guide-step__handle { display: flex; align-items: center; flex-shrink: 0; cursor: grab; }
.guide-step__select { flex: 1; min-width: 0; padding: 6px 8px 6px 2px; text-align: left; border-radius: 8px; }
.guide-step__select:hover { background: rgba(var(--v-theme-on-surface), 0.04); }
.guide-step__select:focus-visible, .guide-part:focus-visible, .guide-expected__name:focus-visible { outline: 2px solid rgb(var(--v-theme-primary-dark)); outline-offset: -2px; }
.guide-step__text { display: -webkit-box; overflow: hidden; font-size: 14px; line-height: 1.35; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; }
.guide-step__meta { display: flex; align-items: center; gap: 6px; font-size: 12px; color: rgb(var(--v-theme-medium-gray)); }
.guide-step__added { color: rgb(var(--v-theme-primary-dark)); font-weight: 600; }
.guide-step__changed { color: #6a1b9a; font-weight: 600; }
.guide-step__removed { color: rgb(var(--v-theme-error)); font-weight: 600; }
.guide-canvas { display: flex; flex-direction: column; flex: 1; min-width: 0; min-height: 0; padding: 8px; }
.guide-canvas__hint { display: flex; align-items: center; gap: 4px; min-height: 40px; padding: 0 8px; font-size: 14px; }
.guide-canvas__hint .v-switch { flex: none; margin-left: 12px; }
.guide-canvas__drawing { flex: 1; min-height: 0; }
.guide-settings { display: flex; flex-direction: column; gap: 16px; flex: 1; min-height: 0; overflow-y: auto; padding: 12px 16px 24px; user-select: text; }
/* Vuetify inputs would otherwise fill the remaining height. */
.guide-settings > * { flex: none; }
.guide-settings__tone { width: 100%; max-width: 260px; }
.guide-settings__toggle { display: flex; width: 100%; }
.guide-settings__toggle > .v-btn { flex: 1 1 auto; min-width: 0; padding-inline: 8px; letter-spacing: normal; text-transform: none; }
.guide-expected { display: flex; align-items: center; gap: 8px; }
.guide-expected__name { display: flex; flex-direction: column; flex: 1; min-width: 0; padding: 2px 4px; text-align: left; border-radius: 4px; }
.guide-expected__name:hover { background: rgba(var(--v-theme-on-surface), 0.04); }
</style>
