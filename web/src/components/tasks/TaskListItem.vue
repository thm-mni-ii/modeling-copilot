<template>
  <v-list-item class="task-list-item" :active="active" color="primary" rounded="lg" @click="emit('select')">
    <template #prepend>
      <TaskOwnerDot :kind="ownerKind" :title="ownerLabel" />
    </template>
    <v-list-item-title class="text-wrap">{{ task.name }}</v-list-item-title>
    <!-- One line however many collections there are: the first name, a counter, and all of them in the tooltip. -->
    <div v-if="memberships.length" class="task-memberships mt-1" tabindex="0" :aria-label="`${membershipLabel}: ${memberships.map((entry) => entry.name).join(', ')}`">
      <span class="task-membership">
        <TaskOwnerDot :kind="memberships[0].ownerKind" compact />
        <span class="text-truncate">{{ memberships[0].name }}</span>
      </span>
      <span v-if="memberships.length > 1" class="task-membership flex-shrink-0">+{{ memberships.length - 1 }}</span>
      <v-tooltip activator="parent" location="bottom start" open-on-focus max-width="360">
        <div class="font-weight-medium">{{ membershipLabel }}</div>
        <div v-for="entry in memberships" :key="entry.id" class="d-flex align-center">
          <TaskOwnerDot :kind="entry.ownerKind" />{{ entry.name }}
        </div>
      </v-tooltip>
    </div>
    <v-list-item-subtitle v-else-if="emptyLabel" class="mt-1">{{ emptyLabel }}</v-list-item-subtitle>
    <template #append>
      <v-icon size="16" :color="task.visibility === 'published' ? 'success' : 'warning'" :title="task.visibility === 'published' ? 'Published for task users' : 'Private admin workspace'">
        {{ task.visibility === 'published' ? 'mdi-earth' : 'mdi-lock-outline' }}
      </v-icon>
      <v-btn :icon="favorite ? 'mdi-star' : 'mdi-star-outline'" :color="favorite ? 'warning' : undefined" size="x-small" variant="text" :title="favorite ? 'Remove from favorites' : 'Add to favorites'" :aria-label="favorite ? 'Remove from favorites' : 'Add to favorites'" :aria-pressed="favorite" @click.stop="emit('toggle-favorite')" @keydown.stop />
      <v-menu location="bottom end">
        <template #activator="{ props: menuProps }">
          <v-btn v-bind="menuProps" icon="mdi-folder-plus-outline" size="x-small" variant="text" title="Collections" aria-label="Collections" @click.stop @keydown.stop />
        </template>
        <v-list density="compact" max-width="320">
          <v-list-subheader>My collections</v-list-subheader>
          <v-list-item v-for="collection in ownCollections" :key="collection.id" :title="collection.name" :prepend-icon="collection.taskIds.includes(task.id) ? 'mdi-checkbox-marked' : 'mdi-checkbox-blank-outline'" role="menuitemcheckbox" :aria-checked="collection.taskIds.includes(task.id)" @click="emit('toggle-collection', collection)" />
          <v-list-item title="New collection…" prepend-icon="mdi-plus" @click="emit('new-collection')" />
        </v-list>
      </v-menu>
    </template>
  </v-list-item>
</template>

<script setup lang="ts">
import type { Task, TaskCollection } from '@/services/api/types/task'
import TaskOwnerDot from './TaskOwnerDot.vue'

defineProps<{
  task: Task
  memberships: { id: string; name: string; ownerKind: 'mine' | 'others' | 'system' }[]
  membershipLabel: string
  emptyLabel?: string
  ownerKind: 'mine' | 'others' | 'system'
  ownerLabel: string
  active: boolean
  favorite: boolean
  ownCollections: TaskCollection[]
}>()

const emit = defineEmits<{
  select: []
  'toggle-favorite': []
  'toggle-collection': [collection: TaskCollection]
  'new-collection': []
}>()
</script>

<style scoped>
.task-memberships {
  display: flex;
  gap: 4px;
  min-width: 0;
}
.task-membership {
  display: inline-flex;
  align-items: center;
  min-width: 0;
  padding: 0 8px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.16);
  border-radius: 10px;
  color: rgba(var(--v-theme-on-surface), 0.68);
  font-size: 11px;
  line-height: 18px;
}
.task-list-item :deep(.v-list-item__prepend > .v-list-item__spacer) {
  width: 4px;
}
</style>
