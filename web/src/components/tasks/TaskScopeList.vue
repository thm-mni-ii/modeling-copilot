<template>
  <nav class="task-scopes" aria-label="Task sources">
    <v-list density="compact" nav>
      <v-list-item v-for="entry in fixedScopes" :key="entry.id" :title="entry.title" :prepend-icon="entry.icon" :active="scope === entry.id" :aria-current="scope === entry.id ? 'true' : undefined" color="primary-dark" @click="scope = entry.id">
        <template #append><span class="text-caption text-medium-emphasis">{{ count(entry.id) }}</span></template>
      </v-list-item>
      <v-divider class="my-2" />
      <v-list-subheader>Collections</v-list-subheader>
      <v-list-item v-for="collection in ordered" :key="collection.id" :active="scope === collection.id" :aria-current="scope === collection.id ? 'true' : undefined" color="primary-dark" @click="scope = collection.id">
        <v-list-item-title class="text-wrap scope-name">{{ collection.name }}</v-list-item-title>
        <template #prepend>
          <v-icon v-if="reader" icon="mdi-folder-outline" class="mr-3" />
          <TaskOwnerIcon v-else :kind="ownerKind(collection)" icon="mdi-folder-outline" class="mr-3" />
        </template>
        <template #append>
          <v-icon v-if="!reader && favorites.collectionIds.includes(collection.id)" icon="mdi-star" size="14" class="mr-1" title="Favorite" />
          <span class="text-caption text-medium-emphasis">{{ count(collection.id) }}</span>
        </template>
      </v-list-item>
      <p v-if="!ordered.length" class="text-caption text-medium-emphasis px-3">No collections yet.</p>
    </v-list>
  </nav>
</template>

<script lang="ts">
import type { Task, TaskCollection, TaskFavorites } from '@/services/api/types/task'

/** `all`, `favorites` or a collection ID. A collection keeps its own task order. */
export function tasksInScope(scope: string, tasks: Task[], collections: TaskCollection[], favorites: TaskFavorites): Task[] {
  if (scope === 'all') return tasks
  if (scope === 'favorites') return tasks.filter(({ id }) => favorites.taskIds.includes(id))
  const byId = new Map(tasks.map((task) => [task.id, task]))
  return (collections.find(({ id }) => id === scope)?.taskIds ?? []).flatMap((id) => byId.get(id) ?? [])
}
</script>

<script setup lang="ts">
import { computed } from 'vue'
import TaskOwnerIcon, { type TaskOwnerKind } from './TaskOwnerIcon.vue'

const props = defineProps<{
  tasks: Task[]
  collections: TaskCollection[]
  favorites: TaskFavorites
  ownerKind: (item: { ownerId: string }) => TaskOwnerKind
  /** View without management: no favorites, no owners, only collections with a listed task. */
  reader?: boolean
}>()
const scope = defineModel<string>({ required: true })

const fixedScopes = computed(() => [
  { id: 'all', title: 'All tasks', icon: 'mdi-format-list-bulleted' },
  ...(props.reader ? [] : [{ id: 'favorites', title: 'Favorites', icon: 'mdi-star-outline' }])
])
const count = (id: string) => tasksInScope(id, props.tasks, props.collections, props.favorites).length
const ordered = computed(() => {
  // Collections arrive sorted by name.
  if (props.reader) return props.collections.filter(({ id }) => count(id))
  const rank = (collection: TaskCollection) => props.favorites.collectionIds.includes(collection.id) ? 0 : { mine: 1, others: 2, system: 3 }[props.ownerKind(collection)]
  return [...props.collections].sort((a, b) => rank(a) - rank(b))
})
</script>

<style scoped>
.scope-name {
  overflow-wrap: anywhere;
}
.task-scopes {
  min-height: 0;
  overflow-y: auto;
}
</style>
