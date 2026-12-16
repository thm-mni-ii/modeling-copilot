<template>
  <!-- Legt eine Gruppe an, mit Mitgliedern und optional einer Aufgabe, in einem Kurs oder mit ihm als neuem Kurs; dieselbe Anfrage wie der Import. -->
  <GroupDialog :open="course !== null" :title="course ? 'Add group' : 'New course'" :icon="course ? 'mdi-account-multiple-plus-outline' : 'mdi-school-outline'" :about="course ? `The group is added to ${course}, with its own room.` : 'A course starts with its first group. Add more groups later with “Add group”.'" :busy="adding" @close="emit('close')">
    <v-text-field v-if="!course" v-model="courseName" label="Course and semester" autofocus :hint="taken ? 'This course exists already. The group is added to it.' : 'Such as DBS WS 26'" persistent-hint class="mb-3" variant="outlined" color="primary" density="compact" />
    <v-text-field v-model="name" label="Group name" :autofocus="!!course" :hint="exists ? 'This group exists already. Members and the task are added to it.' : undefined" persistent-hint hide-details="auto" class="mb-3" variant="outlined" color="primary" density="compact" />
    <v-text-field v-model="people" label="Members (optional)" hint="Login name or email, several separated by commas" persistent-hint class="mb-3" variant="outlined" color="primary" density="compact" />
    <v-select :model-value="taskId" :items="tasks" item-title="name" item-value="id" label="Task (optional)" :loading="loadingTasks" clearable hide-details class="mb-3" variant="outlined" color="primary" density="compact" @update:model-value="chooseTask" />
    <v-select v-if="taskId" v-model="versionId" :items="versions[taskId] ?? []" :item-title="releaseLabel" item-value="id" label="Release" hide-details class="mb-3" variant="outlined" color="primary" density="compact" />
    <template #action>
      <v-btn color="primary" variant="flat" :disabled="!target || !name.trim() || (!!taskId && !versionId)" :loading="adding" @click="add">{{ course ? 'Add group' : 'Create course' }}</v-btn>
    </template>
  </GroupDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { notifyError, notifySuccess } from '@/composables/useNotifications'
import { apiErrorMessage } from '@/collab/kit/collabKit'
import httpClient from '@/services/api/httpClient'
import GroupDialog from './GroupDialog.vue'
import { useTaskPicker } from './useTaskPicker'

/** `course`: null keeps the dialog closed, empty asks for a new course; `rooms`: every group room with its course, to warn about names that are taken. */
const props = defineProps<{ course: string | null; rooms: { course: string; name: string }[] }>()
/** `added`: the group is there, in this course, so the overview and <ck-management> reload. */
const emit = defineEmits<{ close: []; added: [string] }>()

const { tasks, loadingTasks, versions, taskId, versionId, releaseLabel, chooseTask, reset } = useTaskPicker()
const courseName = ref('')
const name = ref('')
const people = ref('')
const adding = ref(false)

/** How the backend compares courses and groups: case and spaces do not count. */
const same = (text: string) => text.split(/\s+/).filter(Boolean).join(' ').toLowerCase()
/** An existing course of the typed name, as first written, so it keeps its spelling. */
const taken = computed(() => props.rooms.find((room) => same(room.course) === same(courseName.value) && same(room.course))?.course)
const target = computed(() => props.course || taken.value || courseName.value.trim())
const exists = computed(() => props.rooms.some((room) => same(room.course) === same(target.value) && same(room.name) === same(name.value)))
/** The people typed in; emails in lower case, as the import sends them. */
const usernames = computed(() => [
  ...new Set(
    people.value
      .split(/[\s,;]+/)
      .filter(Boolean)
      .map((each) => (each.includes('@') ? each.toLowerCase() : each))
  )
])

const add = async () => {
  adding.value = true
  const course = target.value
  try {
    const group = { name: name.value.trim(), usernames: usernames.value, tasks: taskId.value && versionId.value ? [{ taskId: taskId.value, versionId: versionId.value }] : [] }
    const { data } = await httpClient.post<{ rooms: { created: boolean; missing: string[] }[] }>('/v1/group-work', { course, groups: [group] })
    const [room] = data.rooms
    notifySuccess(room?.created ? `${group.name} created.` : `${group.name} extended.`)
    if (room?.missing.length) notifyError(`Not in the Feedbacksystem yet: ${room.missing.join(', ')}. They need to sign in once.`)
    emit('added', course)
    emit('close')
  } catch (error) {
    notifyError(`The group could not be added: ${apiErrorMessage(error)}`)
  } finally {
    adding.value = false
  }
}

// Each opening starts empty; the tasks are loaded on the first opening.
watch(
  () => props.course,
  (course) => {
    if (course === null) return
    courseName.value = ''
    name.value = ''
    people.value = ''
    void reset()
  }
)
</script>
