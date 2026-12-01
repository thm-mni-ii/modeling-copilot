<template>
  <v-dialog :model-value="modelValue" max-width="1440" @update:model-value="emit('update:modelValue', $event)">
    <v-card class="task-picker">
      <v-card-title class="d-flex align-center">Add tasks<v-spacer /><v-btn icon="mdi-close" variant="text" aria-label="Close task picker" @click="emit('update:modelValue', false)" /></v-card-title>
      <p class="text-body-2 text-medium-emphasis px-4 mb-2">Each task uses its latest release, which you can change later. Tasks selected from a collection keep the collection order.</p>
      <v-alert v-if="loadError" type="warning" variant="tonal" density="compact" class="mx-4 mb-2 flex-grow-0" role="alert">
        Collections and favorites could not be loaded.
        <v-btn variant="text" size="small" @click="load">Retry</v-btn>
      </v-alert>
      <v-divider />
      <div class="picker-layout">
        <TaskScopeList :model-value="scope" :tasks="tasks" :collections="collections" :favorites="favorites" :owner-kind="ownerKind" class="picker-scopes" @update:model-value="setScope" />
        <section class="picker-content" :aria-label="collection ? `Tasks in ${collection.name}` : 'Available tasks'">
          <div v-if="collection && !loading" class="d-flex align-center flex-wrap ga-2 mb-2">
            <h3 class="text-subtitle-1 font-weight-medium picker-heading">{{ collection.name }}</h3>
            <v-btn variant="tonal" size="small" prepend-icon="mdi-playlist-check" :disabled="selectableIds.every((id) => selected.includes(id))" @click="select([...new Set([...selected, ...selectableIds])])">Select whole collection ({{ selectableIds.length }})</v-btn>
            <p v-if="unavailableCount" class="text-caption text-medium-emphasis mb-0 w-100">{{ unavailableCount }} of {{ collection.taskIds.length }} tasks can’t be added because they are archived or have no release.</p>
          </div>
          <TaskCatalog
            :key="scope"
            v-model:options="options"
            :model-value="selected"
            :items="scopeTasks"
            :owner-kind="ownerKind"
            :owner-label="ownerLabel"
            :assignments="loadError ? undefined : assignments"
            :collections="collections"
            :collection-order="Boolean(collection)"
            :row-hint="rowHint"
            :row-disabled="(task) => !hasRelease(task)"
            :loading="loading"
            :empty-message="emptyMessage"
            selectable
            @update:model-value="select"
          />
        </section>
      </div>
      <v-divider />
      <v-card-actions class="px-4 flex-wrap">
        <span class="text-body-2" :class="overLimit ? 'text-error' : 'text-medium-emphasis'" role="status">{{ selected.length }} selected · {{ overLimit ? `only ${remaining} more fit into this path (200 activities max.)` : `room for ${remaining} activities` }}</span>
        <v-btn v-if="selected.length" size="small" variant="text" @click="selected = []">Clear selection</v-btn>
        <v-spacer />
        <v-btn @click="emit('update:modelValue', false)">Cancel</v-btn>
        <v-btn color="primary" variant="flat" :disabled="!selected.length || overLimit || loading" @click="emit('add', [...selected])">Add {{ selected.length || '' }} {{ selected.length === 1 ? 'task' : 'tasks' }}</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import TaskCatalog, { taskCatalogOptions } from '@/components/tasks/TaskCatalog.vue'
import TaskScopeList, { tasksInScope } from '@/components/tasks/TaskScopeList.vue'
import { useTaskCollections } from '@/composables/useTaskCollections'
import { taskAssignments, useTaskOwners } from '@/composables/useTaskOwners'
import { useUserStore } from '@/stores/userStore'
import type { Task, TaskCollection } from '@/services/api/types/task'
import type { PathStep } from '@/services/learningPaths'

const props = defineProps<{ modelValue: boolean; tasks: Task[]; steps: PathStep[]; loading: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; add: [ids: string[]] }>()

const userStore = useUserStore()
const { collections, favorites, loadError, load } = useTaskCollections()
const { ownerKind, ownerLabel } = useTaskOwners(() => props.modelValue ? [...props.tasks, ...collections.value] : [])
const selected = ref<string[]>([])
const scope = ref('all')
const options = ref(taskCatalogOptions())

const collection = computed(() => collections.value.find(({ id }) => id === scope.value) ?? null)
const scopeTasks = computed(() => tasksInScope(scope.value, props.tasks, collections.value, favorites.value))
const assignments = computed(() => taskAssignments(collections.value, ownerKind))
const hasRelease = (task: Task | TaskCollection) => 'latestReleaseId' in task && Boolean(task.latestReleaseId)
const selectableIds = computed(() => scopeTasks.value.filter(hasRelease).map(({ id }) => id))
const unavailableCount = computed(() => collection.value ? collection.value.taskIds.length - selectableIds.value.length : 0)
const remaining = computed(() => Math.max(0, 200 - props.steps.length))
const overLimit = computed(() => selected.value.length > remaining.value)
const emptyMessage = computed(() => {
  if (scope.value === 'favorites') return 'No favorite tasks yet.'
  return collection.value ? 'No active tasks in this collection.' : 'No tasks yet.'
})
const rowHint = (task: Task | TaskCollection) => {
  if (!hasRelease(task)) return 'Needs a release first'
  const used = props.steps.filter((step) => step.taskVersion?.taskId === task.id).length
  return used ? `Already used ${used} ${used === 1 ? 'time' : 'times'}` : undefined
}
const select = (ids: string[]) => {
  // Members of the open collection take its order within the positions they occupy.
  const members = collection.value?.taskIds.filter((id) => ids.includes(id)) ?? []
  const memberIds = new Set(members)
  let next = 0
  selected.value = ids.map((id) => memberIds.has(id) ? members[next++] : id)
}
const setScope = (value: string) => {
  scope.value = value
  options.value = { ...taskCatalogOptions(collections.value.some(({ id }) => id === value) ? 'collection' : 'name'), columnWidths: options.value.columnWidths }
}
watch(
  () => props.modelValue,
  async (open) => {
    if (!open) return
    selected.value = []
    scope.value = 'all'
    options.value = taskCatalogOptions()
    await userStore.ensureGlobalRole()
    await load()
  }
)
</script>
<style scoped>
.task-picker {
  display: flex;
  flex-direction: column;
  height: min(860px, calc(100dvh - 48px));
}
.picker-layout {
  display: grid;
  grid-template-columns: minmax(220px, 360px) minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  flex: 1;
  min-height: 0;
}
.picker-scopes {
  border-inline-end: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
}
.picker-content {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: 12px 16px;
}
.picker-heading {
  overflow-wrap: anywhere;
}
@media (max-width: 700px) {
  .picker-layout {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: minmax(0, 160px) minmax(0, 1fr);
  }
  .picker-scopes {
    border-inline-end: 0;
    border-bottom: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  }
}
</style>
