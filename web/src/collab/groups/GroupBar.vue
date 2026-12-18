<template>
  <!-- Eine Leiste für eine neue Gruppe, nur mit Namen; Mitglieder und Aufgaben kommen danach über das "+" ihrer Zeile. Ohne Kurs fragt sie nur nach dessen Namen; angelegt wird er erst mit der ersten Gruppe. -->
  <GroupBarFrame :busy="adding" @close="emit('close')">
    <v-text-field v-if="course === null" v-model="courseName" autofocus single-line hide-details density="compact" variant="outlined" color="primary" placeholder="Course and semester, such as DBS WS 26" aria-label="Course name" class="group-bar__field" @keydown.enter="add" />
    <v-text-field v-else v-model="name" autofocus single-line hide-details density="compact" variant="outlined" color="primary" placeholder="Group name" aria-label="Group name" class="group-bar__field" @keydown.enter="add" />
    <span v-if="note" class="text-caption text-medium-emphasis">{{ note }}</span>
    <template #action>
      <v-btn size="small" color="primary" variant="flat" :disabled="!ready" :loading="adding" @click="add">{{ course === null ? 'Create course' : 'Add group' }}</v-btn>
    </template>
  </GroupBarFrame>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { notifyError, notifySuccess } from '@/composables/useNotifications'
import { apiErrorMessage } from '@/collab/kit/collabKit'
import GroupBarFrame from './GroupBarFrame.vue'
import { sameName, sendGroups } from './groupWork'

/** `course`: the course the group goes to; null asks for the name of a new course only. `rooms`: every group room with its course, to warn about names that are taken. */
const props = defineProps<{ course: string | null; rooms: { course: string; name: string }[] }>()
/** `added`: the group is there, in this course, so the overview and <ck-management> reload. `named`: the name of a new course, which does not exist before its first group. */
const emit = defineEmits<{ close: []; added: [string]; named: [string] }>()

const courseName = ref('')
const name = ref('')
const adding = ref(false)

/** An existing course of the typed name keeps its spelling. */
const taken = computed(() => (props.course === null ? props.rooms.find((room) => room.course && sameName(room.course) === sameName(courseName.value))?.course : undefined))
const target = computed(() => props.course ?? taken.value ?? courseName.value.trim())
const exists = computed(() => !!name.value.trim() && props.rooms.some((room) => sameName(room.course) === sameName(target.value) && sameName(room.name) === sameName(name.value)))
const ready = computed(() => (props.course === null ? !!target.value : !!name.value.trim() && !exists.value))
const note = computed(() => (exists.value ? 'This group exists already.' : taken.value ? 'This course exists already.' : ''))

const add = async () => {
  if (!ready.value || adding.value) return
  if (props.course === null) return emit('named', target.value)
  adding.value = true
  const course = target.value
  try {
    const group = { name: name.value.trim(), usernames: [], tasks: [] }
    const [room] = await sendGroups(course, [group])
    notifySuccess(room?.created ? `${group.name} created.` : `${group.name} extended.`)
    emit('added', course)
    emit('close')
  } catch (error) {
    notifyError(`The group could not be added: ${apiErrorMessage(error)}`)
  } finally {
    adding.value = false
  }
}
</script>
