<template>
  <header class="modeling-header">
    <div class="modeling-header__main">
      <ModelingToolbarGroup title="Model" class="modeling-header__identity">
        <div class="modeling-header__identity-actions">
          <slot name="model-back" />
          <span class="modeling-header__name-wrap">
            <span class="modeling-header__name" :class="{ 'modeling-header__name--sizer': renaming }" :title="modelName" @dblclick="openRename">{{ modelName }}</span>
            <input v-if="renaming" ref="nameInput" v-model="editedName" class="modeling-header__name modeling-header__name--editing" maxlength="256" aria-label="Model name" @keydown.enter.prevent="saveName" @keydown.esc.prevent="renaming = false" />
          </span>
          <template v-if="renaming">
            <v-btn icon="mdi-check" size="x-small" variant="text" color="success" :disabled="!editedName.trim()" title="Save name" aria-label="Save model name" @click="saveName" />
            <v-btn icon="mdi-close" size="x-small" variant="text" color="error" title="Cancel" aria-label="Cancel renaming" @click="renaming = false" />
          </template>
          <v-btn v-else icon="mdi-pencil-outline" size="x-small" variant="text" color="dark-gray" aria-label="Change model name" @click="openRename" />
        </div>
      </ModelingToolbarGroup>

      <ModelingToolbarGroup title="Save" class="modeling-header__save-group">
        <v-btn-group size="small" density="compact" variant="outlined" color="dark-gray">
          <v-btn :icon="saveIcon" :color="saveColor" :loading="workspace.saving" :title="`${stateLabel} — Save model`" @click="saveCheckpoint" />
          <v-menu v-model="releaseMenu" :close-on-content-click="false" location="bottom start" :offset="8" :transition="{ name: 'fade-transition', onAfterEnter: () => releaseInput?.focus() }">
            <template #activator="{ props }">
              <v-btn v-bind="props" icon="mdi-tag-plus-outline" color="medium-gray" :disabled="!workspace.canRelease" :title="workspace.canRelease ? 'Release version' : 'Change the model before creating another release'" aria-label="Release version" @click="releaseName = ''" />
            </template>
            <v-card class="modeling-release" width="320" rounded="lg">
              <v-text-field ref="releaseInput" v-model="releaseName" label="Release name (optional)" placeholder="Automatic release number" variant="outlined" density="compact" maxlength="256" hide-details :disabled="workspace.saving" @keydown.enter.prevent="saveRelease">
                <template #append-inner>
                  <v-btn icon="mdi-check" color="primary" size="small" variant="text" :loading="workspace.saving" :disabled="!workspace.canRelease" title="Create release" aria-label="Create release" @click="saveRelease" />
                </template>
              </v-text-field>
              <p class="text-caption text-medium-emphasis mt-2 mb-0">Enter or ✓ to release. Leave empty for V1, V2, …</p>
            </v-card>
          </v-menu>
          <v-btn icon="mdi-timeline-clock-outline" :color="workspace.pendingPatches.length || workspace.taskEditDirty || (task.shared && workspace.dirty) ? 'warning' : 'medium-gray'" :disabled="!workspace.model" title="Version timeline" aria-label="Open version timeline" @click="timelineDialog = true" />
          <slot name="save-tools" />
        </v-btn-group>
      </ModelingToolbarGroup>

      <div class="modeling-header__tools">
        <slot name="controls" />
      </div>
    </div>
    <div class="modeling-header__right">
      <slot name="autonomy" />
      <slot name="sidebar-toggle" />
    </div>

    <ModelTimelineDialog v-model="timelineDialog" />
  </header>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useGraphContext } from '@/composables/useGraphContext'
import { useModelWorkspaceStore } from '@/stores/modelWorkspace'
import { exportModelAsXml } from '@/utils/modelPersistence'
import ModelTimelineDialog from '@/components/modeling/versions/ModelTimelineDialog.vue'
import ModelingToolbarGroup from './ModelingToolbarGroup.vue'
import { notifyError } from '@/composables/useNotifications'
import { useTaskHistory } from '@/collab/worksheet/useTaskHistory'

const workspace = useModelWorkspaceStore()
// Im Raum ist eine Aufgabenänderung ungespeichert, ohne Patch; die Uhr soll dann wie der Slider orange sein.
const task = useTaskHistory()
const { graph } = useGraphContext()
const modelName = computed(() => workspace.model?.name ?? workspace.data.name)
const renaming = ref(false)
const editedName = ref('')
const nameInput = ref<HTMLInputElement | null>(null)
const releaseMenu = ref(false)
const releaseName = ref('')
const releaseInput = ref<{ focus: () => void } | null>(null)
const timelineDialog = ref(false)
const effectiveSyncState = computed(() => workspace.syncState === 'synced' && workspace.taskEditDirty ? workspace.taskEditSyncState : workspace.syncState)
const stateLabel = computed(() => ({ synced: 'Saved', dirty: 'Unsaved changes', saving: 'Saving...', offline: 'Offline - saved locally', conflict: 'Conflict' })[effectiveSyncState.value])
const canSave = computed(() => (workspace.dirty || workspace.taskEditDirty) && !workspace.saving && workspace.syncState !== 'conflict')
const saveColor = computed(() => ({ synced: 'success', dirty: 'warning', saving: 'primary', offline: 'warning', conflict: 'error' })[effectiveSyncState.value])
const saveIcon = computed(() => (effectiveSyncState.value === 'dirty' ? 'mdi-content-save-alert' : 'mdi-content-save-outline'))

const saveCheckpoint = async () => {
  if (!canSave.value) return
  try {
    if (graph.value) {
      workspace.setData({
        format: 'maxgraph-xml',
        version: 1,
        xml: exportModelAsXml(graph.value, false),
        name: modelName.value
      })
    }
    await workspace.save()
  } catch {
    notifyError(workspace.taskEditError ?? 'Unable to save this model.')
  }
}

watch(() => workspace.model?.id, () => {
  releaseMenu.value = false
  releaseName.value = ''
  renaming.value = false
})

const saveRelease = async () => {
  if (!workspace.canRelease) return
  try {
    if (graph.value) {
      workspace.setData({
        format: 'maxgraph-xml',
        version: 1,
        xml: exportModelAsXml(graph.value, false),
        name: modelName.value
      })
    }
    await workspace.release(releaseName.value)
    releaseMenu.value = false
  } catch {
    notifyError('Unable to release this version.')
  }
}

const openRename = () => {
  editedName.value = modelName.value
  renaming.value = true
  nextTick(() => nameInput.value?.select())
}

const saveName = async () => {
  if (!editedName.value.trim() || !workspace.model) return
  try {
    await workspace.rename(editedName.value)
    renaming.value = false
  } catch {
    notifyError('Unable to change the model name.')
  }
}
</script>

<style scoped>
.modeling-header {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  min-height: 48px;
  padding: 4px 12px;
  background: #ffffff;
  border: 1px solid rgba(var(--v-theme-outline), 0.14);
  border-radius: 4px;
  flex-wrap: wrap;
}

.modeling-release {
  padding: 12px;
  border-top: 3px solid rgb(var(--v-theme-primary));
}

.modeling-header__main {
  display: contents;
}

.modeling-header__right {
  display: flex;
  align-items: center;
  align-self: flex-end;
  flex: 0 0 auto;
  flex-wrap: nowrap;
  gap: 8px;
  margin-left: auto;
  order: 99;
}

.modeling-header__right :deep(.canvas-mode-controls) {
  order: 0;
  margin-left: 0;
}

.modeling-header__right :deep(.v-btn-group) {
  height: 32px;
  border-radius: 4px;
}

.modeling-header__right :deep(.v-btn-group .v-btn) {
  min-width: 28px;
  width: 28px;
  height: 28px;
}

.modeling-header__right :deep(.v-btn-group .v-icon) {
  font-size: 20px;
}

.modeling-header__identity {
  flex: 0 0 auto;
}

.modeling-header__identity :deep(.modeling-toolbar-group__content) {
  width: 100%;
}

.modeling-header__tools,
.modeling-header__tools :deep(.canvas-toolbar) {
  display: contents;
}

.modeling-header__name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 14px;
  font-weight: 600;
  color: rgba(var(--v-theme-on-surface), 0.9);
}

.modeling-header__identity-actions {
  display: flex;
  align-items: center;
  gap: 2px;
  min-width: 0;
  width: 100%;
}

.modeling-header__name-wrap {
  display: grid;
  flex: 0 1 auto;
  min-width: 0;
  max-width: min(22.4vw, 256px);
}

.modeling-header__name-wrap > * {
  grid-area: 1 / 1;
}

/* Keeps the cell as wide as the display name so the input matches it exactly. */
.modeling-header__name--sizer {
  visibility: hidden;
}

.modeling-header__name--editing {
  width: 100%;
  font-family: inherit;
  padding: 0 4px;
  margin: 0 -4px;
  outline: none;
  border-radius: 3px;
  background: rgba(var(--v-theme-primary), 0.08);
  box-shadow: inset 0 -2px 0 rgb(var(--v-theme-primary));
}

.modeling-header__identity-actions > .v-btn {
  flex-shrink: 0;
}
</style>
