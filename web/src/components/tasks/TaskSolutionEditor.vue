<template>
  <v-dialog :model-value="true" fullscreen persistent no-click-animation :transition="false">
    <v-card class="solution-editor">
      <header class="solution-editor__header">
        <div class="solution-editor__title">
          <h1 class="text-h6">Sample solution</h1>
          <div class="text-body-2 text-medium-emphasis text-truncate">{{ taskName }}</div>
        </div>
        <v-spacer />
        <span v-if="dirty" class="text-body-2 text-medium-emphasis" role="status">Unsaved changes</span>
        <v-btn prepend-icon="mdi-check" variant="flat" color="primary" :loading="saving" :disabled="!dirty" @click="emit('save', drawing())">Use as sample solution</v-btn>
        <v-btn prepend-icon="mdi-arrow-left" variant="text" :disabled="saving" @click="dirty ? (discarding = true) : emit('close')">Back to task</v-btn>
      </header>
      <v-divider />
      <div class="solution-editor__body">
        <section class="solution-editor__text" aria-label="Task text">
          <TaskRichEditor :model-value="contentHtml" readonly />
        </section>
        <section class="solution-editor__canvas" aria-label="Sample solution">
          <p class="text-body-2 mb-1 px-2">Draw the complete solution of the task. Variants take their given parts and steps from it.</p>
          <div class="solution-editor__drawing">
            <DrawingCanvas ref="canvas" allow-edit :languages="canvasLanguages" :language-connections="connections" :connection-groups="connectionGroups" :language-syntax="syntax" @update:model="onChange" />
          </div>
        </section>
      </div>
    </v-card>
    <v-dialog v-model="discarding" max-width="440">
      <v-card title="Discard this drawing?">
        <v-card-text>Your changes to the sample solution will be lost.</v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="discarding = false">Keep editing</v-btn><v-btn color="error" @click="emit('close')">Discard</v-btn></v-card-actions>
      </v-card>
    </v-dialog>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { Graph } from '@maxgraph/core'
import DrawingCanvas from '@/components/modeling/canvas/DrawingCanvas.vue'
import TaskRichEditor from './TaskRichEditor.vue'
import { provideModelFileContext } from '@/composables/useModelFileContext'
import type { JsonObject } from '@/services/api/types/common'
import type { PackagedLanguage } from '@/utils/modelPackage'
import { EMPTY_REFERENCE } from '@/utils/taskGuide'

const props = defineProps<{ taskName: string; contentHtml: string; solutionXml: string | null; languages: PackagedLanguage[]; saving: boolean }>()
const emit = defineEmits<{ save: [xml: string]; close: [] }>()

const canvas = ref<{ graph?: Graph; serializeModel: () => JsonObject; loadPersistedModel: (data: JsonObject) => void; resetUndoHistory: () => void; fitToWindow: () => void } | null>(null)
const dirty = ref(false)
const discarding = ref(false)
let loading = false
const drawing = () => String(canvas.value?.serializeModel().xml ?? '')
const onChange = () => {
  if (!loading) dirty.value = true
}
const load = (xml: string) => {
  const view = canvas.value
  if (!view) return
  loading = true
  try {
    view.loadPersistedModel({ xml })
    // Variants name the same elements with the same IDs, so a new element must not repeat an old one.
    if (view.graph) view.graph.getDataModel().prefix = `s${Date.now().toString(36)}-`
    view.resetUndoHistory()
  } finally {
    loading = false
  }
}
watch(canvas, async (view) => {
  if (!view) return
  load(props.solutionXml ?? EMPTY_REFERENCE)
  await nextTick()
  if (props.solutionXml) view.fitToWindow()
})

const canvasLanguages = computed(() => props.languages.map(({ languageId, name, data }) => ({ ...data, id: languageId, name })))
const connections = computed(() => canvasLanguages.value.flatMap((language) => language.connections))
const syntax = computed(() => canvasLanguages.value.flatMap((language) => language.syntax))
const connectionGroups = computed(() => canvasLanguages.value.map(({ id, name, connections: items }) => ({ id, label: name, connections: items })))
provideModelFileContext({
  disabledReason: ref(''),
  learningPath: ref(false),
  completionGate: ref(null),
  languages: computed(() => props.languages),
  workspaceLanguages: computed(() => props.languages.map(({ languageId, versionId }) => ({ languageId, versionId }))),
  importModel: async (model, references) => {
    if (references.some((item) => !props.languages.some((language) => language.languageId === item.languageId))) throw new Error('The model uses a modeling language that is not selected for this task.')
    load(model.model.xml)
    dirty.value = true
    canvas.value?.fitToWindow()
  }
})
</script>

<style scoped>
.solution-editor { display: flex; flex-direction: column; overflow: hidden; }
.solution-editor__header { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; padding: 8px 16px; }
.solution-editor__title { min-width: 0; max-width: 40%; }
.solution-editor__body { display: flex; flex: 1; min-height: 0; }
.solution-editor__text { flex: 0 0 clamp(220px, 24vw, 380px); min-width: 0; overflow-y: auto; padding: 12px; border-right: 1px solid rgba(var(--v-theme-on-surface), 0.12); }
.solution-editor__canvas { display: flex; flex-direction: column; flex: 1; min-width: 0; min-height: 0; padding: 8px; }
.solution-editor__drawing { flex: 1; min-height: 0; }
</style>
