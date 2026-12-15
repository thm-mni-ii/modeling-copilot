<template>
  <v-dialog :model-value="modelValue" max-width="1440" :persistent="creating" :close-on-back="creating" @update:model-value="emit('update:modelValue', $event)">
    <v-card class="from-task">
      <v-card-title class="d-flex align-center">New model from a task<v-spacer /><v-btn v-if="isAdmin" variant="tonal" size="small" class="mr-2" :prepend-icon="userPreview ? 'mdi-shield-account-outline' : 'mdi-account-eye-outline'" :aria-pressed="userPreview" :disabled="creating" @click="toggleUserPreview">{{ userPreview ? 'Back to admin view' : 'Preview user view' }}</v-btn><v-btn icon="mdi-close" variant="text" aria-label="Close" :disabled="creating" @click="emit('update:modelValue', false)" /></v-card-title>
      <v-alert v-if="collectionsFailed" type="warning" variant="tonal" density="compact" class="mx-4 mb-2 flex-grow-0" role="alert">
        Collections could not be loaded.
        <v-btn variant="text" size="small" @click="loadCollections">Retry</v-btn>
      </v-alert>
      <v-divider />
      <div class="from-task-layout" :class="{ 'from-task-layout--chosen': selectedTask }">
        <TaskScopeList v-model="scope" :reader="!showFavorites" :tasks="tasks" :collections="collections" :favorites="favorites" :owner-kind="ownerKind" class="from-task-column from-task-scopes" />

        <section class="from-task-column from-task-list" aria-label="Choose a task">
          <v-text-field v-model="query" label="Search tasks" prepend-inner-icon="mdi-magnify" variant="outlined" density="compact" clearable hide-details autofocus class="ma-3 flex-grow-0" />
          <v-progress-linear v-if="loading" indeterminate />
          <v-alert v-if="loadError" type="error" variant="tonal" density="compact" class="mx-3 flex-grow-0" role="alert">
            Tasks could not be loaded.
            <v-btn variant="text" size="small" @click="loadTasks">Retry</v-btn>
          </v-alert>
          <v-list v-else-if="visibleTasks.length" class="from-task-results" lines="two" aria-label="Tasks">
            <v-list-item v-for="task in visibleTasks" :key="task.id" :active="task.id === selectedTask?.id" :aria-current="task.id === selectedTask?.id ? 'true' : undefined" color="primary-dark" :disabled="creating" @click="selectTask(task)">
              <v-list-item-title class="text-wrap">{{ task.name }}</v-list-item-title>
              <v-list-item-subtitle v-if="assignments.get(task.id)">{{ assignments.get(task.id)?.map(({ name }) => name).join(', ') }}</v-list-item-subtitle>
              <template v-if="showFavorites && favorites.taskIds.includes(task.id)" #append><v-icon icon="mdi-star" size="16" title="Favorite" /></template>
            </v-list-item>
          </v-list>
          <p v-else-if="!loading" class="text-center text-medium-emphasis pa-6">{{ emptyMessage }}</p>
        </section>

        <section class="from-task-column from-task-preview" aria-label="Task preview">
          <div v-if="!selectedTask" class="from-task-placeholder text-medium-emphasis">
            <v-icon icon="mdi-clipboard-text-search-outline" size="40" class="mb-2" />
            <p>Choose a task to read it before you start modeling.</p>
          </div>
          <template v-else>
            <div class="d-flex align-center flex-wrap ga-2 px-4 pt-3">
              <v-btn variant="text" size="small" prepend-icon="mdi-arrow-left" class="from-task-back" :disabled="creating" @click="selectedTask = null">All tasks</v-btn>
              <h3 class="text-h6 from-task-name">{{ selectedTask.name }}</h3>
              <v-select v-if="releases.length > 1" v-model="releaseId" :items="releases" :item-title="releaseVersionLabel" item-value="id" label="Release" density="compact" variant="outlined" hide-details class="from-task-release" :disabled="creating" @update:model-value="loadPreview" />
            </div>
            <v-progress-linear v-if="previewLoading" indeterminate class="mt-2 flex-grow-0" />
            <v-alert v-if="previewError" type="error" variant="tonal" density="compact" class="ma-4 flex-grow-0" role="alert">
              The task could not be loaded.
              <v-btn variant="text" size="small" @click="loadPreview">Retry</v-btn>
            </v-alert>
            <div class="from-task-text px-4 py-3">
              <TaskRichEditor v-if="version" :key="version.id" :model-value="version.data.contentHtml" readonly compact />
            </div>
            <v-divider />
            <v-form class="d-flex align-center flex-wrap ga-3 pa-4" @submit.prevent="create">
              <v-text-field v-model="modelName" label="Model name" variant="outlined" density="compact" hide-details class="from-task-model-name" :disabled="creating" />
              <v-btn type="submit" color="primary" variant="flat" :loading="creating" :disabled="!canCreate">Start modeling</v-btn>
            </v-form>
          </template>
        </section>
      </div>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import TaskRichEditor from './TaskRichEditor.vue'
import TaskScopeList, { tasksInScope } from './TaskScopeList.vue'
import { useTaskCollections } from '@/composables/useTaskCollections'
import { taskAssignments, useTaskOwners } from '@/composables/useTaskOwners'
import { notifyError } from '@/composables/useNotifications'
import taskService from '@/services/task/task.service'
import { useModelWorkspaceStore } from '@/stores/modelWorkspace'
import { useUserStore } from '@/stores/userStore'
import type { Task, TaskVersion, TaskVersionInfo } from '@/services/api/types/task'
import { releaseVersionLabel } from '@/utils/versions'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const router = useRouter()
const route = useRoute()
const workspace = useModelWorkspaceStore()
const userStore = useUserStore()
const { collections, favorites, loadError: collectionsFailed, load: loadCollections } = useTaskCollections()
// Only owner kinds are shown here, so no names have to be looked up.
const { ownerKind } = useTaskOwners(() => [])

// Only administrators manage favorites.
const isAdmin = computed(() => userStore.globalRole === 'ADMIN')
// Lets administrators see the dialog as other users do. Both load the same published tasks.
const userPreview = ref(false)
const showFavorites = computed(() => isAdmin.value && !userPreview.value)
const tasks = ref<Task[]>([])
const loading = ref(false)
const loadError = ref(false)
const scope = ref('all')
const query = ref<string | null>('')
const selectedTask = ref<Task | null>(null)
const releases = ref<TaskVersionInfo[]>([])
const releaseId = ref<string | null>(null)
const version = ref<TaskVersion | null>(null)
const previewLoading = ref(false)
const previewError = ref(false)
const modelName = ref('')
const creating = ref(false)

const assignments = computed(() => taskAssignments(collections.value, ownerKind))
const searchTerm = computed(() => (query.value ?? '').trim().toLocaleLowerCase())
const visibleTasks = computed(() => tasksInScope(scope.value, tasks.value, collections.value, favorites.value).filter((task) => task.name.toLocaleLowerCase().includes(searchTerm.value)))
const emptyMessage = computed(() => {
  if (searchTerm.value) return 'No tasks match your search.'
  if (scope.value === 'favorites') return 'No favorite tasks available.'
  return scope.value === 'all' ? 'No published tasks yet.' : 'No published tasks in this collection.'
})
const canCreate = computed(() => Boolean(version.value && version.value.id === releaseId.value && modelName.value.trim() && !previewLoading.value))

const toggleUserPreview = () => {
  userPreview.value = !userPreview.value
  // The selected source may not exist in the other view.
  scope.value = 'all'
}

const loadTasks = async () => {
  loading.value = true
  loadError.value = false
  try {
    tasks.value = (await taskService.listAll({ visibility: 'published' })).filter((task) => task.latestReleaseId)
  } catch {
    loadError.value = true
  } finally {
    loading.value = false
  }
}

let previewRequest = 0
const loadPreview = async () => {
  const task = selectedTask.value
  const id = releaseId.value
  if (!task || !id) return
  const request = ++previewRequest
  version.value = null
  previewLoading.value = true
  previewError.value = false
  try {
    const { data } = await taskService.getVersion(task.id, id)
    if (request === previewRequest) version.value = data
  } catch {
    if (request === previewRequest) previewError.value = true
  } finally {
    if (request === previewRequest) previewLoading.value = false
  }
}
const selectTask = async (task: Task, restoredRelease?: string) => {
  if (task.id === selectedTask.value?.id) return
  modelName.value = `${task.name} – Solution`
  selectedTask.value = task
  releaseId.value = restoredRelease ?? task.latestReleaseId
  releases.value = []
  void loadPreview()
  try {
    const { data } = await taskService.listVersions(task.id, 0, 100)
    if (selectedTask.value?.id === task.id) releases.value = data.items.filter((item) => item.kind === 'release')
  } catch {
    // The latest release stays usable without the release list.
  }
}
const create = async () => {
  const task = selectedTask.value
  const release = version.value
  if (!task || !release || !canCreate.value || creating.value) return
  creating.value = true
  try {
    await workspace.startNew(modelName.value.trim(), release.workspaceLanguages, { taskId: task.id, versionId: release.id })
    await workspace.save()
    const modelId = workspace.model!.id
    await router.replace({ query: {
      ...route.query,
      taskSearch: query.value || undefined,
      taskScope: scope.value === 'all' ? undefined : scope.value,
      task: task.id,
      taskRelease: release.id
    } })
    await router.push({ name: 'Modeling', params: { modelId } })
  } catch {
    notifyError('The task model could not be created.')
  } finally {
    creating.value = false
  }
}
watch(
  () => props.modelValue,
  async (open) => {
    if (!open) return
    previewRequest += 1
    scope.value = typeof route.query.taskScope === 'string' ? route.query.taskScope : 'all'
    userPreview.value = false
    query.value = typeof route.query.taskSearch === 'string' ? route.query.taskSearch : ''
    selectedTask.value = null
    version.value = null
    const taskId = route.query.task
    const releaseId = typeof route.query.taskRelease === 'string' ? route.query.taskRelease : undefined
    await Promise.all([loadTasks(), userStore.ensureGlobalRole().then(loadCollections)])
    if (!props.modelValue || route.query.task !== taskId || selectedTask.value) return
    const task = tasks.value.find((task) => task.id === taskId)
    if (task) await selectTask(task, releaseId)
  },
  { immediate: true }
)
</script>

<style scoped>
.from-task {
  display: flex;
  flex-direction: column;
  height: min(820px, calc(100dvh - 48px));
}
.from-task-layout {
  display: grid;
  grid-template-columns: minmax(200px, 320px) minmax(220px, 320px) minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  flex: 1;
  min-height: 0;
}
.from-task-column {
  min-width: 0;
  min-height: 0;
}
.from-task-column:not(:last-child) {
  border-inline-end: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
}
.from-task-list,
.from-task-preview {
  display: flex;
  flex-direction: column;
}
.from-task-results,
.from-task-text {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
.from-task-text {
  display: flex;
  flex-direction: column;
}
.from-task-placeholder {
  margin: auto;
  padding: 24px;
  text-align: center;
}
.from-task-name {
  flex: 1 1 200px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.from-task-release {
  flex: 0 1 240px;
}
.from-task-model-name {
  flex: 1 1 220px;
}
.from-task-back {
  display: none;
}
@media (max-width: 900px) {
  .from-task-layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .from-task-layout:not(.from-task-layout--chosen) {
    grid-template-rows: minmax(0, 160px) minmax(0, 1fr);
  }
  .from-task-column:not(:last-child) {
    border-inline-end: 0;
  }
  .from-task-layout:not(.from-task-layout--chosen) .from-task-preview,
  .from-task-layout--chosen .from-task-scopes,
  .from-task-layout--chosen .from-task-list {
    display: none;
  }
  .from-task-back {
    display: inline-flex;
  }
}
</style>
