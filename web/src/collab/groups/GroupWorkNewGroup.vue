<template>
  <!-- Legt in einem Kurs eine Gruppe an, mit Mitgliedern und optional einer Aufgabe; dieselbe Anfrage wie der Import. -->
  <v-dialog :model-value="course !== null" width="460" persistent>
    <v-card v-if="course !== null" title="Add group">
      <v-card-text class="pt-0">
        <p class="text-medium-emphasis mb-4">To {{ course || 'this course' }}.</p>
        <v-text-field v-model="name" label="Group name" density="compact" autofocus :hint="exists ? 'This group exists already. Members and the task are added to it.' : undefined" persistent-hint class="mb-2" />
        <v-text-field v-model="people" label="Members (optional)" hint="Login name or email, several separated by commas" persistent-hint density="compact" class="mb-2" />
        <v-select :model-value="taskId" :items="tasks" item-title="name" item-value="id" label="Task (optional)" density="compact" :loading="loadingTasks" clearable class="mb-2" @update:model-value="chooseTask" />
        <v-select v-if="taskId" v-model="versionId" :items="versions[taskId] ?? []" :item-title="releaseLabel" item-value="id" label="Release" density="compact" />
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn variant="text" :disabled="adding" @click="emit('close')">Cancel</v-btn>
        <v-btn color="primary" variant="flat" :disabled="!name.trim() || (!!taskId && !versionId)" :loading="adding" @click="add">Add group</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { notifyError, notifySuccess } from '@/composables/useNotifications'
import { apiErrorMessage } from '@/collab/kit/collabKit'
import httpClient from '@/services/api/httpClient'
import { useTaskPicker } from './useTaskPicker'

/** `course`: null keeps the dialog closed; `existing`: the group names of the course, to warn about a name that is taken. */
const props = defineProps<{ course: string | null; existing: string[] }>()
/** `added`: the group is there, so the overview and <ck-management> reload. */
const emit = defineEmits<{ close: []; added: [] }>()

const { tasks, loadingTasks, versions, taskId, versionId, releaseLabel, chooseTask, reset } = useTaskPicker()
const name = ref('')
const people = ref('')
const adding = ref(false)

const exists = computed(() => props.existing.some((each) => each.trim().toLowerCase() === name.value.trim().toLowerCase()))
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
  try {
    const group = { name: name.value.trim(), usernames: usernames.value, tasks: taskId.value && versionId.value ? [{ taskId: taskId.value, versionId: versionId.value }] : [] }
    const { data } = await httpClient.post<{ rooms: { created: boolean; missing: string[] }[] }>('/v1/group-work', { course: props.course, groups: [group] })
    const [room] = data.rooms
    notifySuccess(room?.created ? `${group.name} created.` : `${group.name} extended.`)
    if (room?.missing.length) notifyError(`Not in the Feedbacksystem yet: ${room.missing.join(', ')}. They need to sign in once.`)
    emit('added')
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
    name.value = ''
    people.value = ''
    void reset()
  }
)
</script>
