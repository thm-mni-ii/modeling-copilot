<template>
  <v-container class="py-8" max-width="1200">
    <div class="d-flex align-center mb-6 ga-3">
      <div>
        <h1 class="text-h4">My Models</h1>
        <p class="text-medium-emphasis mb-0">Models, checkpoints, and releases.</p>
      </div>
      <v-spacer /><v-btn variant="tonal" prepend-icon="mdi-clipboard-text-outline" @click="taskDialog = true">From task</v-btn><v-btn color="primary" prepend-icon="mdi-plus" :loading="creating" @click="createModel">New Model</v-btn>
    </div>
    <!-- Rechts neben den Reitern die Touren zu Gruppenmodellen; nur dort ist die Tour angemeldet. -->
    <div class="d-flex align-center mb-3">
      <v-tabs v-model="viewTab"><v-tab value="free">My Models</v-tab><v-tab value="tasks">Tasks</v-tab><v-tab value="groups">Group Models</v-tab><v-tab value="join">Join Model</v-tab><v-tab value="archive">Archive</v-tab></v-tabs>
      <v-spacer />
      <!-- Der blaue Punkt zeigt die Tour an, solange sie nicht gemacht ist; sie startet nicht von selbst. -->
      <TourBeacon v-for="id in viewTab === 'groups' ? [groupModelsTour.id] : []" :key="id" :tour-id="id" class="mr-2" />
      <TourList v-if="viewTab === 'groups'" :tour-ids="[groupModelsTour.id]" locale="en" title="Group tours" subtitle="Click a tour to start it." label="Open the group tours" :show-badge="false" />
    </div>
    <GroupModels v-if="viewTab === 'groups'" @loaded="groupsReady = true" />
    <JoinPanel v-if="viewTab === 'join'" autofocus />
    <v-text-field v-show="listTab" :model-value="query" label="Search models" density="compact" prepend-inner-icon="mdi-magnify" clearable class="mb-3" @update:model-value="searchModels" />
    <v-data-table-server v-if="listTab" v-model:page="page" v-model:items-per-page="itemsPerPage" v-model:sort-by="sortBy" :expanded="expanded" :headers="headers" :items="models" :items-length="tableTotal" :loading="loading" item-value="id" show-expand hover must-sort @click:row="toggleExpanded" @update:options="updateTableOptions" @update:expanded="setExpanded">
      <template #[`item.updatedAt`]="{ item }">{{ formattedDate(asModel(item).updatedAt) }}</template>
      <template #[`item.taskVersion`]="{ item }">{{ taskName(asModel(item)) }}</template>
      <template #[`item.actions`]="{ item }"
        ><v-btn size="small" color="primary" @click.stop="openModel(asModel(item).id)">Open</v-btn><v-btn size="small" variant="text" @click.stop="openRename(asModel(item))">Change name</v-btn><v-btn size="small" variant="text" @click.stop="setArchived(asModel(item), viewTab !== 'archive')">{{ viewTab === 'archive' ? 'Restore' : 'Archive' }}</v-btn></template
      >
      <template #expanded-row="{ columns, item }"
        ><tr>
          <td :colspan="columns.length" class="pa-4">
            <v-tabs v-model="expandedTab" density="compact"><v-tab value="versions">Releases</v-tab><v-tab value="saves">All Saves</v-tab></v-tabs
            ><v-window v-model="expandedTab" class="pt-2"
              ><v-window-item value="versions"><ModelSnapshotList :entries="releaseVersions(asModel(item).id)" empty-text="No releases yet." @preview="openPreview(asModel(item), $event)" @branch="branch(asModel(item), $event)" /></v-window-item
              ><v-window-item value="saves"><ModelSnapshotList :entries="versions[asModel(item).id] ?? []" @preview="openPreview(asModel(item), $event)" @branch="branch(asModel(item), $event)" /></v-window-item
            ></v-window>
          </td></tr
      ></template>
    </v-data-table-server>

    <v-dialog v-model="renameDialog" max-width="520"
      ><v-card
        ><v-card-title>Change model name</v-card-title><v-card-text><v-text-field v-model="editedName" label="Model name" autofocus /></v-card-text><v-card-actions><v-spacer /><v-btn @click="renameDialog = false">Cancel</v-btn><v-btn color="primary" :disabled="!editedName.trim()" @click="saveName">Change name</v-btn></v-card-actions></v-card
      ></v-dialog
    >
    <v-dialog v-model="previewDialog" max-width="1000"
      ><v-card
        ><v-card-title class="d-flex align-center">Preview · {{ previewTitle }}<v-spacer /><v-btn icon="mdi-chevron-left" :disabled="previewIndex <= 0" @click="movePreview(-1)" /><v-btn icon="mdi-chevron-right" :disabled="previewIndex >= previewEntries.length - 1" @click="movePreview(1)" /></v-card-title
        ><v-card-subtitle v-if="previewEntries[previewIndex]">{{ snapshotLabel(previewEntries[previewIndex]) }}</v-card-subtitle
        ><v-card-text
          ><ModelSnapshotPreview :data="previewData" :height="600" /><v-expansion-panels v-if="previewTaskEdit && previewTaskHtml" class="mt-3" variant="accordion"
            ><v-expansion-panel title="Edits in this model state"
              ><v-expansion-panel-text><TaskEditEditor :base-html="previewTaskHtml" :model-value="previewTaskEdit.document" mode="read" class="preview-task-edits" /></v-expansion-panel-text></v-expansion-panel></v-expansion-panels></v-card-text
        ><v-card-actions><v-spacer /><v-btn @click="previewDialog = false">Close</v-btn></v-card-actions></v-card
      ></v-dialog
    >
    <CreateModelFromTaskDialog v-model="taskDialog" />
  </v-container>
</template>

<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter, type LocationQueryRaw } from 'vue-router'
import { modelsScroll } from '@/router'
import ModelSnapshotPreview from '@/components/modeling/versions/ModelSnapshotPreview.vue'
import ModelSnapshotList from '@/components/modeling/versions/ModelSnapshotList.vue'
import TaskEditEditor from '@/components/tasks/TaskEditEditor.vue'
import CreateModelFromTaskDialog from '@/components/tasks/CreateModelFromTaskDialog.vue'
import GroupModels from '@/collab/groups/GroupModels.vue'
import JoinPanel from '@/collab/sharing/JoinPanel.vue'
import modelService from '@/services/model/model.service'
import taskService from '@/services/task/task.service'
import { useModelWorkspaceStore } from '@/stores/modelWorkspace'
import type { JsonObject } from '@/services/api/types/common'
import type { Model, ModelVersionInfo, SortOrder, TaskEditDocument } from '@/services/api/types/model'
import { notifyError } from '@/composables/useNotifications'
import TourBeacon from '@/components/tours/TourBeacon.vue'
import TourList from '@/components/tours/TourList.vue'
import { groupModelsTour } from '@/tours/groups'

interface ModelTableOptions {
  page: number
  itemsPerPage: number
  sortBy: Array<{ key: string; order?: boolean | SortOrder }>
}

const router = useRouter()
const route = useRoute()
const workspace = useModelWorkspaceStore()
const tabs = ['free', 'tasks', 'groups', 'join', 'archive'] as const
const routeTab = computed(() => tabs.find((tab) => tab === route.query.tab) ?? 'free')
const routeSearch = computed(() => typeof route.query.q === 'string' ? route.query.q : '')
const routePage = computed(() => {
  const page = Number(route.query.page)
  return routeSize.value !== -1 && Number.isSafeInteger(page) && page > 0 && page <= Math.floor(Number.MAX_SAFE_INTEGER / 100) ? page : 1
})
const routeSize = computed(() => [10, 25, 50, 100, -1].find((size) => String(size) === route.query.size) ?? 10)
const routeSort = computed(() => route.query.sort === 'name' ? 'name' : 'updatedAt')
const routeOrder = computed(() => route.query.order === 'asc' ? 'asc' : 'desc')
const updateOverview = (query: LocationQueryRaw, replace = false) => router.push({
  name: 'Models',
  query: { ...route.query, ...query },
  replace
})
const resetRow = { row: undefined, saves: undefined }
const viewTab = computed({
  get: () => routeTab.value,
  set: (tab: typeof tabs[number]) => {
    clearTimeout(searchTimer)
    void updateOverview({ tab: tab === 'free' ? undefined : tab, q: query.value || undefined, page: undefined, ...resetRow })
  }
})
// The tabs with the model list; Group Models and Join Model bring their own content.
const listTab = computed(() => viewTab.value !== 'groups' && viewTab.value !== 'join')
const models = ref<Model[]>([])
const versions = ref<Record<string, ModelVersionInfo[]>>({})
const expanded = computed(() => typeof route.query.row === 'string' ? [route.query.row] : [])
const expandedTab = computed({
  get: (): string => route.query.saves === '1' ? 'saves' : 'versions',
  set: (tab: string) => { void updateOverview({ saves: tab === 'saves' ? '1' : undefined }) }
})
const total = ref(0)
const itemsPerPage = ref(routeSize.value)
const page = ref(routePage.value)
const sortBy = ref<ModelTableOptions['sortBy']>([{ key: routeSort.value, order: routeOrder.value }])
const query = ref(routeSearch.value)
let searchTimer: ReturnType<typeof setTimeout> | undefined
const commitSearch = () => {
  clearTimeout(searchTimer)
  if (query.value !== routeSearch.value) return updateOverview({ q: query.value || undefined, page: undefined, ...resetRow })
}
const creating = ref(false)
const renameDialog = ref(false)
const selectedModel = ref<Model | null>(null)
const editedName = ref('')
const loading = ref(false)
const groupsReady = ref(false)
const versionsLoading = ref(false)
// Keep Vuetify from resetting a restored page before the server confirms the total.
const tableTotal = computed(() => Math.max(total.value, page.value === 1 ? 0 : (page.value - 1) * itemsPerPage.value + 1))
const previewDialog = ref(false)
const previewData = ref<JsonObject | null>(null)
const previewEntries = ref<ModelVersionInfo[]>([])
const previewModel = ref<Model | null>(null)
const previewIndex = ref(0)
const previewTaskEdit = ref<TaskEditDocument | null>(null)
const previewTaskHtml = ref('')
const taskDialog = computed({
  get: () => route.query.picker === '1',
  set: async (open: boolean) => {
    if (open) {
      if (await commitSearch()) return
      await updateOverview({ picker: '1' })
      return
    }
    const destination = { name: 'Models', query: { ...route.query, picker: undefined, taskSearch: undefined, taskScope: undefined, task: undefined, taskRelease: undefined } }
    if (router.options.history.state.back === router.resolve(destination).fullPath) router.back()
    else void router.replace(destination)
  }
})
const taskNames = ref<Record<string, string>>({})
const headers = [
  { title: 'Model', key: 'name', sortable: true },
  { title: 'Last updated', key: 'updatedAt', sortable: true },
  { title: 'Task', key: 'taskVersion', sortable: false },
  { title: 'Actions', key: 'actions', sortable: false }
]
const formattedDate = (value: string) => new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
const asModel = (item: Model | { raw: Model }) => ('raw' in item ? item.raw : item)
const previewTitle = computed(() => previewModel.value?.name ?? '')
const releaseVersions = (modelId: string) => (versions.value[modelId] ?? []).filter((entry) => entry.kind === 'release')
const taskName = (model: Model) => (model.taskVersion ? taskNames.value[model.taskVersion.taskId] ?? 'Task' : '—')

let modelsRequest = 0
const loadModels = async () => {
  const request = ++modelsRequest
  const limit = routeSize.value === -1 ? 100 : routeSize.value
  loading.value = true
  try {
    const result = await modelService.list((routePage.value - 1) * limit, limit, { q: routeSearch.value || undefined, archived: viewTab.value === 'archive', linked: false, ...(viewTab.value === 'archive' ? {} : { taskBound: viewTab.value === 'tasks' }), sort: routeSort.value, order: routeOrder.value })
    if (request !== modelsRequest) return
    const lastPage = routeSize.value === -1 ? 1 : Math.max(1, Math.ceil(result.data.total / limit))
    if (routePage.value > lastPage) {
      await updateOverview({ page: lastPage === 1 ? undefined : String(lastPage), ...resetRow }, true)
      return
    }
    models.value = result.data.items
    total.value = result.data.total
    await Promise.all(
      [...new Set(models.value.map((model) => model.taskVersion?.taskId).filter((id): id is string => Boolean(id)))].map(async (taskId) => {
        if (taskNames.value[taskId]) return
        const task = (await taskService.get(taskId)).data
        taskNames.value = { ...taskNames.value, [taskId]: task.name }
      })
    )
  } catch {
    if (request === modelsRequest) notifyError('Models could not be loaded.')
  } finally {
    if (request === modelsRequest) loading.value = false
  }
}
const searchModels = (value: string | null) => {
  query.value = value ?? ''
  clearTimeout(searchTimer)
  searchTimer = setTimeout(commitSearch, 250)
}
const updateTableOptions = ({ page, itemsPerPage, sortBy }: ModelTableOptions) => {
  const sort = sortBy[0]?.key === 'name' ? 'name' : 'updatedAt'
  const order = sortBy[0]?.order === 'asc' ? 'asc' : 'desc'
  if (page === routePage.value && itemsPerPage === routeSize.value && sort === routeSort.value && order === routeOrder.value) return
  void updateOverview({ page: page === 1 ? undefined : String(page), size: itemsPerPage === 10 ? undefined : String(itemsPerPage), sort: sort === 'updatedAt' ? undefined : sort, order: order === 'desc' ? undefined : order, ...resetRow })
}
const expandedId = (entry: unknown) => {
  if (typeof entry === 'string') return entry
  if (entry && typeof entry === 'object' && 'value' in entry && typeof entry.value === 'string') return entry.value
  return undefined
}
const setExpanded = (entries: unknown[]) => {
  const id = expandedId(entries[entries.length - 1])
  void updateOverview({ row: id, saves: undefined })
}
const toggleExpanded = (_event: MouseEvent, { item }: { item: Model }) => {
  const id = item.id
  setExpanded(expanded.value[0] === id ? [] : [id])
}
const createModel = async () => {
  creating.value = true
  try {
    await workspace.startNew('Untitled model', [])
    await workspace.save()
    await openModel(workspace.model!.id)
  } catch {
    notifyError('The initial model save could not be created.')
  } finally {
    creating.value = false
  }
}
const openModel = async (id: string) => {
  if (await commitSearch()) return
  await router.push({ name: 'Modeling', params: { modelId: id } })
}
const setArchived = async (item: Model, archived: boolean) => {
  try {
    await modelService.update(item.id, { archived })
    if (expanded.value.length) await updateOverview(resetRow, true)
    await loadModels()
  } catch {
    notifyError(archived ? 'The model could not be archived.' : 'The model could not be restored.')
  }
}
const openRename = (model: Model) => {
  selectedModel.value = model
  editedName.value = model.name
  renameDialog.value = true
}
const saveName = async () => {
  if (!selectedModel.value) return
  try {
    await modelService.update(selectedModel.value.id, { name: editedName.value.trim() })
    renameDialog.value = false
    await loadModels()
  } catch {
    notifyError('The model name could not be changed.')
  }
}
const openPreview = async (model: Model, entry: ModelVersionInfo) => {
  previewModel.value = model
  previewEntries.value = versions.value[model.id] ?? []
  previewIndex.value = previewEntries.value.findIndex((item) => item.id === entry.id)
  previewDialog.value = true
  await loadPreview()
}
const loadPreview = async () => {
  const entry = previewEntries.value[previewIndex.value]
  if (!entry || !previewModel.value) return
  const version = (await modelService.getVersion(previewModel.value, entry.id)).data
  previewData.value = version.data
  previewTaskEdit.value = version.taskEditSnapshot
  previewTaskHtml.value = version.taskVersion ? (await taskService.getVersion(version.taskVersion.taskId, version.taskVersion.versionId, previewModel.value.taskVariantId)).data.data.contentHtml : ''
}
const movePreview = async (change: number) => {
  previewIndex.value += change
  await loadPreview()
}
const branch = async (model: Model, entry: ModelVersionInfo) => {
  try {
    await workspace.branchVersion(model, entry.id, `${model.name} – ${snapshotLabel(entry)}`)
    await workspace.save()
    await openModel(workspace.model!.id)
  } catch {
    notifyError('The save could not be continued as a new model.')
  }
}
const snapshotLabel = (entry: ModelVersionInfo) => (entry.kind === 'release' && entry.releaseName ? `${entry.releaseName} · v${entry.versionNumber}` : `v${entry.versionNumber}`)
watch([routeTab, routeSearch, routePage, routeSize, routeSort, routeOrder], ([tab, search, currentPage, size, sort, order]) => {
  if (route.name !== 'Models') return
  clearTimeout(searchTimer)
  query.value = search
  page.value = currentPage
  itemsPerPage.value = size
  sortBy.value = [{ key: sort, order }]
  if (tab === 'groups' || tab === 'join') {
    modelsRequest += 1
    loading.value = false
  } else {
    groupsReady.value = false
    void loadModels()
  }
}, { immediate: true })

watch(() => models.value.find((model) => model.id === expanded.value[0]), async (model, _previous, onCleanup) => {
  versionsLoading.value = Boolean(model && !versions.value[model.id])
  if (!model || !versionsLoading.value) return
  let active = true
  onCleanup(() => { active = false })
  try {
    versions.value[model.id] = (await modelService.listVersions(model, 0, 100)).data.items
  } catch {
    if (active) notifyError('The model versions could not be loaded.')
  } finally {
    if (active) versionsLoading.value = false
  }
}, { immediate: true })

watch([modelsScroll, loading, versionsLoading, groupsReady], ([position]) => {
  if (!position || route.name !== 'Models') return
  if (viewTab.value === 'groups' ? !groupsReady.value : !listTab.value ? false : loading.value || versionsLoading.value) return
  window.scrollTo(position)
  modelsScroll.value = null
}, { flush: 'post', immediate: true })

onUnmounted(() => {
  clearTimeout(searchTimer)
  modelsRequest += 1
})
</script>
