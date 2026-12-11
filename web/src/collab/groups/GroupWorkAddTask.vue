<template>
  <!-- Adds one task to the chosen rooms of a course afterwards, the same way an import does: one model per room. -->
  <v-dialog :model-value="target !== null" width="460" persistent>
    <v-card v-if="target" title="Add task">
      <v-card-text class="pt-0">
        <p class="text-medium-emphasis mb-4">To {{ roomsLabel }} in {{ target.course }}. Each group gets its own model.</p>
        <v-select :model-value="taskId" :items="tasks" item-title="name" item-value="id" label="Task" density="compact" :loading="loadingTasks" class="mb-2" @update:model-value="chooseTask" />
        <v-select v-model="versionId" :items="versions[taskId ?? ''] ?? []" :item-title="releaseLabel" item-value="id" label="Release" density="compact" :disabled="!taskId" />
        <p class="text-caption text-medium-emphasis mb-0"><v-icon icon="mdi-information-outline" size="14" /> Groups that already have this task are skipped.</p>
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn variant="text" :disabled="adding" @click="emit('close')">Cancel</v-btn>
        <v-btn color="primary" variant="flat" :disabled="!versionId" :loading="adding" @click="add">Add to {{ target.rooms.length }} {{ target.rooms.length === 1 ? 'group' : 'groups' }}</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref, shallowRef, watch } from 'vue'
import { notifyError, notifySuccess } from '@/composables/useNotifications'
import { apiErrorMessage } from '@/collab/kit/collabKit'
import httpClient from '@/services/api/httpClient'
import taskService from '@/services/task/task.service'
import type { Task, TaskVersionInfo } from '@/services/api/types/task'

/** `target`: the course and the names of its chosen rooms; null keeps the dialog closed. */
const props = defineProps<{ target: { course: string; rooms: string[] } | null }>()
/** `added`: models were created, so the overview and <ck-management> reload. */
const emit = defineEmits<{ close: []; added: [] }>()

/** As in the import: how many groups one request takes at most (MAX_GROUPS in api/…/schemas/group_work.py). */
const BATCH = 10

const tasks = shallowRef<Task[]>([])
const loadingTasks = ref(false)
const versions = reactive<Record<string, TaskVersionInfo[]>>({})
const taskId = ref<string | null>(null)
const versionId = ref<string | null>(null)
const adding = ref(false)

const releaseLabel = (version: TaskVersionInfo) => (version.releaseName ? `${version.releaseName} · v${version.versionNumber}` : `v${version.versionNumber}`)
const roomsLabel = computed(() => (props.target && props.target.rooms.length <= 3 ? props.target.rooms.join(', ') : `${props.target?.rooms.length} groups`))

/** As in the import: the releases of a task are loaded once, the latest one is preselected. */
const chooseTask = async (id: string | null) => {
  taskId.value = id
  versionId.value = null
  if (!id) return
  try {
    versions[id] ??= (await taskService.listVersions(id, 0, 100)).data.items.filter((version) => version.kind === 'release')
  } catch {
    notifyError('The releases of this task could not be loaded.')
    return
  }
  if (taskId.value === id) versionId.value = tasks.value.find((task) => task.id === id)?.latestReleaseId ?? versions[id][0]?.id ?? null
}

/** Sends the rooms with the task and no people; the backend adds the model only where the task is still missing. */
const add = async () => {
  if (!props.target || !taskId.value || !versionId.value) return
  const { course, rooms } = props.target
  const task = { taskId: taskId.value, versionId: versionId.value }
  adding.value = true
  let added = 0
  try {
    for (let start = 0; start < rooms.length; start += BATCH) {
      const groups = rooms.slice(start, start + BATCH).map((name) => ({ name, usernames: [], tasks: [task] }))
      const { data } = await httpClient.post<{ rooms: { workpieceIds: string[] }[] }>('/v1/group-work', { course, groups })
      added += data.rooms.filter((room) => room.workpieceIds.length).length
    }
    const skipped = rooms.length - added
    notifySuccess(`Task added to ${added} ${added === 1 ? 'group' : 'groups'}${skipped ? `, ${skipped} already had it` : ''}.`)
    emit('close')
  } catch (error) {
    notifyError(`The task could not be added: ${apiErrorMessage(error)}`)
  } finally {
    adding.value = false
    if (added) emit('added')
  }
}

// Each opening starts without a choice; the tasks are loaded on the first one.
watch(
  () => props.target,
  async (target) => {
    if (!target) return
    taskId.value = null
    versionId.value = null
    if (tasks.value.length || loadingTasks.value) return
    loadingTasks.value = true
    try {
      tasks.value = (await taskService.list(0, 100, { visibility: 'published' })).data.items
    } catch {
      notifyError('Tasks could not be loaded.')
    } finally {
      loadingTasks.value = false
    }
  }
)
</script>
