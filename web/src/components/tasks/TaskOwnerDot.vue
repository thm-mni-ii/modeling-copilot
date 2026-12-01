<template>
  <span class="task-owner-dot" :class="[`task-owner-dot--${kind}`, { 'task-owner-dot--compact': compact }]" aria-hidden="true" />
</template>

<script setup lang="ts">
defineProps<{ kind: 'mine' | 'others' | 'system'; compact?: boolean }>()
</script>

<style scoped>
.task-owner-dot {
  display: inline-block;
  width: 9px;
  height: 9px;
  margin-right: 7px;
  border-radius: 50%;
  flex: 0 0 9px;
}
.task-owner-dot--mine {
  background: rgb(var(--v-theme-primary));
}
.task-owner-dot--others {
  background: rgb(var(--v-theme-secondary));
}
.task-owner-dot--system {
  background: rgb(var(--v-theme-warning));
}
.task-owner-dot--compact {
  width: 7px;
  height: 7px;
  margin-right: 5px;
  flex-basis: 7px;
}
</style>
