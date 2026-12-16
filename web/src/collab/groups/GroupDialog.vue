<template>
  <!-- Der Rahmen der Group-work-Dialoge wie in den Collab settings: Kopf mit Icon, Hinweis, Felder, abgetrennte Aktionen. -->
  <v-dialog :model-value="open" width="480" persistent>
    <v-card v-if="open" rounded="lg">
      <div class="head">
        <v-icon :icon="icon" size="20" />
        <span class="head__title">{{ title }}</span>
        <v-spacer />
        <v-btn icon="mdi-close" size="small" variant="text" aria-label="Close" :disabled="busy" @click="emit('close')" />
      </div>
      <div class="body">
        <div class="callout">{{ about }}</div>
        <slot />
      </div>
      <div class="foot">
        <v-btn variant="outlined" :disabled="busy" @click="emit('close')">Cancel</v-btn>
        <slot name="action" />
      </div>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
defineProps<{ open: boolean; title: string; icon: string; about: string; busy?: boolean }>()
const emit = defineEmits<{ close: [] }>()
</script>

<style scoped>
.head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 8px 8px 16px;
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.12);
}

.head__title {
  font-size: 16px;
  font-weight: 600;
}

/* Scrollt selbst, wenn das Fenster niedrig ist; Kopf und Aktionen bleiben stehen. */
.body {
  overflow-y: auto;
  padding: 16px 16px 8px;
}

.callout {
  margin: 0 0 16px;
  padding: 10px 12px;
  border: 1px solid rgb(var(--v-theme-primary));
  border-radius: 8px;
  background: rgba(var(--v-theme-on-surface), 0.04);
  font-size: 13px;
  color: rgba(var(--v-theme-on-surface), 0.7);
}

.foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 16px;
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.12);
}
</style>
