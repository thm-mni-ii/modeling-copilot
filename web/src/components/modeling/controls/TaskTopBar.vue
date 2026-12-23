<template>
  <transition name="task-topbar-slide">
    <div v-if="task" class="task-topbar">
      <div class="task-topbar__header">
        <div class="task-topbar__title">
          <v-icon size="15" color="primary">mdi-clipboard-text-outline</v-icon>
          <span class="task-topbar__task-title" :title="task.title">{{ task.title }}</span>
        </div>

        <div ref="toolbarHost" class="task-topbar__tools" />
        <div v-if="!helpSelectionMode" class="task-topbar__header-actions">
          <v-chip v-if="windowOpen" size="x-small" color="primary" variant="tonal" class="task-topbar__window-chip">
            <v-icon start size="12">mdi-open-in-new</v-icon>
            Open in window
          </v-chip>
          <v-btn-group v-else size="small" density="compact" variant="outlined" color="dark-gray"><v-btn icon="mdi-open-in-new" title="Open as a free-floating window" aria-label="Open as a free-floating window" @click="emit('pop-out')" /></v-btn-group>
          <v-btn v-if="evaluationAvailable && userStore.globalRole === 'ADMIN'" size="x-small" color="info" variant="tonal" prepend-icon="mdi-comment-text-multiple-outline" @click="emit('start-evaluation')">Alle Feedbackarten</v-btn>
        </div>
      </div>

      <transition name="task-topbar-body">
        <div v-if="!windowOpen" class="task-topbar__body" :class="{ 'task-topbar__body--flow': $slots.default }" :style="bodyStyle">
          <TaskEditEditor :base-html="contentHtml" :base-document="baseDocument" :model-value="helpSelectionMode ? helpTaskDocument ?? null : taskEdit?.document ?? null" :mode="helpSelectionMode ? 'help' : 'edit'" :shared="shared" :history="history" :help-text-ranges="helpTextRanges" :element-options="props.elementOptions" :connection-options="props.connectionOptions" :notes="notes" :toolbar-host="toolbarHost" class="task-topbar__editor" :style="$slots.default ? undefined : editorStyle" @mark-help-text="emit('mark-help-text', $event)" @select-connection="emit('select-connection', $event)" @select-edits="emit('select-task-edits', $event)" @update:model-value="emit('update:taskEditDocument', $event)" />
          <!-- Im Raum: die Notizen unter dem Text. -->
          <slot />

          <div class="task-topbar__resize-handle" title="Adjust height" @mousedown.prevent="startResize">
            <v-icon size="12">mdi-drag-horizontal</v-icon>
          </div>
        </div>
      </transition>
    </div>
  </transition>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import type { Editor } from '@tiptap/core'
import TaskEditEditor from '@/components/tasks/TaskEditEditor.vue'
import type { TaskConnectionOption, TaskElementOption } from '@/components/tasks/taskEditorExtensions'
import type { JsonObject } from '@/services/api/types/common'
import type { TaskEditDocument } from '@/services/api/types/model'
import type { DiagramTask } from '@/model/Task'
import type { HelpTextRange } from '@/services/learningPaths'
import { useUserStore } from '@/stores/userStore'

const userStore = useUserStore()

const props = withDefaults(
  defineProps<{
    task: DiagramTask | null
    windowOpen: boolean
    contentHtml: string
    baseDocument?: JsonObject | null
    taskEdit: TaskEditDocument | null
    elementOptions?: TaskElementOption[]
    connectionOptions?: TaskConnectionOption[]
    evaluationAvailable?: boolean
    helpSelectionMode?: boolean
    helpTaskDocument?: JsonObject | null
    helpTextRanges?: HelpTextRange[]
    /** Im Raum: ohne Undo im Editor, mit Notizen im Slot. */
    shared?: boolean
    /** Im Raum: Undo und Redo der eigenen Schritte. */
    history?: { canUndo: boolean; canRedo: boolean; undo: () => void; redo: () => void; notes?: { canUndo: boolean; canRedo: boolean; undo: () => void; redo: () => void } }
    /** Im Raum: der Editor der Notizen, den die Leiste des Textes mit formatiert. */
    notes?: Editor | null
  }>(),
  {
    shared: false,
    elementOptions: () => [],
    connectionOptions: () => [],
    evaluationAvailable: false,
    helpTextRanges: () => []
  }
)

const emit = defineEmits<{
  'pop-out': []
  'update:taskEditDocument': [document: JsonObject]
  'select-connection': [reference: { languageId: string; connectionType: string }]
  'start-evaluation': []
  'mark-help-text': [range: HelpTextRange]
  'select-task-edits': [ids: string[]]
}>()

const toolbarHost = ref<HTMLElement | null>(null)
const DEFAULT_HEIGHT = 180
const MIN_HEIGHT = 120
const MAX_HEIGHT = 420
const topbarHeight = ref(DEFAULT_HEIGHT)
let stopResize: (() => void) | null = null

const bodyStyle = computed(() => ({
  height: `${topbarHeight.value}px`,
  maxHeight: `${topbarHeight.value}px`
}))

const editorStyle = computed(() => ({
  height: `${topbarHeight.value - 8}px`,
  maxHeight: `${topbarHeight.value - 8}px`
}))

const startResize = (event: MouseEvent) => {
  stopResize?.()
  const startY = event.clientY
  const startHeight = topbarHeight.value

  const onMove = (moveEvent: MouseEvent) => {
    const delta = moveEvent.clientY - startY
    topbarHeight.value = Math.min(MAX_HEIGHT, Math.max(MIN_HEIGHT, startHeight + delta))
  }

  const cleanup = () => {
    document.removeEventListener('mousemove', onMove)
    document.removeEventListener('mouseup', onUp)
    document.body.style.cursor = ''
    document.body.style.userSelect = ''
    stopResize = null
  }
  const onUp = () => cleanup()

  stopResize = cleanup
  document.body.style.cursor = 'row-resize'
  document.body.style.userSelect = 'none'
  document.addEventListener('mousemove', onMove)
  document.addEventListener('mouseup', onUp)
}

onBeforeUnmount(() => stopResize?.())
</script>

<style scoped>
.task-topbar {
  border: 1px solid rgba(var(--v-theme-primary), 0.22);
  border-radius: 6px;
  background: #fafafa;
  margin-bottom: 0;
  overflow: hidden;
  flex-shrink: 0;
}

.task-topbar__header {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 8px;
  padding: 4px 8px 4px 10px;
  background: rgba(var(--v-theme-primary), 0.05);
  border-bottom: 1px solid rgba(var(--v-theme-primary), 0.12);
  min-height: 30px;
}

.task-topbar__title {
  display: flex;
  align-items: center;
  gap: 6px;
  color: rgba(var(--v-theme-on-surface), 0.85);
  flex: 1 1 160px;
  min-width: 0;
}

.task-topbar__task-title {
  color: rgba(var(--v-theme-primary), 1);
}

.task-topbar__task-title {
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  flex: 1;
  min-width: 0;
}

.task-topbar__header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

/* Same frame as the tools of the task text next to it. */
.task-topbar__header-actions .v-btn-group {
  height: 28px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.16);
  border-radius: 6px;
  background: rgb(var(--v-theme-surface));
}

.task-topbar__header-actions .v-btn--icon {
  min-width: 30px;
  width: 30px;
  height: 26px;
  border: 0;
}

.task-topbar__header-actions .v-btn--icon :deep(.v-icon) {
  font-size: 18px;
}

.task-topbar__window-chip {
  font-size: 11px;
}

.task-topbar__body {
  overflow: hidden;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.task-topbar__editor {
  border: none !important;
  border-radius: 0 !important;
  min-height: 0;
}

/* Mit Notizen darunter scrollen Text und Notizen gemeinsam, der Text hat keine eigene Höhe. */
.task-topbar__body--flow {
  overflow-y: auto;
}

.task-topbar__body--flow .task-topbar__editor {
  flex: none;
  height: auto;
}

.task-topbar__body--flow .task-topbar__editor :deep(.task-edit-body) {
  overflow-y: visible;
}

.task-topbar__resize-handle {
  width: 100%;
  height: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: row-resize;
  color: rgba(var(--v-theme-on-surface), 0.25);
  border-top: 1px solid rgba(var(--v-theme-outline), 0.12);
  background: rgba(var(--v-theme-on-surface), 0.02);
  transition:
    background 0.15s,
    color 0.15s;
}

/* Scrollen Text und Notizen gemeinsam, bleibt der Griff am unteren Rand greifbar. */
.task-topbar__body--flow .task-topbar__resize-handle {
  position: sticky;
  bottom: 0;
  z-index: 1;
  flex: none;
  background: rgb(var(--v-theme-surface));
}

.task-topbar__resize-handle:hover {
  background: rgba(var(--v-theme-primary), 0.1);
  color: rgba(var(--v-theme-primary), 0.7);
}

/* Die Hervorhebung deckend über den Text legen, sonst scheint er durch. */
.task-topbar__body--flow .task-topbar__resize-handle:hover {
  background: linear-gradient(rgba(var(--v-theme-primary), 0.1), rgba(var(--v-theme-primary), 0.1)), rgb(var(--v-theme-surface));
}

/* Transitions */
.task-topbar-slide-enter-active,
.task-topbar-slide-leave-active {
  transition: opacity 0.2s ease;
}

.task-topbar-slide-enter-from,
.task-topbar-slide-leave-to {
  opacity: 0;
}

.task-topbar-body-enter-active,
.task-topbar-body-leave-active {
  transition:
    max-height 0.22s ease,
    opacity 0.18s ease;
}

.task-topbar-body-enter-from,
.task-topbar-body-leave-to {
  max-height: 0;
  opacity: 0;
}

.task-topbar-body-enter-to,
.task-topbar-body-leave-from {
  max-height: 420px;
  opacity: 1;
}
</style>
