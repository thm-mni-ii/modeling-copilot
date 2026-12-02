<template>
  <v-icon :icon="icon" :color="taskOwners[kind].color" :size="size" :title="taskOwners[kind].label" :aria-label="taskOwners[kind].label" aria-hidden="false" role="img" />
</template>

<script lang="ts">
export const taskOwners = {
  mine: { label: 'Mine', color: 'primary' },
  others: { label: 'Other users', color: 'medium-gray' },
  system: { label: 'System', color: 'warning' }
} as const

export type TaskOwnerKind = keyof typeof taskOwners
</script>

<script setup lang="ts">
withDefaults(defineProps<{ kind: TaskOwnerKind; icon: string; size?: number }>(), { size: 20 })
</script>
