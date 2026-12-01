<template>
  <v-container fluid class="pa-3 task-view-container">
    <div class="d-flex align-center mb-3 ga-2">
      <div>
        <h1 class="text-h5">Tasks</h1>
        <p class="text-medium-emphasis mb-0">Shared, versioned tasks for all administrators.</p>
      </div>
      <v-spacer />
      <span data-tour="task-tour-button">
        <TourList ref="tourPlan" :tour-ids="tourIds" locale="en" title="Task tours" subtitle="Click a tour to start it." label="Open the tour plan" :show-badge="false" show-toggle-bar highlight-incomplete />
      </span>
      <div class="tour-anchor">
        <v-btn data-tour="task-new" prepend-icon="mdi-plus" color="primary" @click="openCreate">New task</v-btn>
        <TourBeacon tour-id="tasks-static" class="tour-corner" />
      </div>
    </div>

    <div class="task-layout">
      <SidebarFrame v-model:width="sidebarWidth" side="left" :min-width="272" :max-width="572" class="task-sidebar-frame" data-tour="task-sidebar">
        <v-card class="task-sidebar" variant="outlined">
          <v-card-text class="d-flex align-center ga-1 pa-2 flex-grow-0" data-tour="task-search">
            <v-text-field v-model="query" label="Search tasks" density="compact" prepend-inner-icon="mdi-magnify" clearable hide-details @update:model-value="searchTasks" />
            <v-menu location="bottom end">
              <template #activator="{ props: menuProps }">
                <v-btn v-bind="menuProps" data-tour="task-sort" icon="mdi-sort" size="small" variant="text" title="Sort tasks" aria-label="Sort tasks" />
              </template>
              <v-list density="compact">
                <v-list-item v-for="option in sortOptions" :key="option.value" :title="option.title" :active="taskSort === option.value" color="primary" @click="taskSort = option.value" />
              </v-list>
            </v-menu>
          </v-card-text>
          <div class="task-scope-grid" role="tablist" aria-label="Task filters" data-tour="task-tabs">
            <div class="tour-anchor d-grid">
              <v-btn :color="taskScope === 'collections' ? 'primary' : undefined" :variant="taskScope === 'collections' ? 'tonal' : 'text'" @click="setTaskScope('collections')">Collections</v-btn>
            </div>
            <v-btn :color="taskScope === 'all' ? 'primary' : undefined" :variant="taskScope === 'all' ? 'tonal' : 'text'" @click="setTaskScope('all')">All Tasks</v-btn>
            <v-btn :color="taskScope === 'archive' ? 'primary' : undefined" :variant="taskScope === 'archive' ? 'tonal' : 'text'" @click="setTaskScope('archive')">Archive</v-btn>
          </div>
          <v-chip-group v-model="ownerFilters" multiple column class="px-3" aria-label="Filter tasks by owner" data-tour="task-filters">
            <v-chip v-for="option in ownerFilterOptions" :key="option.value" :value="option.value" size="small" variant="outlined" filter>
              <TaskOwnerDot :kind="option.value" />{{ option.title }}
            </v-chip>
          </v-chip-group>
          <v-divider />
          <v-list density="compact" nav class="task-list" data-tour="task-list">
            <v-list-item v-if="taskScope === 'collections'" data-tour="task-new-collection" title="New collection" prepend-icon="mdi-plus" @click="openCollectionName()" />
            <template v-for="group in listGroups" :key="group.key">
              <v-list-subheader v-if="group.heading">{{ group.heading }}</v-list-subheader>
              <v-list-item v-if="group.title" class="task-group" :data-tour="group.collection ? 'task-collection' : undefined" :aria-expanded="isOpen(group.key)" @click="toggleGroup(group.key)">
                <template #prepend>
                  <v-icon size="18" class="mr-1">{{ isOpen(group.key) ? 'mdi-chevron-down' : 'mdi-chevron-right' }}</v-icon>
                  <TaskOwnerDot v-if="group.collection" :kind="ownerKind(group.collection)" />
                </template>
                <v-list-item-title class="text-wrap font-weight-medium" :title="group.collection ? `Collection by ${ownerLabel(group.collection.ownerId)}` : undefined">{{ group.title }} ({{ group.tasks.length }})</v-list-item-title>
                <template v-if="group.collection" #append>
                  <v-btn :icon="isFavoriteCollection(group.collection.id) ? 'mdi-star' : 'mdi-star-outline'" :color="isFavoriteCollection(group.collection.id) ? 'warning' : undefined" size="x-small" variant="text" title="Favorite collection" aria-label="Favorite collection" :aria-pressed="isFavoriteCollection(group.collection.id)" @click.stop="toggleFavorite('collections', group.collection.id)" @keydown.stop />
                  <v-menu location="bottom end">
                    <template #activator="{ props: menuProps }">
                      <v-btn v-bind="menuProps" icon="mdi-dots-vertical" size="x-small" variant="text" title="Collection actions" aria-label="Collection actions" @click.stop @keydown.stop />
                    </template>
                    <v-list density="compact">
                      <v-list-item title="Duplicate" prepend-icon="mdi-content-copy" @click="openCollectionName({ source: group.collection })" />
                      <template v-if="ownerKind(group.collection) === 'mine'">
                        <v-list-item title="Rename" prepend-icon="mdi-pencil-outline" @click="openCollectionName({ collection: group.collection })" />
                        <v-list-item title="Delete" prepend-icon="mdi-delete-outline" @click="collectionToDelete = group.collection ?? null" />
                      </template>
                    </v-list>
                  </v-menu>
                </template>
              </v-list-item>
              <template v-if="!group.title || isOpen(group.key)">
                <template v-if="group.collection && ownerKind(group.collection) === 'mine'">
                  <v-list-item class="ml-3 task-quick-add text-primary" title="Add tasks" prepend-icon="mdi-playlist-plus" rounded="lg" @click="openQuickAdd(group.collection.id)" />
                  <p v-if="group.tasks.length > 1 && taskSort !== 'default'" class="ml-6 mb-1 text-caption text-medium-emphasis">Switch to “Default order” to reorder.</p>
                </template>
                <draggable :model-value="group.tasks" item-key="id" handle=".task-handle" ghost-class="task-row--ghost" :animation="150" :disabled="!canReorder(group)" @update:model-value="reorderGroup(group, $event)">
                  <template #item="{ element: task, index }">
                    <div class="d-flex align-center" :class="{ 'ml-3': group.title }">
                      <span v-if="canReorder(group)" class="task-handle" role="button" tabindex="0" :data-handle="`${group.key}:${task.id}`" title="Drag to reorder, or use the arrow keys" :aria-label="`Reorder ${task.name} with the arrow keys`" @keydown.up.prevent="moveTask(group, index, -1)" @keydown.down.prevent="moveTask(group, index, 1)"><v-icon size="18">mdi-drag-vertical</v-icon></span>
                      <TaskListItem class="flex-grow-1 task-row" :task="task" :owner-kind="ownerKind(task)" :owner-label="ownerLabel(task.ownerId)" :memberships="membershipsOf(task.id, group.collection?.id)" :membership-label="group.collection ? 'Also in' : 'In collections'" :empty-label="taskScope === 'collections' ? undefined : 'No collection'" :active="task.id === currentTask?.id" :favorite="favorites.taskIds.includes(task.id)" :own-collections="ownCollections" @select="selectTask(task)" @toggle-favorite="toggleFavorite('tasks', task.id)" @toggle-collection="toggleTask($event, task.id)" @new-collection="openCollectionName({ taskId: task.id })" />
                    </div>
                  </template>
                </draggable>
              </template>
            </template>
            <v-list-item v-if="!loading && taskScope !== 'collections' && visibleTasks.length === 0" disabled :title="tasks.length ? 'No tasks match the filter.' : 'No tasks available.'" />
            <v-list-item v-else-if="!loading && taskScope === 'collections' && listGroups.length === 0" disabled title="No collections match." />
          </v-list>
        </v-card>
      </SidebarFrame>

      <v-card v-if="currentTask" class="task-editor" variant="outlined" data-tour="task-editor">
        <v-card-title class="d-flex flex-wrap align-center ga-2 flex-shrink-0">
          <v-text-field v-model="titleModel" data-tour="task-name" label="Task name" density="compact" variant="outlined" hide-details class="task-name-field" @blur="saveMetadata" />
          <v-chip v-if="currentVersion" size="small" :color="currentVersion.kind === 'release' ? 'success' : 'warning'" variant="tonal">
            {{ versionLabel(currentVersion) }}
          </v-chip>
          <v-chip size="small" variant="tonal" prepend-icon="mdi-account-outline">Owner: {{ ownerLabel(currentTask.ownerId) }}</v-chip>
          <v-chip v-if="currentVersion?.kind === 'release'" size="small" variant="tonal" prepend-icon="mdi-account-check-outline">Release by {{ ownerLabel(currentVersion.createdBy) }}</v-chip>
          <v-btn data-tour="task-branch" icon="mdi-source-branch" variant="text" title="Create branch" :disabled="!currentVersion" @click="branchTask" />
          <v-btn data-tour="task-visibility" :icon="visibilityIcon(visibilityModel)" :color="visibilityColor(visibilityModel)" variant="tonal" :title="visibilityModel === 'published' ? 'Published — click to make private' : 'Private — click to publish'" @click="toggleVisibility" />
          <v-btn data-tour="task-archive" :icon="currentTask.archivedAt ? 'mdi-archive-arrow-up-outline' : 'mdi-archive-outline'" variant="text" :title="currentTask.archivedAt ? 'Restore task' : 'Archive task'" @click="toggleArchiveTask" />
          <v-btn data-tour="task-checkpoint" icon="mdi-content-save-outline" variant="tonal" color="success" title="Save checkpoint" aria-label="Save checkpoint" :loading="saving" :disabled="!canSaveCheckpoint" @click="saveVersion('checkpoint')" />
          <v-btn data-tour="task-release" icon="mdi-tag-outline" variant="tonal" color="medium-gray" title="Create release" aria-label="Create release" :loading="saving" :disabled="!canRelease" @click="releaseDialog = true" />
        </v-card-title>
        <v-divider />
        <v-card-text class="task-editor-content">
          <div class="task-settings tour-anchor" data-tour="task-settings">
            <div class="task-setting-field" data-tour="task-setting-languages">
              <span id="task-workspace-languages-label" class="task-setting-field__label">Workspace languages</span>
              <v-select v-model="selectedLanguageKeys" :items="languageOptions" aria-labelledby="task-workspace-languages-label" multiple chips closable-chips density="compact" variant="outlined" hide-details @update:model-value="loadSelectedLanguages" />
            </div>
            <div class="task-behavior-field" data-tour="task-setting-behaviour">
              <span id="task-modeling-behavior-label" class="task-setting-field__label">Modeling behavior</span>
              <AutonomyControls :mode="autonomyMode" :connection-preview-allowed="connectionPreviewAllowed" @update:mode="autonomyMode = $event" @update:connection-preview-allowed="connectionPreviewAllowed = $event" />
            </div>
            <div class="task-setting-field" data-tour="task-setting-solutions">
              <span id="task-sample-solutions-label" class="task-setting-field__label">Sample solution releases</span>
              <v-select v-model="selectedSolutionKeys" :items="solutionOptions" aria-labelledby="task-sample-solutions-label" multiple chips closable-chips density="compact" variant="outlined" hide-details />
            </div>
            <div class="task-setting-field" data-tour="task-setting-evaluation">
              <span id="task-evaluation-workflows-label" class="task-setting-field__label">Evaluation workflows</span>
              <v-select v-model="selectedEvaluationWorkflow" :items="evaluationWorkflowOptions" aria-labelledby="task-evaluation-workflows-label" density="compact" variant="outlined" clearable hide-details>
                <template #item="{ props: itemProps, item }"><v-list-item v-bind="itemProps" :subtitle="item.raw.description"><template #append><v-chip v-for="(value, key) in item.raw.labels" :key="String(key)" size="x-small" class="ml-1">{{ key }}={{ value }}</v-chip></template></v-list-item></template>
              </v-select>
              <p class="text-caption text-medium-emphasis mt-2">Tasks with a sample solution use the graph comparison by default. Select a workflow to override it.</p>
            </div>
            <div class="task-setting-field tour-anchor" data-tour="task-guided">
              <TourBeacon tour-id="tasks-guided" class="tour-corner" />
              <span class="task-setting-field__label">Guided steps</span>
              <v-btn :prepend-icon="guide ? 'mdi-pencil-outline' : 'mdi-plus'" variant="tonal" :disabled="!guideLanguages.length || versionLoading" @click="guideOpen = true">{{ guide ? `Edit ${guide.steps.length} ${guide.steps.length === 1 ? 'step' : 'steps'}` : 'Add guided steps' }}</v-btn>
              <p class="text-caption text-medium-emphasis mt-2">{{ guideLanguages.length ? 'In learning paths, the pirate leads learners through these steps and checks each one. The task text is not shown then.' : 'Select a workspace language first.' }}</p>
            </div>
          </div>

          <TaskRichEditor v-model="contentModel" data-tour="task-text" :element-options="elementOptions" :connection-options="connectionOptions" class="task-rich-editor" />

          <div class="d-flex align-center ga-2 mt-3" data-tour="task-version">
            <v-select v-model="selectedVersionId" :items="versionOptions" label="Loaded version" density="compact" variant="outlined" hide-details class="version-select" :disabled="saving || versionLoading" @update:model-value="loadVersion" />
          </div>
        </v-card-text>
      </v-card>

      <v-card v-else class="task-editor d-flex align-center justify-center" variant="outlined" data-tour="task-editor">
        <div class="text-center text-medium-emphasis">
          <v-icon size="48">mdi-clipboard-text-outline</v-icon>
          <div class="mt-2">Select a task or create a new one.</div>
        </div>
      </v-card>
    </div>

    <v-dialog v-model="createDialog" max-width="520" :persistent="tourRunning">
      <v-card data-tour="task-create-dialog">
        <v-card-title>Create task</v-card-title>
        <v-card-text><v-text-field v-model="newTaskName" label="Task name" autofocus @keyup.enter="createTask" /></v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="createDialog = false">Cancel</v-btn><v-btn color="primary" :disabled="!newTaskName.trim()" :loading="creating" @click="createTask">Create</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <v-dialog :model-value="Boolean(collectionName)" max-width="520" @update:model-value="collectionName = null">
      <v-card>
        <v-card-title>{{ collectionName?.collection ? 'Rename collection' : collectionName?.source ? 'Duplicate collection' : 'New collection' }}</v-card-title>
        <v-card-text>
          <v-text-field v-model="collectionNameDraft" label="Collection name" maxlength="256" autofocus @keyup.enter="saveCollectionName" />
          <p class="text-caption text-medium-emphasis mb-0">Collections are visible to all administrators. Only you can change yours.</p>
        </v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="collectionName = null">Cancel</v-btn><v-btn color="primary" :disabled="!collectionNameDraft.trim()" :loading="collectionBusy" @click="saveCollectionName">Save</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <v-dialog :model-value="Boolean(collectionToDelete)" max-width="520" @update:model-value="collectionToDelete = null">
      <v-card>
        <v-card-title>Delete collection</v-card-title>
        <v-card-text>Delete “{{ collectionToDelete?.name }}” for all administrators? The tasks are kept.</v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="collectionToDelete = null">Cancel</v-btn><v-btn color="error" @click="deleteCollection">Delete</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <TaskCollectionQuickAdd :collection="quickAddCollection" :tasks="quickAddTasks" :loading="quickAddLoading" :favorite-ids="favorites.taskIds" :owner-kind="ownerKind" @toggle="quickAddCollection && toggleTask(quickAddCollection, $event)" @close="quickAddId = null" />

    <TaskGuideEditor v-if="guideOpen && currentTask" ref="guideEditor" v-model:guide="guide" :languages="guideLanguages" :task-id="currentTask.id" :content="editorContent" :task-name="currentTask.name" :saving="saving" :can-save="canSaveCheckpoint" :can-release="canRelease" @save="saveVersion('checkpoint')" @release="releaseDialog = true" @close="guideOpen = false" />

    <DialogReleaseVersion v-if="nextReleaseVersion" v-model="releaseDialog" subject="task" :version-number="nextReleaseVersion" :busy="saving" @confirm="saveVersion('release', $event)" />
  </v-container>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import TaskOwnerDot from '@/components/tasks/TaskOwnerDot.vue'
import { generateJSON } from '@tiptap/core'
import draggable from 'vuedraggable'
import TaskRichEditor from '@/components/tasks/TaskRichEditor.vue'
import TaskListItem from '@/components/tasks/TaskListItem.vue'
import TaskCollectionQuickAdd from '@/components/tasks/TaskCollectionQuickAdd.vue'
import { useTaskCollections } from '@/composables/useTaskCollections'
import TaskGuideEditor from '@/components/tasks/TaskGuideEditor.vue'
import DialogReleaseVersion from '@/components/dialog/DialogReleaseVersion.vue'
import { buildTaskConnectionOptions, buildTaskElementOptions, createTaskEditorExtensions, type TaskOptionLanguage } from '@/components/tasks/taskEditorExtensions'
import AutonomyControls from '@/components/modeling/controls/AutonomyControls.vue'
import TourBeacon from '@/components/tours/TourBeacon.vue'
import TourList from '@/components/tours/TourList.vue'
import { useTours } from '@/composables/useTours'
import { createTaskTourContext } from '@/tours/taskTourContext'
import { useTaskTours } from '@/composables/useTaskTours'
import SidebarFrame from '@/components/modeling/sidebars/SidebarFrame.vue'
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
import type { Task, TaskCollection, TaskVersion, TaskVersionInfo, TaskVersionKind, TaskVisibility } from '@/services/api/types/task'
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
const sidebarWidth = ref(402)
const taskScope = ref<'all' | 'collections' | 'archive'>('collections')
const sortOptions = [
  { value: 'default', title: 'Default order' },
  { value: 'name', title: 'Name A–Z' },
  { value: 'newest', title: 'Newest first' }
] as const
const taskSort = ref<(typeof sortOptions)[number]['value']>('default')
const ownerFilterOptions = [
  { value: 'mine', title: 'Mine' },
  { value: 'others', title: 'Others' },
  { value: 'system', title: 'System' }
] as const
type OwnerKind = (typeof ownerFilterOptions)[number]['value']
// No selected filter shows every task.
const ownerFilters = ref<OwnerKind[]>([])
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
// Seeded baseline tasks and collections have an empty owner ID.
const ownerKind = ({ ownerId }: { ownerId: string }): OwnerKind => (!ownerId ? 'system' : ownerId === userStore.userId ? 'mine' : 'others')
const matchesOwnerFilter = (item: { ownerId: string }) => !ownerFilters.value.length || ownerFilters.value.includes(ownerKind(item))
const visibleTasks = computed(() => tasks.value.filter(matchesOwnerFilter))

const { collections, favorites, load: loadCollections, toggleFavorite, toggleTask, create: createCollection, reorder: reorderCollection, rename: renameCollection, remove: removeCollection } = useTaskCollections()
const ownCollections = computed(() => collections.value.filter((collection) => ownerKind(collection) === 'mine'))
const isFavoriteCollection = (id: string) => favorites.value.collectionIds.includes(id)
// Favorite collections come first, then own, colleagues' and system ones: the first entry is the one shown in a task row.
const membershipsByTask = computed(() => {
  const rank: Record<OwnerKind, number> = { mine: 0, others: 1, system: 2 }
  const entries = collections.value
    .map((collection) => ({ id: collection.id, name: collection.name, ownerKind: ownerKind(collection), taskIds: collection.taskIds }))
    .sort((a, b) => Number(isFavoriteCollection(b.id)) - Number(isFavoriteCollection(a.id)) || rank[a.ownerKind] - rank[b.ownerKind])
  const byTask = new Map<string, typeof entries>()
  for (const entry of entries) {
    for (const taskId of entry.taskIds) byTask.set(taskId, [...(byTask.get(taskId) ?? []), entry])
  }
  return byTask
})
const membershipsOf = (taskId: string, excludedId?: string) => (membershipsByTask.value.get(taskId) ?? []).filter((entry) => entry.id !== excludedId)
const sortTasks = (items: Task[]) => {
  if (taskSort.value === 'name') return [...items].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))
  if (taskSort.value === 'newest') return [...items].sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt))
  return items
}
type TaskGroup = { key: string; title: string; tasks: Task[]; collection?: TaskCollection; heading?: string }
// Without favorites, All Tasks (like Archive) is one untitled group. In Collections, the owner filter applies to the collections.
const listGroups = computed<TaskGroup[]>(() => {
  if (taskScope.value !== 'collections') {
    const sorted = sortTasks(visibleTasks.value)
    const starred = taskScope.value === 'all' ? sorted.filter((task) => favorites.value.taskIds.includes(task.id)) : []
    if (!starred.length) return [{ key: 'tasks', title: '', tasks: sorted }]
    return [
      { key: 'favorite-tasks', title: 'Favorite tasks', tasks: starred },
      { key: 'more-tasks', title: 'More tasks', tasks: sorted.filter((task) => !starred.includes(task)) }
    ]
  }
  const byId = new Map(tasks.value.map((task) => [task.id, task]))
  const grouped: TaskGroup[] = collections.value
    .filter(matchesOwnerFilter)
    .sort((a, b) => Number(isFavoriteCollection(b.id)) - Number(isFavoriteCollection(a.id)))
    .map((collection) => ({
      key: collection.id,
      title: collection.name,
      collection,
      tasks: sortTasks(collection.taskIds.flatMap((id) => byId.get(id) ?? []))
    }))
  const collected = new Set(collections.value.flatMap((collection) => collection.taskIds))
  const unsorted = sortTasks(visibleTasks.value.filter((task) => !collected.has(task.id)))
  const groups: TaskGroup[] = [...grouped, ...(!ownerFilters.value.length || unsorted.length ? [{ key: 'unsorted', title: 'Unsorted', tasks: unsorted }] : [])]
  // A search only keeps groups with a hit.
  const shown = query.value ? groups.filter((group) => group.tasks.length) : groups
  const isStarred = (group: TaskGroup) => Boolean(group.collection && isFavoriteCollection(group.collection.id))
  if (!shown.some(isStarred)) return shown
  const firstOther = shown.findIndex((group) => !isStarred(group))
  return shown.map((group, index) => ({ ...group, heading: index === 0 ? 'Favorite collections' : index === firstOther ? 'More collections' : undefined }))
})
const canReorder = (group: TaskGroup) => Boolean(group.collection && ownerKind(group.collection) === 'mine' && taskSort.value === 'default' && !query.value && group.tasks.length > 1)
const reorderGroup = (group: TaskGroup, ordered: Task[]) => {
  if (!group.collection || !canReorder(group)) return
  // Archived tasks are not listed here and keep their positions.
  const visible = new Set(ordered.map((task) => task.id))
  let next = 0
  return reorderCollection(group.collection, group.collection.taskIds.map((id) => (visible.has(id) ? ordered[next++].id : id)))
}
const moveTask = async (group: TaskGroup, index: number, offset: -1 | 1) => {
  const target = index + offset
  if (target < 0 || target >= group.tasks.length) return
  const ordered = [...group.tasks]
  ordered.splice(target, 0, ...ordered.splice(index, 1))
  const handle = `${group.key}:${group.tasks[index].id}`
  void reorderGroup(group, ordered)
  await nextTick()
  document.querySelector<HTMLElement>(`[data-handle="${handle}"]`)?.focus()
}
const openGroups = ref<string[]>(['favorite-tasks', 'more-tasks'])
// A search opens every remaining group.
const isOpen = (key: string) => Boolean(query.value) || openGroups.value.includes(key)
const toggleGroup = (key: string) => {
  openGroups.value = openGroups.value.includes(key) ? openGroups.value.filter((item) => item !== key) : [...openGroups.value, key]
}

const collectionName = ref<{ collection?: TaskCollection; source?: TaskCollection; taskId?: string } | null>(null)
const collectionNameDraft = ref('')
const collectionBusy = ref(false)
const collectionToDelete = ref<TaskCollection | null>(null)
const openCollectionName = (target: { collection?: TaskCollection; source?: TaskCollection; taskId?: string } = {}) => {
  collectionNameDraft.value = target.collection?.name ?? (target.source ? `${target.source.name} – Copy`.slice(0, 256) : '')
  collectionName.value = target
}
const saveCollectionName = async () => {
  const target = collectionName.value
  const name = collectionNameDraft.value.trim()
  if (!target || !name || collectionBusy.value) return
  collectionBusy.value = true
  try {
    if (target.collection) {
      if (await renameCollection(target.collection.id, name)) collectionName.value = null
      return
    }
    const createdId = await createCollection(name, target.source?.taskIds ?? (target.taskId ? [target.taskId] : []))
    if (!createdId) return
    openGroups.value = [...openGroups.value, createdId]
    revealOwnItems()
    collectionName.value = null
  } finally {
    collectionBusy.value = false
  }
}
const quickAddId = ref<string | null>(null)
const quickAddTasks = ref<Task[]>([])
const quickAddLoading = ref(false)
const quickAddCollection = computed(() => collections.value.find((collection) => collection.id === quickAddId.value) ?? null)
const openQuickAdd = async (collectionId: string) => {
  quickAddId.value = collectionId
  quickAddLoading.value = true
  try {
    // Independent of the sidebar search.
    quickAddTasks.value = await fetchTasks({ archived: false })
  } catch {
    notifyError('Tasks could not be loaded.')
  } finally {
    quickAddLoading.value = false
  }
}
const deleteCollection = async () => {
  const target = collectionToDelete.value
  collectionToDelete.value = null
  if (target) await removeCollection(target.id)
}
// A new task or collection must not be hidden by the active filter.
const revealOwnItems = () => {
  if (ownerFilters.value.length && !ownerFilters.value.includes('mine')) ownerFilters.value = [...ownerFilters.value, 'mine']
}
const revealNewTask = () => {
  revealOwnItems()
  if (!openGroups.value.includes('unsorted')) openGroups.value = [...openGroups.value, 'unsorted']
}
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

const fetchTasks = async (options: { q?: string; archived: boolean }) => {
  const items: Task[] = []
  let total = 0
  do {
    const page = (await taskService.list(items.length, 100, options)).data
    items.push(...page.items)
    total = page.items.length ? page.total : 0
  } while (items.length < total)
  return items
}
let latestLoad = 0
const loadTasks = async () => {
  const load = ++latestLoad
  loading.value = true
  try {
    // The owner filter runs in the browser, so every page is needed.
    const items = await fetchTasks({ q: query.value || undefined, archived: taskScope.value === 'archive' })
    if (load !== latestLoad) return
    tasks.value = items
  } catch {
    notifyError('Tasks could not be loaded.')
  } finally {
    if (load === latestLoad) loading.value = false
  }
}
const setTaskScope = (scope: 'all' | 'collections' | 'archive') => {
  if (taskScope.value === scope) return
  taskScope.value = scope
  // Picks up changes that colleagues made in the meantime.
  if (scope === 'collections') void loadCollections()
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
const creating = ref(false)
const createTask = async () => {
  if (!newTaskName.value.trim() || creating.value) return
  creating.value = true
  try {
    const task = (await taskService.create({ name: newTaskName.value.trim() })).data
    revealNewTask()
    await loadTasks()
    await selectTask(task)
    createDialog.value = false
  } catch {
    notifyError('The task could not be created.')
  } finally {
    creating.value = false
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
    revealNewTask()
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

const tourPlan = ref<InstanceType<typeof TourList> | null>(null)
const pageReady = ref(false)
const guideEditor = ref<InstanceType<typeof TaskGuideEditor> | null>(null)
const { tours: pageTours } = useTours()
const tourRunning = computed(() => pageTours.value.some((tour) => tour.active))
const { tourIds } = useTaskTours(
  createTaskTourContext({
    currentTaskId: () => currentTask.value?.id ?? null,
    taskReady: () => comparisonsLoaded.value && !versionLoading.value,
    createDialog,
    newTaskName,
    languageOptions,
    selectedLanguageKeys,
    loadSelectedLanguages,
    elementOptions,
    connectionOptions,
    content: contentModel,
    saved: () => comparisonsLoaded.value && !saving.value && latestState.value !== null && editorState.value === latestState.value,
    guide: () => guide.value,
    guideOpen,
    writeGuideText: (html) => guideEditor.value?.writeText(html)
  }),
  pageReady,
  () => tourPlan.value?.show()
)

onBeforeUnmount(() => {
  if (searchTimer) clearTimeout(searchTimer)
})

onMounted(async () => {
  try {
    await userStore.ensureGlobalRole()
    const catalogs = loadCatalogs()
    await Promise.all([loadTasks(), loadCollections()])
    pageReady.value = true
    await catalogs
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
}
/* The frame's right padding is the gap between both panes; the resize handle sits centered in it. */
.task-sidebar-frame.sidebar-frame {
  padding-right: 12px;
  border-right: 0;
  background: transparent;
}
.task-sidebar-frame :deep(.sidebar-frame__body) {
  background: transparent;
}
.task-sidebar-frame :deep(.sidebar-frame__resize) {
  width: 12px;
  border-radius: 4px;
}
.task-sidebar {
  flex: 1;
  min-height: 0;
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
  grid-template-columns: repeat(auto-fit, minmax(72px, 1fr));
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
.tour-anchor {
  position: relative;
}
.tour-corner {
  position: absolute;
  top: -6px;
  right: -4px;
}
.task-row {
  min-width: 0;
  margin-bottom: 4px;
}
.task-handle {
  flex-shrink: 0;
  cursor: grab;
}
.task-row--ghost {
  opacity: 0.4;
}
.task-quick-add :deep(.v-list-item__prepend > .v-list-item__spacer) {
  width: 8px;
}
.task-group :deep(.v-list-item__prepend > .v-list-item__spacer) {
  width: 4px;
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
