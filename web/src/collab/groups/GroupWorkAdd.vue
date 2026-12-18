<template>
  <!-- Adds a task or people to the chosen rooms of a course afterwards, the same way an import does; a bar under the row or the selection. -->
  <GroupBarFrame v-if="target" :busy="adding" @close="emit('close')">
    <template v-if="target.kind === 'task'">
      <v-select :model-value="taskId" :items="tasks" item-title="name" item-value="id" label="Task" :loading="loadingTasks" autofocus single-line hide-details class="group-bar__field" variant="outlined" color="primary" density="compact" @update:model-value="chooseTask" />
      <v-select v-model="versionId" :items="versions[taskId ?? ''] ?? []" :item-title="releaseLabel" item-value="id" label="Release" :disabled="!taskId" single-line hide-details class="group-bar__field" variant="outlined" color="primary" density="compact" />
    </template>
    <v-text-field v-else v-model="people" placeholder="Login name or email, several separated by commas" aria-label="Login name or email" autofocus single-line hide-details class="group-bar__field" variant="outlined" color="primary" density="compact" @keyup.enter="add" />
    <span class="text-caption text-medium-emphasis">{{ note }}</span>
    <template #action>
      <v-btn size="small" color="primary" variant="flat" :disabled="target.kind === 'task' ? !versionId : !usernames.length" :loading="adding" @click="add">Add to {{ roomCount }} {{ roomCount === 1 ? 'group' : 'groups' }}</v-btn>
    </template>
  </GroupBarFrame>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { notifyError, notifySuccess } from '@/composables/useNotifications'
import { apiErrorMessage } from '@/collab/kit/collabKit'
import GroupBarFrame from './GroupBarFrame.vue'
import { sendGroups, type AppliedRoom } from './groupWork'
import { useTaskPicker } from './useTaskPicker'

/** What gets added where: a task or people, to rooms by name in one or more courses. */
export interface AddTarget {
  kind: 'task' | 'member'
  targets: { course: string; rooms: string[] }[]
}

/** What the bar chose, for `local`: the import preview adds it itself instead of sending it. */
export type AddChoice = { kind: 'task'; taskId: string; versionId: string; label: string } | { kind: 'member'; usernames: string[] }

/** `target`: null shows nothing. `local`: only hand back the choice, as in the import preview before applying. */
const props = defineProps<{ target: AddTarget | null; local?: boolean }>()
/** `added`: models or people were added, so the overview and <ck-management> reload; `chosen`: the choice in local mode. */
const emit = defineEmits<{ close: []; added: []; chosen: [AddChoice] }>()

/** As in the import: how many groups one request takes at most (MAX_GROUPS in api/…/schemas/group_work.py). */
const BATCH = 10

const { tasks, loadingTasks, versions, taskId, versionId, releaseLabel, chooseTask, reset } = useTaskPicker()
const people = ref('')
const adding = ref(false)

const roomCount = computed(() => props.target?.targets.reduce((sum, { rooms }) => sum + rooms.length, 0) ?? 0)
/** What the rule is; where it goes shows on the button. */
const note = computed(() => (props.target?.kind === 'member' ? 'Only people who have signed in to the Feedbacksystem once.' : 'Groups that have this task are skipped.'))
/** The people typed in; emails in lower case, as the import sends them. */
const usernames = computed(() => [
  ...new Set(
    people.value
      .split(/[\s,;]+/)
      .filter(Boolean)
      .map((name) => (name.includes('@') ? name.toLowerCase() : name))
  )
])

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
    // One request per course and batch; what an earlier one added stays if a later one fails.
    for (const { course, rooms } of target.targets)
      for (let start = 0; start < rooms.length; start += BATCH) {
        const groups = rooms.slice(start, start + BATCH).map((name) => ({ name, ...request }))
        applied.push(...(await sendGroups(course, groups)))
      }
    report(target.kind, applied)
    emit('close')
  } catch (error) {
    notifyError(`${target.kind === 'task' ? 'The task' : 'The people'} could not be added: ${apiErrorMessage(error)}${applied.length ? ' What was added before stays.' : ''}`)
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
    people.value = ''
    if (target.kind === 'task') await reset()
    else taskId.value = versionId.value = null
  },
  { immediate: true }
)
</script>
