<template>
  <!-- Adds a task or people to the chosen rooms of a course afterwards, the same way an import does. -->
  <v-dialog :model-value="target !== null" width="460" persistent>
    <v-card v-if="target" :title="target.kind === 'task' ? 'Add task' : 'Add member'">
      <v-card-text class="pt-0">
        <template v-if="target.kind === 'task'">
          <p class="text-medium-emphasis mb-4">To {{ roomsLabel }}{{ target.course ? ` in ${target.course}` : '' }}. Each group gets its own model.</p>
          <v-select :model-value="taskId" :items="tasks" item-title="name" item-value="id" label="Task" density="compact" :loading="loadingTasks" class="mb-2" @update:model-value="chooseTask" />
          <v-select v-model="versionId" :items="versions[taskId ?? ''] ?? []" :item-title="releaseLabel" item-value="id" label="Release" density="compact" :disabled="!taskId" />
          <p class="text-caption text-medium-emphasis mb-0"><v-icon icon="mdi-information-outline" size="14" /> Groups that already have this task are skipped.</p>
        </template>
        <template v-else>
          <p class="text-medium-emphasis mb-4">To {{ roomsLabel }}{{ target.course ? ` in ${target.course}` : '' }}.</p>
          <v-text-field v-model="people" label="Login name or email" hint="Several separated by commas" persistent-hint density="compact" autofocus @keyup.enter="add" />
          <p class="text-caption text-medium-emphasis mt-2 mb-0"><v-icon icon="mdi-information-outline" size="14" /> Only people who have signed in to the Feedbacksystem once can be added. Remove people with the × on their name.</p>
        </template>
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn variant="text" :disabled="adding" @click="emit('close')">Cancel</v-btn>
        <v-btn color="primary" variant="flat" :disabled="target.kind === 'task' ? !versionId : !usernames.length" :loading="adding" @click="add">Add to {{ target.rooms.length }} {{ target.rooms.length === 1 ? 'group' : 'groups' }}</v-btn>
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

/** What gets added where: a task or people, to rooms of a course by name. */
export interface AddTarget {
  kind: 'task' | 'member'
  course: string
  rooms: string[]
}

/** What the dialog chose, for `local`: the import preview adds it itself instead of sending it. */
export type AddChoice = { kind: 'task'; taskId: string; versionId: string; label: string } | { kind: 'member'; usernames: string[] }

/** `target`: null keeps the dialog closed. `local`: only hand back the choice, as in the import preview before applying. */
const props = defineProps<{ target: AddTarget | null; local?: boolean }>()
/** `added`: models or people were added, so the overview and <ck-management> reload; `chosen`: the choice in local mode. */
const emit = defineEmits<{ close: []; added: []; chosen: [AddChoice] }>()

/** As in the import: how many groups one request takes at most (MAX_GROUPS in api/…/schemas/group_work.py). */
const BATCH = 10

/** A room as the backend answers; only what the dialog reports. */
interface AppliedRoom {
  addedMembers: string[]
  workpieceIds: string[]
  missing: string[]
}

const tasks = shallowRef<Task[]>([])
const loadingTasks = ref(false)
const versions = reactive<Record<string, TaskVersionInfo[]>>({})
const taskId = ref<string | null>(null)
const versionId = ref<string | null>(null)
const people = ref('')
const adding = ref(false)

const releaseLabel = (version: TaskVersionInfo) => (version.releaseName ? `${version.releaseName} · v${version.versionNumber}` : `v${version.versionNumber}`)
const roomsLabel = computed(() => (props.target && props.target.rooms.length <= 3 ? props.target.rooms.join(', ') : `${props.target?.rooms.length} groups`))
/** The people typed in; emails in lower case, as the import sends them. */
const usernames = computed(() => [
  ...new Set(
    people.value
      .split(/[\s,;]+/)
      .filter(Boolean)
      .map((name) => (name.includes('@') ? name.toLowerCase() : name))
  )
])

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

/** What happened, in one message per kind; whoever is not in the FBS is named. */
const report = (kind: AddTarget['kind'], rooms: AppliedRoom[]) => {
  if (kind === 'task') {
    const added = rooms.filter((room) => room.workpieceIds.length).length
    const skipped = rooms.length - added
    notifySuccess(`Task added to ${added} ${added === 1 ? 'group' : 'groups'}${skipped ? `, ${skipped} already had it` : ''}.`)
    return
  }
  const added = rooms.reduce((sum, room) => sum + room.addedMembers.length, 0)
  const missing = [...new Set(rooms.flatMap((room) => room.missing))]
  if (added) notifySuccess(`${added} ${added === 1 ? 'membership' : 'memberships'} added.`)
  if (missing.length) notifyError(`Not in the Feedbacksystem yet: ${missing.join(', ')}. They need to sign in once.`)
  else if (!added) notifySuccess('Everyone was in these groups already.')
}

/** Sends the rooms with either the task or the people; the backend adds only what a room still lacks. */
const add = async () => {
  const target = props.target
  if (!target || (target.kind === 'task' ? !taskId.value || !versionId.value : !usernames.value.length)) return
  if (props.local) {
    emit('chosen', target.kind === 'task' ? { kind: 'task', taskId: taskId.value!, versionId: versionId.value!, label: tasks.value.find((task) => task.id === taskId.value)?.name ?? 'Task' } : { kind: 'member', usernames: usernames.value })
    emit('close')
    return
  }
  const request = target.kind === 'task' ? { usernames: [], tasks: [{ taskId: taskId.value, versionId: versionId.value }] } : { usernames: usernames.value, tasks: [] }
  adding.value = true
  const applied: AppliedRoom[] = []
  try {
    for (let start = 0; start < target.rooms.length; start += BATCH) {
      const groups = target.rooms.slice(start, start + BATCH).map((name) => ({ name, ...request }))
      const { data } = await httpClient.post<{ rooms: AppliedRoom[] }>('/v1/group-work', { course: target.course, groups })
      applied.push(...data.rooms)
    }
    report(target.kind, applied)
    emit('close')
  } catch (error) {
    notifyError(`${target.kind === 'task' ? 'The task' : 'The people'} could not be added: ${apiErrorMessage(error)}`)
  } finally {
    adding.value = false
    if (applied.some((room) => room.workpieceIds.length || room.addedMembers.length)) emit('added')
  }
}

// Each opening starts empty; the tasks are loaded on the first opening for a task.
watch(
  () => props.target,
  async (target) => {
    if (!target) return
    taskId.value = null
    versionId.value = null
    people.value = ''
    if (target.kind !== 'task' || tasks.value.length || loadingTasks.value) return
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
