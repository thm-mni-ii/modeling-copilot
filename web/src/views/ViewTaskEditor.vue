<template>
  <v-container fluid class="pa-3 task-view-container">
    <div class="d-flex align-center mb-3 ga-2">
      <div>
        <h1 class="text-h5">Tasks</h1>
        <p class="text-medium-emphasis mb-0">Shared, versioned tasks for all administrators.</p>
      </div>
      <v-spacer />
      <v-btn prepend-icon="mdi-plus" color="primary" @click="openCreate">New task</v-btn>
    </div>

    <div class="task-layout">
      <v-card class="task-sidebar" variant="outlined">
        <v-card-text class="pa-2">
          <v-text-field v-model="query" label="Search tasks" density="compact" prepend-inner-icon="mdi-magnify" clearable hide-details @update:model-value="searchTasks" />
        </v-card-text>
        <div class="task-scope-grid" role="tablist" aria-label="Task filters">
          <v-btn :color="taskScope === 'mine' ? 'primary' : undefined" :variant="taskScope === 'mine' ? 'tonal' : 'text'" @click="setTaskScope('mine')">My Tasks</v-btn>
          <v-btn :color="taskScope === 'all' ? 'primary' : undefined" :variant="taskScope === 'all' ? 'tonal' : 'text'" @click="setTaskScope('all')">All Tasks</v-btn>
          <v-btn :color="taskScope === 'archive' ? 'primary' : undefined" :variant="taskScope === 'archive' ? 'tonal' : 'text'" @click="setTaskScope('archive')">Archive</v-btn>
        </div>
        <div class="task-legend px-3 py-2">
          <span><i class="task-owner-dot task-owner-dot--mine" />My task</span>
          <span><i class="task-owner-dot task-owner-dot--other" />Others</span>
        </div>
        <v-divider />
        <v-list density="compact" nav class="task-list">
          <v-list-item v-for="task in tasks" :key="task.id" :active="task.id === currentTask?.id" color="primary" rounded="lg" @click="selectTask(task)">
            <template #prepend>
              <span class="task-owner-dot" :class="isOwnTask(task) ? 'task-owner-dot--mine' : 'task-owner-dot--other'" />
              <v-icon size="18">mdi-clipboard-text-outline</v-icon>
            </template>
            <v-list-item-title>{{ task.name }}</v-list-item-title>
            <v-list-item-subtitle>
              <span>{{ ownerLabel(task.ownerId) }}</span>
              <span class="mx-1">·</span>
              <span>{{ task.visibility === 'published' ? 'Published' : 'Private' }}</span>
              <span v-if="task.latestReleaseCreatedBy" class="d-block">Release by {{ ownerLabel(task.latestReleaseCreatedBy) }}</span>
            </v-list-item-subtitle>
            <template #append>
              <v-icon :color="task.visibility === 'published' ? 'success' : 'warning'" :title="task.visibility === 'published' ? 'Published for task users' : 'Private admin workspace'">
                {{ task.visibility === 'published' ? 'mdi-earth' : 'mdi-lock-outline' }}
              </v-icon>
            </template>
          </v-list-item>
          <v-list-item v-if="!loading && tasks.length === 0" disabled title="No tasks available." />
        </v-list>
      </v-card>

      <v-card v-if="currentTask" class="task-editor" variant="outlined">
        <v-card-title class="d-flex flex-wrap align-center ga-2 flex-shrink-0">
          <v-text-field v-model="titleModel" label="Task name" density="compact" variant="outlined" hide-details class="task-name-field" @blur="saveMetadata" />
          <v-chip v-if="currentVersion" size="small" :color="currentVersion.kind === 'release' ? 'success' : 'warning'" variant="tonal">
            {{ versionLabel(currentVersion) }}
          </v-chip>
          <v-chip size="small" variant="tonal" prepend-icon="mdi-account-outline">Owner: {{ ownerLabel(currentTask.ownerId) }}</v-chip>
          <v-chip v-if="currentVersion?.kind === 'release'" size="small" variant="tonal" prepend-icon="mdi-account-check-outline">Release by {{ ownerLabel(currentVersion.createdBy) }}</v-chip>
          <v-btn icon="mdi-source-branch" variant="text" title="Create branch" :disabled="!currentVersion" @click="branchTask" />
          <v-btn :icon="visibilityIcon(visibilityModel)" :color="visibilityColor(visibilityModel)" variant="tonal" :title="visibilityModel === 'published' ? 'Published — click to make private' : 'Private — click to publish'" @click="toggleVisibility" />
          <v-btn :icon="currentTask.archivedAt ? 'mdi-archive-arrow-up-outline' : 'mdi-archive-outline'" variant="text" :title="currentTask.archivedAt ? 'Restore task' : 'Archive task'" @click="toggleArchiveTask" />
          <v-btn icon="mdi-content-save-outline" variant="tonal" color="success" title="Save checkpoint" aria-label="Save checkpoint" :loading="saving" :disabled="!canSaveCheckpoint" @click="saveVersion('checkpoint')" />
          <v-btn icon="mdi-tag-outline" variant="tonal" color="medium-gray" title="Create release" aria-label="Create release" :loading="saving" :disabled="!canRelease" @click="releaseDialog = true" />
        </v-card-title>
        <v-divider />
        <v-card-text class="task-editor-content">
          <div class="task-settings">
            <div class="task-setting-field">
              <span id="task-workspace-languages-label" class="task-setting-field__label">Workspace languages</span>
              <v-select v-model="selectedLanguageKeys" :items="languageOptions" aria-labelledby="task-workspace-languages-label" multiple chips closable-chips density="compact" variant="outlined" hide-details @update:model-value="loadSelectedLanguages" />
            </div>
            <div class="task-behavior-field">
              <span id="task-modeling-behavior-label" class="task-setting-field__label">Modeling behavior</span>
              <AutonomyControls :mode="autonomyMode" :connection-preview-allowed="connectionPreviewAllowed" @update:mode="autonomyMode = $event" @update:connection-preview-allowed="connectionPreviewAllowed = $event" />
            </div>
            <div class="task-setting-field">
              <span id="task-sample-solutions-label" class="task-setting-field__label">Sample solution releases</span>
              <v-select v-model="selectedSolutionKeys" :items="solutionOptions" aria-labelledby="task-sample-solutions-label" multiple chips closable-chips density="compact" variant="outlined" hide-details />
            </div>
            <div class="task-setting-field">
              <span id="task-evaluation-workflows-label" class="task-setting-field__label">Evaluation workflows</span>
              <v-select v-model="selectedEvaluationWorkflow" :items="evaluationWorkflowOptions" aria-labelledby="task-evaluation-workflows-label" density="compact" variant="outlined" clearable hide-details>
                <template #item="{ props: itemProps, item }"><v-list-item v-bind="itemProps" :subtitle="item.raw.description"><template #append><v-chip v-for="(value, key) in item.raw.labels" :key="String(key)" size="x-small" class="ml-1">{{ key }}={{ value }}</v-chip></template></v-list-item></template>
              </v-select>
              <p class="text-caption text-medium-emphasis mt-2">Tasks with a sample solution use the graph comparison by default. Select a workflow to override it.</p>
            </div>
            <div class="task-setting-field">
              <span class="task-setting-field__label">Guided steps</span>
              <v-btn :prepend-icon="guide ? 'mdi-pencil-outline' : 'mdi-plus'" variant="tonal" :disabled="!guideLanguages.length || versionLoading" @click="guideOpen = true">{{ guide ? `Edit ${guide.steps.length} ${guide.steps.length === 1 ? 'step' : 'steps'}` : 'Add guided steps' }}</v-btn>
              <p class="text-caption text-medium-emphasis mt-2">{{ guideLanguages.length ? 'In learning paths, the pirate leads learners through these steps and checks each one. The task text is not shown then.' : 'Select a workspace language first.' }}</p>
            </div>
          </div>

          <TaskRichEditor v-model="contentModel" :element-options="elementOptions" :connection-options="connectionOptions" class="task-rich-editor" />

          <div class="d-flex align-center ga-2 mt-3">
            <v-select v-model="selectedVersionId" :items="versionOptions" label="Loaded version" density="compact" variant="outlined" hide-details class="version-select" :disabled="saving || versionLoading" @update:model-value="loadVersion" />
          </div>
        </v-card-text>
      </v-card>

      <v-card v-else class="task-editor d-flex align-center justify-center" variant="outlined">
        <div class="text-center text-medium-emphasis">
          <v-icon size="48">mdi-clipboard-text-outline</v-icon>
          <div class="mt-2">Select a task or create a new one.</div>
        </div>
      </v-card>
    </div>

    <v-dialog v-model="createDialog" max-width="520">
      <v-card>
        <v-card-title>Create task</v-card-title>
        <v-card-text><v-text-field v-model="newTaskName" label="Task name" autofocus @keyup.enter="createTask" /></v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="createDialog = false">Cancel</v-btn><v-btn color="primary" :disabled="!newTaskName.trim()" @click="createTask">Create</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <TaskGuideEditor v-if="guideOpen && currentTask" v-model:guide="guide" :languages="guideLanguages" :task-id="currentTask.id" :content="editorContent" :task-name="currentTask.name" :saving="saving" :can-save="canSaveCheckpoint" :can-release="canRelease" @save="saveVersion('checkpoint')" @release="releaseDialog = true" @close="guideOpen = false" />

    <DialogReleaseVersion v-if="nextReleaseVersion" v-model="releaseDialog" subject="task" :version-number="nextReleaseVersion" :busy="saving" @confirm="saveVersion('release', $event)" />
  </v-container>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { generateJSON } from '@tiptap/core'
import TaskRichEditor from '@/components/tasks/TaskRichEditor.vue'
import TaskGuideEditor from '@/components/tasks/TaskGuideEditor.vue'
import DialogReleaseVersion from '@/components/dialog/DialogReleaseVersion.vue'
import { buildTaskConnectionOptions, buildTaskElementOptions, createTaskEditorExtensions, type TaskOptionLanguage } from '@/components/tasks/taskEditorExtensions'
import AutonomyControls from '@/components/modeling/controls/AutonomyControls.vue'
import type { AutonomyMode } from '@/model/Autonomy'
import type { DiagramLanguage } from '@/model/DiagramLanguage'
import languageService from '@/services/language/language.service'
import modelService from '@/services/model/model.service'
import taskService from '@/services/task/task.service'
import { useUserStore } from '@/stores/userStore'
import type { LanguageOverview, LanguageVersion } from '@/services/api/types/language'
import type { ModelVersionReference } from '@/services/api/types/common'
import type { TaskGuide } from '@/services/api/types/guide'
import type { PackagedLanguage } from '@/utils/modelPackage'
import { guideBlockers, guideContent } from '@/utils/taskGuide'
import type { WorkspaceLanguageReference } from '@/services/api/types/model'
import type { Task, TaskVersion, TaskVersionInfo, TaskVersionKind, TaskVisibility } from '@/services/api/types/task'
import { notifyError } from '@/composables/useNotifications'
import evaluationService from '@/services/evaluation/evaluation.service'
import type { EvaluationWorkflow } from '@/services/api/types/evaluation'
import { linkOf } from '@/collab/storage/workpiece'
import { nextReleaseVersionNumber, releaseVersionLabel } from '@/utils/versions'

const tasks = ref<Task[]>([])
const currentTask = ref<Task | null>(null)
const currentVersion = ref<TaskVersion | null>(null)
const latestVersion = ref<TaskVersion | null>(null)
const latestRelease = ref<TaskVersion | null>(null)
const comparisonsLoaded = ref(false)
const versionLoading = ref(false)
const versions = ref<TaskVersionInfo[]>([])
const languages = ref<LanguageOverview[]>([])
const availableLanguageOptions = ref<{ title: string; value: string }[]>([])
const loadedLanguages = ref<Record<string, LanguageVersion<DiagramLanguage>>>({})
const solutionOptions = ref<{ title: string; value: string }[]>([])
const query = ref('')
const taskScope = ref<'mine' | 'all' | 'archive'>('mine')
const loading = ref(false)
const saving = ref(false)
const titleModel = ref('')
const contentModel = ref('')
const autonomyMode = ref<AutonomyMode>('free')
const connectionPreviewAllowed = ref(false)
const selectedLanguageKeys = ref<string[]>([])
const selectedSolutionKeys = ref<string[]>([])
const selectedEvaluationWorkflow = ref<string | null>(null)
const guide = shallowRef<TaskGuide | null>(null)
const guideOpen = ref(false)
const evaluationWorkflows = ref<EvaluationWorkflow[]>([])
const selectedVersionId = ref<string | null>(null)
const createDialog = ref(false)
const newTaskName = ref('')
const releaseDialog = ref(false)
const nextReleaseVersion = computed(() => {
  const latestId = currentTask.value?.latestVersionId
  const latest = versions.value.find((version) => version.id === latestId)
  return latestId && !latest ? null : nextReleaseVersionNumber(latest?.versionNumber)
})
const visibilityModel = ref<TaskVisibility>('private')
const userStore = useUserStore()

const versionReferenceKey = (entityId: string, versionId: string) => `${entityId}:${versionId}`
const parseReferenceKey = (value: string) => {
  const separator = value.indexOf(':')
  return { entityId: value.slice(0, separator), versionId: value.slice(separator + 1) }
}
const languageOptions = computed(() => availableLanguageOptions.value)
const evaluationWorkflowOptions = computed(() => evaluationWorkflows.value.map((workflow) => ({ title: workflow.name, value: workflow.name, description: workflow.description ?? 'No description', labels: workflow.labels })))
const versionOptions = computed(() => versions.value.map((version) => ({ title: versionLabel(version), value: version.id })))
const selectedTaskLanguages = computed<TaskOptionLanguage[]>(() =>
  selectedLanguageKeys.value.flatMap((key) => {
    const version = loadedLanguages.value[key]
    if (!version) return []
    const { entityId: languageId } = parseReferenceKey(key)
    const languageName = languages.value.find((item) => item.id === languageId)?.name ?? languageId
    return [
      {
        id: languageId,
        name: languageName,
        elements: version.data.elements,
        connections: version.data.connections
      }
    ]
  })
)
const guideLanguages = computed<PackagedLanguage[]>(() =>
  selectedLanguageKeys.value.flatMap((key) => {
    const version = loadedLanguages.value[key]
    if (!version) return []
    const { entityId: languageId, versionId } = parseReferenceKey(key)
    return [{ languageId, versionId, name: languages.value.find((item) => item.id === languageId)?.name ?? languageId, data: version.data, includedLanguageVersions: version.includedLanguageVersions }]
  })
)
const elementOptions = computed(() => buildTaskElementOptions(selectedTaskLanguages.value))
const connectionOptions = computed(() => buildTaskConnectionOptions(selectedTaskLanguages.value))
const isOwnTask = (task: Task) => task.ownerId === userStore.userId
const ownerLabel = (ownerId: string | null | undefined) => ownerId || 'System catalog'
const visibilityIcon = (visibility: TaskVisibility) => (visibility === 'published' ? 'mdi-earth' : 'mdi-lock-outline')
const visibilityColor = (visibility: TaskVisibility) => (visibility === 'published' ? 'success' : 'warning')

const versionLabel = (version: TaskVersionInfo) => (version.kind === 'release' ? releaseVersionLabel(version) : `Checkpoint · v${version.versionNumber}`)
const workspaceLanguages = (): WorkspaceLanguageReference[] =>
  selectedLanguageKeys.value.map((key) => {
    const { entityId: languageId, versionId } = parseReferenceKey(key)
    return { languageId, versionId, source: 'required' }
  })
const sampleSolutions = (): ModelVersionReference[] =>
  selectedSolutionKeys.value.map((key) => {
    const { entityId: modelId, versionId } = parseReferenceKey(key)
    return { modelId, versionId }
  })

const contentExtensions = createTaskEditorExtensions()
const versionContent = (version: Pick<TaskVersion, 'data' | 'workspaceLanguages'>) => JSON.stringify([
  generateJSON(version.data.contentHtml, contentExtensions),
  version.data.autonomyMode,
  version.data.connectionPreviewAllowed ?? false,
  version.workspaceLanguages.map((reference) => [reference.languageId, reference.versionId, reference.source]),
  version.data.sampleSolutions.map((reference) => [reference.modelId, reference.versionId]),
  version.data.evaluationWorkflows ?? [],
  guideContent(version.data.guide)
])
const editorContent = computed(() => ({
  workspaceLanguages: workspaceLanguages(),
  data: { contentHtml: contentModel.value, autonomyMode: autonomyMode.value, connectionPreviewAllowed: connectionPreviewAllowed.value, sampleSolutions: sampleSolutions(), evaluationWorkflows: selectedEvaluationWorkflow.value ? [selectedEvaluationWorkflow.value] : [], guide: guide.value }
}))
const editorState = computed(() => versionContent(editorContent.value))
const latestState = computed(() => latestVersion.value ? versionContent(latestVersion.value) : null)
const releaseState = computed(() => latestRelease.value ? versionContent(latestRelease.value) : null)
const canSaveVersion = computed(() => Boolean(currentTask.value) && comparisonsLoaded.value && !saving.value && !versionLoading.value)
const canSaveCheckpoint = computed(() => canSaveVersion.value && editorState.value !== latestState.value)
const canRelease = computed(() => canSaveVersion.value && Boolean(nextReleaseVersion.value) && editorState.value !== releaseState.value)

const loadTasks = async () => {
  loading.value = true
  try {
    tasks.value = (
      await taskService.list(0, 100, {
        q: query.value || undefined,
        archived: taskScope.value === 'archive',
        mine: taskScope.value === 'mine'
      })
    ).data.items
  } catch {
    notifyError('Tasks could not be loaded.')
  } finally {
    loading.value = false
  }
}
const setTaskScope = (scope: 'mine' | 'all' | 'archive') => {
  if (taskScope.value === scope) return
  taskScope.value = scope
  void loadTasks()
}
let searchTimer: ReturnType<typeof setTimeout> | undefined
const searchTasks = () => {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => void loadTasks(), 250)
}
const selectTask = async (task: Task) => {
  if (saving.value) return
  comparisonsLoaded.value = false
  latestVersion.value = null
  latestRelease.value = null
  currentTask.value = task
  titleModel.value = task.name
  visibilityModel.value = task.visibility
  try {
    const entries = (await taskService.listVersions(task.id, 0, 100)).data.items
    if (currentTask.value?.id !== task.id) return
    versions.value = entries
    const target = task.latestVersionId ?? versions.value[0]?.id ?? null
    selectedVersionId.value = target
    if (target) await loadVersion(target)
    else resetEditor()
    if (currentTask.value?.id !== task.id) return
    const saved = currentVersion.value
    const released = task.latestReleaseId === target ? saved : task.latestReleaseId ? (await taskService.getVersion(task.id, task.latestReleaseId)).data : null
    if (currentTask.value?.id !== task.id) return
    latestVersion.value = saved
    latestRelease.value = released
    comparisonsLoaded.value = true
  } catch {
    notifyError('The task versions could not be loaded.')
  }
}
const resetEditor = () => {
  currentVersion.value = null
  contentModel.value = '<p></p>'
  autonomyMode.value = 'free'
  connectionPreviewAllowed.value = false
  selectedLanguageKeys.value = []
  selectedSolutionKeys.value = []
  selectedEvaluationWorkflow.value = null
  guide.value = null
}
const loadVersion = async (versionId: string | null) => {
  if (!currentTask.value || !versionId || saving.value) return
  versionLoading.value = true
  try {
    const taskId = currentTask.value.id
    const version = (await taskService.getVersion(taskId, versionId)).data
    if (currentTask.value?.id !== taskId) return
    currentVersion.value = version
    selectedVersionId.value = version.id
    contentModel.value = version.data.contentHtml
    autonomyMode.value = version.data.autonomyMode
    connectionPreviewAllowed.value = version.data.connectionPreviewAllowed ?? false
    selectedLanguageKeys.value = version.workspaceLanguages.map((item) => versionReferenceKey(item.languageId, item.versionId))
    selectedSolutionKeys.value = version.data.sampleSolutions.map((item) => versionReferenceKey(item.modelId, item.versionId))
    selectedEvaluationWorkflow.value = version.data.evaluationWorkflows?.[0] ?? null
    guide.value = version.data.guide ?? null
    await loadSelectedLanguages()
  } finally {
    versionLoading.value = false
  }
}
const loadSelectedLanguages = async () => {
  await Promise.all(
    selectedLanguageKeys.value.map(async (key) => {
      if (loadedLanguages.value[key]) return
      const { entityId: languageId, versionId } = parseReferenceKey(key)
      loadedLanguages.value[key] = (await languageService.getVersion<DiagramLanguage>(languageId, versionId)).data
    })
  )
}
const openCreate = () => {
  newTaskName.value = ''
  createDialog.value = true
}
const createTask = async () => {
  if (!newTaskName.value.trim()) return
  try {
    const task = (await taskService.create({ name: newTaskName.value.trim() })).data
    createDialog.value = false
    await loadTasks()
    await selectTask(task)
  } catch {
    notifyError('The task could not be created.')
  }
}
const saveMetadata = async () => {
  if (!currentTask.value || !titleModel.value.trim() || titleModel.value.trim() === currentTask.value.name) return
  try {
    currentTask.value = (await taskService.update(currentTask.value.id, { name: titleModel.value.trim() })).data
    await loadTasks()
  } catch {
    notifyError('The task name could not be saved.')
  }
}
const saveVisibility = async () => {
  if (!currentTask.value || visibilityModel.value === currentTask.value.visibility) return
  try {
    currentTask.value = (await taskService.update(currentTask.value.id, { visibility: visibilityModel.value })).data
    await loadTasks()
  } catch {
    visibilityModel.value = currentTask.value.visibility
    notifyError('The task visibility could not be saved.')
  }
}
const toggleVisibility = () => {
  visibilityModel.value = visibilityModel.value === 'published' ? 'private' : 'published'
  void saveVisibility()
}
const saveVersion = async (kind: TaskVersionKind, releaseName?: string) => {
  if (!currentTask.value || (kind === 'release' ? !canRelease.value : !canSaveCheckpoint.value)) return
  const [blocker] = guideBlockers(guide.value)
  if (blocker) {
    releaseDialog.value = false
    notifyError(blocker)
    return
  }
  saving.value = true
  try {
    const saved = (
      await taskService.createVersion(currentTask.value.id, {
        baseVersionId: currentTask.value.latestVersionId,
        kind,
        ...(kind === 'release' ? { releaseName: releaseName?.trim() || null } : {}),
        ...editorContent.value
      })
    ).data
    latestVersion.value = saved
    if (kind === 'release') latestRelease.value = saved
    currentTask.value = (await taskService.get(currentTask.value.id)).data
    visibilityModel.value = currentTask.value.visibility
    versions.value = (await taskService.listVersions(currentTask.value.id, 0, 100)).data.items
    currentVersion.value = saved
    selectedVersionId.value = saved.id
    releaseDialog.value = false
    await loadTasks()
  } catch (caught) {
    notifyError((caught as { response?: { data?: { message?: string } } }).response?.data?.message ?? 'The task version could not be saved.')
  } finally {
    saving.value = false
  }
}
const branchTask = async () => {
  if (!currentTask.value || !currentVersion.value) return
  try {
    const branch = (await taskService.create({ name: `${currentTask.value.name} – Branch`, parent: { taskId: currentTask.value.id, versionId: currentVersion.value.id } })).data
    await loadTasks()
    await selectTask(branch)
  } catch {
    notifyError('The task branch could not be created.')
  }
}
const toggleArchiveTask = async () => {
  if (!currentTask.value) return
  try {
    await taskService.update(currentTask.value.id, { archived: !currentTask.value.archivedAt })
    currentTask.value = null
    await loadTasks()
  } catch {
    notifyError('The task archive state could not be changed.')
  }
}
const loadCatalogs = async () => {
  evaluationWorkflows.value = (await evaluationService.listWorkflows()).data
  languages.value = (await languageService.list(0, 100, { archived: false })).data.items
  const languageReleases = await Promise.all(languages.value.map(async (language) => ({ language, versions: (await languageService.listVersions(language.id, 0, 100)).data.items.filter((version) => version.kind === 'release') })))
  availableLanguageOptions.value = languageReleases.flatMap(({ language, versions: entries }) => entries.map((version) => ({ title: `${language.name} · ${releaseVersionLabel(version)}`, value: versionReferenceKey(language.id, version.id) })))
  // A shared model keeps its releases in collab-kit, where the API cannot check or read a sample solution.
  const models = (await modelService.list(0, 100, { archived: false })).data.items.filter((model) => !linkOf(model.preferences))
  const releases = await Promise.all(models.map(async (model) => ({ model, versions: (await modelService.listVersions(model, 0, 100)).data.items.filter((version) => version.kind === 'release') })))
  solutionOptions.value = releases.flatMap(({ model, versions: entries }) => entries.map((version) => ({ title: `${model.name} · ${version.releaseName ?? `v${version.versionNumber}`}`, value: versionReferenceKey(model.id, version.id) })))
}

onBeforeUnmount(() => {
  if (searchTimer) clearTimeout(searchTimer)
})

onMounted(async () => {
  try {
    await userStore.ensureGlobalRole()
    await Promise.all([loadTasks(), loadCatalogs()])
  } catch {
    notifyError('The task catalog could not be initialized.')
  }
})
</script>

<style scoped>
.task-view-container {
  height: calc(100vh - var(--v-layout-top, 0px));
  display: flex;
  flex-direction: column;
}
.task-layout {
  display: flex;
  flex: 1;
  min-height: 0;
  gap: 12px;
}
.task-sidebar {
  width: 300px;
  min-width: 260px;
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  align-items: stretch;
}
.task-list {
  flex: 1;
  overflow-y: auto;
  align-content: flex-start;
}
.task-list :deep(.v-list) {
  align-content: flex-start;
}
.task-scope-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(86px, 1fr));
  gap: 4px;
  padding: 6px 8px;
}
.task-scope-grid :deep(.v-btn) {
  min-width: 0;
  min-height: 36px;
  padding-inline: 6px;
  white-space: normal;
  line-height: 1.1;
  text-transform: none;
}
.task-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  color: rgba(var(--v-theme-on-surface), 0.68);
  font-size: 11px;
}
.task-legend span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.task-owner-dot {
  display: inline-block;
  width: 9px;
  height: 9px;
  margin-right: 7px;
  border-radius: 50%;
  flex: 0 0 9px;
}
.task-owner-dot--mine {
  background: rgb(var(--v-theme-primary));
}
.task-owner-dot--other {
  background: rgb(var(--v-theme-secondary));
}
.task-editor {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.task-editor-content {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.task-name-field {
  flex: 1 1 220px;
  min-width: 0;
}
.task-settings {
  display: grid;
  grid-template-columns: 2fr minmax(190px, 1fr) 2fr;
  gap: 10px;
  margin-bottom: 10px;
  align-items: start;
}
.task-setting-field,
.task-behavior-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.task-setting-field__label {
  color: rgba(var(--v-theme-on-surface), 0.66);
  font-size: 14px;
  line-height: 16px;
}
.task-behavior-field :deep(.autonomy-trigger) {
  justify-content: flex-start;
  width: 100%;
  min-height: 40px;
}
.task-rich-editor {
  flex: 1;
  min-height: 300px;
}
.version-select {
  max-width: 300px;
}
</style>
