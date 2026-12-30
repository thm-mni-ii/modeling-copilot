<template>
  <v-dialog :model-value="true" fullscreen persistent no-click-animation :transition="false">
    <v-card class="guide-test">
      <header class="guide-test__header">
        <div>
          <h1 class="text-h6">Test run</h1>
          <div class="text-body-2 text-medium-emphasis">Real checks with the current configuration. Nothing is saved.</div>
        </div>
        <v-spacer />
        <span class="text-body-2" :class="failure ? 'text-error' : 'text-medium-emphasis'" role="status">{{ failure || lastCheck }}</span>
        <v-btn prepend-icon="mdi-auto-fix" variant="tonal" color="primary-dark" :disabled="finished || step?.trigger !== 'auto' || guide.praising.value" title="Replaces your drawing with what this step expects" @click="drawSolution">Draw expected solution</v-btn>
        <v-btn prepend-icon="mdi-restart" variant="text" @click="restart">Restart</v-btn>
        <v-btn prepend-icon="mdi-arrow-left" variant="text" @click="close">Back to editor</v-btn>
      </header>
      <v-divider />
      <div class="guide-test__canvas">
        <DrawingCanvas ref="canvas" :languages="languages" :language-connections="connections" :connection-groups="connectionGroups" :language-syntax="syntax" :autonomy-mode="step?.validation.mode ?? 'free'" :ignore-incomplete="!step?.validation.reportIncomplete" :connection-preview-allowed="content.data.connectionPreviewAllowed ?? false" lock-autonomy-mode :given-marks="given.marks.value" :protected-cell-ids="given.protectedIds.value" @update:model="capture">
          <template v-if="startModel" #canvas-top-right>
            <GivenElementsControl v-model:visible="given.visible.value" :is-protected="startModel.protected" :altered="given.changed.value + given.missing.value" @restore="restoreGiven" />
          </template>
          <template #[slot]>
            <PirateGuide v-if="!finished" v-model:placement="placement" :guide="guide" :completing="false" @finished="finished = true" />
            <v-alert v-else type="success" variant="flat" class="guide-test__finished" role="status">
              <div class="mb-2">Test run completed. Learners would now finish the station.</div>
              <v-btn size="small" variant="outlined" class="mr-2" @click="restart">Restart</v-btn>
              <v-btn size="small" variant="outlined" @click="close">Back to editor</v-btn>
            </v-alert>
          </template>
        </DrawingCanvas>
      </div>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useLocalStorage } from '@vueuse/core'
import type { Graph } from '@maxgraph/core'
import DrawingCanvas from '@/components/modeling/canvas/DrawingCanvas.vue'
import GivenElementsControl from '@/components/modeling/controls/GivenElementsControl.vue'
import PirateGuide from '@/components/learningPaths/PirateGuide.vue'
import { usePirateGuide } from '@/composables/usePirateGuide'
import { provideModelFileContext } from '@/composables/useModelFileContext'
import taskService from '@/services/task/task.service'
import type { GuideCheck, GuideStep } from '@/services/learningPaths'
import type { JsonObject } from '@/services/api/types/common'
import type { TaskVariant } from '@/services/api/types/guide'
import type { TaskVersionContent } from '@/services/api/types/task'
import type { PackagedLanguage } from '@/utils/modelPackage'
import { useGivenElements } from '@/composables/useGivenElements'
import { EMPTY_REFERENCE, guideElements } from '@/utils/taskGuide'
import { changeCount, contents, modelChanges, stateXml } from '@/utils/taskVariants'

const props = defineProps<{ taskId: string; content: TaskVersionContent; variant: TaskVariant; packagedLanguages: PackagedLanguage[]; startIndex: number }>()
const emit = defineEmits<{ restart: []; close: [] }>()

const canvas = ref<{ graph?: Graph; serializeModel: () => JsonObject; loadPersistedModel: (data: JsonObject) => void; resetUndoHistory: () => void; fitToWindow: () => void } | null>(null)
const xml = ref('')
const active = ref(false)
const finished = ref(false)
const failure = ref('')
const lastCheck = ref('')
const done = ref(new Set(props.variant.steps.slice(0, props.startIndex).map((row) => row.id)))
const hinted = ref(new Set<string>())
// The check finishes a step only once the guide asks for the new progress, as on the server.
let fulfilled: string | null = null

const elements = guideElements(props.variant.referenceXml)
// As the server counts them for learners
const startContents = contents(props.variant.startModel?.xml ?? EMPTY_REFERENCE)
const changesOf = props.variant.steps.map((row, at) => (row.trigger === 'auto' ? changeCount(modelChanges(startContents, contents(stateXml(props.variant, at)))) : 0))
const context = computed(() => ({
  guide: {
    completed: props.variant.steps.every((row) => done.value.has(row.id)),
    steps: props.variant.steps.map((row, at): GuideStep => {
      const required: Record<string, number> = {}
      for (const { cellId } of row.cells) {
        const type = elements.get(cellId)?.type
        if (type) required[type] = (required[type] ?? 0) + 1
      }
      const full = row.feedback === 'full'
      return { ...row, required: full ? required : {}, minChanges: full ? changesOf[at] : 0, done: done.value.has(row.id), hintShown: hinted.value.has(row.id) }
    })
  }
}))
const asFailure = (cause: unknown) => {
  const message = (cause as { response?: { data?: { message?: string } } }).response?.data?.message
  failure.value = message ?? 'The check could not be started.'
  return cause
}
const show = (model: string) => {
  canvas.value?.loadPersistedModel({ xml: model })
  // As for learners: a new element never passes for a deleted given one.
  if (canvas.value?.graph) canvas.value.graph.getDataModel().prefix = 'own-'
}
const startModel = computed(() => props.variant.startModel)
const given = useGivenElements(startModel, xml)
const restoreGiven = () => {
  show(given.restored())
  capture()
}
const guide = usePirateGuide(context, active, xml, computed(() => startModel.value?.xml ?? null), {
  start: async (stepId, model, previousIssues) => {
    const startedAt = performance.now()
    failure.value = ''
    const observe = (state: GuideCheck) => {
      if (state.state === 'failed') failure.value = `The check failed (${state.id}).`
      if (state.result) {
        lastCheck.value = `Last check: ${state.result.verdict}, ${state.result.met} of ${state.result.expected} expected parts, ${((performance.now() - startedAt) / 1000).toFixed(1)} s`
        if (state.result.verdict === 'done') fulfilled = stepId
      }
      return state
    }
    try {
      const state = observe((await taskService.startGuideCheck(props.taskId, { ...props.content, data: { ...props.content.data, variants: [props.variant] }, variantId: props.variant.id, guideStepId: stepId, xml: model, previousIssues })).data)
      const poll = async () => {
        try {
          return observe((await taskService.guideCheck(props.taskId, state.id)).data)
        } catch (cause) {
          throw asFailure(cause)
        }
      }
      return { state, poll }
    } catch (cause) {
      throw asFailure(cause)
    }
  },
  act: async (stepId, action) => {
    const target = action === 'hint' ? hinted : done
    target.value = new Set([...target.value, stepId])
  },
  refresh: async () => {
    if (fulfilled) done.value = new Set([...done.value, fulfilled])
    fulfilled = null
  }
})
const step = guide.step

const capture = () => {
  if (canvas.value) xml.value = String(canvas.value.serializeModel().xml ?? '')
}
watch(canvas, async (view) => {
  if (!view) return
  show(stateXml(props.variant, props.startIndex - 1))
  view.resetUndoHistory()
  await nextTick()
  if (props.startIndex || startModel.value) view.fitToWindow()
  capture()
  active.value = true
})
const drawSolution = () => {
  show(stateXml(props.variant, props.variant.steps.findIndex((row) => row.id === step.value?.id)))
  canvas.value?.fitToWindow()
  capture()
}
onBeforeUnmount(() => { active.value = false })
const restart = () => emit('restart')
const close = () => emit('close')

const languages = computed(() => props.packagedLanguages.map(({ languageId, name, data }) => ({ ...data, id: languageId, name })))
const connections = computed(() => languages.value.flatMap((language) => language.connections))
const syntax = computed(() => languages.value.flatMap((language) => language.syntax))
const connectionGroups = computed(() => languages.value.map(({ id, name, connections: items }) => ({ id, label: name, connections: items })))
// Importing in the left sidebar must not reach the drawing of the editor behind.
provideModelFileContext({
  disabledReason: ref('Not available in a test run.'),
  learningPath: ref(true),
  completionGate: ref(null),
  languages: computed(() => props.packagedLanguages),
  workspaceLanguages: computed(() => props.packagedLanguages.map(({ languageId, versionId }) => ({ languageId, versionId }))),
  importModel: async () => { throw new Error('Not available in a test run.') }
})
const placement = useLocalStorage<'float' | 'footer'>('pirate-guide-placement', 'float')
const slot = computed(() => (placement.value === 'footer' ? 'canvas-footer' : 'canvas-bottom'))
</script>

<style scoped>
.guide-test { display: flex; flex-direction: column; overflow: hidden; }
.guide-test__header { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; padding: 8px 16px; }
.guide-test__canvas { flex: 1; min-height: 0; padding: 8px; }
.guide-test__finished { flex: none; pointer-events: auto; }
</style>
