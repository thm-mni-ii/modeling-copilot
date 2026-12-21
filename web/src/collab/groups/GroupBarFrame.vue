<template>
  <!-- Der Rahmen der Leisten in der Group-work-Verwaltung: Felder links, Abbrechen und die Aktion rechts; Escape schließt. -->
  <div class="group-bar" @keydown.esc="emit('close')">
    <slot />
    <v-spacer />
    <v-btn size="small" variant="text" :disabled="busy" @click="emit('close')">Cancel</v-btn>
    <slot name="action" />
  </div>
</template>

<script setup lang="ts">
defineProps<{ busy?: boolean }>()
const emit = defineEmits<{ close: [] }>()
</script>

<style scoped>
.group-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: rgba(var(--v-theme-primary), 0.08);
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.12);
}

.group-bar :deep(.group-bar__field) {
  flex: 1 1 200px;
  max-width: 320px;
}
</style>
