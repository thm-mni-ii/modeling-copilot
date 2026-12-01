<template>
  <v-dialog :model-value="Boolean(collection)" max-width="640" @update:model-value="!$event && emit('close')">
    <v-card>
      <v-card-title class="d-flex align-center ga-2">
        <span class="text-wrap">Add tasks to “{{ collection?.name }}”</span>
        <v-spacer />
        <v-btn icon="mdi-close" variant="text" size="small" aria-label="Close" @click="emit('close')" />
      </v-card-title>
      <v-card-text>
        <v-text-field v-model="query" label="Search tasks" prepend-inner-icon="mdi-magnify" variant="outlined" density="compact" clearable hide-details autofocus />
        <v-progress-linear v-if="loading" indeterminate class="mt-3" />
        <v-list class="quick-add-results mt-2" density="compact" aria-label="Available tasks">
          <template v-for="section in sections" :key="section.title">
            <v-list-subheader v-if="section.title">{{ section.title }}</v-list-subheader>
            <v-list-item v-for="task in section.tasks" :key="task.id" :title="task.name" role="checkbox" :aria-checked="isIncluded(task.id)" @click="emit('toggle', task.id)">
              <template #prepend>
                <v-icon class="mr-2" :color="isIncluded(task.id) ? 'primary' : undefined">{{ isIncluded(task.id) ? 'mdi-checkbox-marked' : 'mdi-checkbox-blank-outline' }}</v-icon>
                <TaskOwnerDot :kind="ownerKind(task)" />
              </template>
              <template v-if="isFavorite(task.id)" #append>
                <v-icon size="18" color="warning" aria-label="Favorite" aria-hidden="false">mdi-star</v-icon>
              </template>
            </v-list-item>
          </template>
        </v-list>
        <p v-if="!filtered.length && !loading" class="text-center text-medium-emphasis pa-4">No tasks match your search.</p>
      </v-card-text>
      <v-card-actions class="px-6 pb-4">
        <span class="text-body-2 text-medium-emphasis">{{ collection?.taskIds.length ?? 0 }} in this collection · saved immediately</span>
        <v-spacer />
        <v-btn color="primary" variant="flat" @click="emit('close')">Done</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import TaskOwnerDot from './TaskOwnerDot.vue'
import type { Task, TaskCollection } from '@/services/api/types/task'

const props = defineProps<{
  collection: TaskCollection | null
  tasks: Task[]
  loading: boolean
  favoriteIds: string[]
  ownerKind: (item: { ownerId: string }) => 'mine' | 'others' | 'system'
}>()

const emit = defineEmits<{
  toggle: [taskId: string]
  close: []
}>()

const query = ref('')
const filtered = computed(() => {
  const needle = (query.value ?? '').trim().toLocaleLowerCase()
  return props.tasks.filter((task) => task.name.toLocaleLowerCase().includes(needle))
})
const isIncluded = (taskId: string) => Boolean(props.collection?.taskIds.includes(taskId))
const isFavorite = (taskId: string) => props.favoriteIds.includes(taskId)
// Favorites come first; without any, the list stays untitled.
const sections = computed(() => {
  const favorites = filtered.value.filter((task) => isFavorite(task.id))
  if (!favorites.length) return [{ title: '', tasks: filtered.value }]
  return [
    { title: 'Favorite tasks', tasks: favorites },
    { title: 'More tasks', tasks: filtered.value.filter((task) => !isFavorite(task.id)) }
  ].filter((section) => section.tasks.length)
})

watch(
  () => props.collection?.id,
  () => {
    query.value = ''
  }
)
</script>

<style scoped>
.quick-add-results {
  max-height: 50vh;
  overflow-y: auto;
}
</style>
