<template>
  <v-card :variant="copied ? 'tonal' : 'outlined'" color="primary" class="copy-card" role="button" tabindex="0" @click="copy" @keydown.enter.prevent="copy" @keydown.space.prevent="copy">
    <v-icon icon="mdi-link-variant" class="mr-3" />
    <div class="flex-grow-1">
      <div class="copy-card__title">{{ copied ? 'Link copied' : 'Copy link' }}</div>
      <div class="text-caption copy-card__hint">{{ hint }}</div>
    </div>
    <v-icon :icon="copied ? 'mdi-check' : 'mdi-content-copy'" />
  </v-card>
</template>

<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { notifyError } from '@/composables/useNotifications'
import { collabSettings } from '@/collab/settings/collabSettings'

const props = defineProps<{ link: string; hint: string }>()
const emit = defineEmits<{ copied: [] }>()

/** How long the card says "Link copied" before it offers the copy again. */

const copied = ref(false)
let timer: ReturnType<typeof setTimeout> | null = null

const copy = async () => {
  try {
    await navigator.clipboard.writeText(props.link)
    copied.value = true
    emit('copied')
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => (copied.value = false), collabSettings.hints.copiedMs)
  } catch {
    notifyError('The link could not be copied.')
  }
}

onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
})
</script>

<style scoped>
.copy-card {
  display: flex;
  align-items: center;
  padding: 10px 12px;
  background: rgba(var(--v-theme-primary), 0.1);
  cursor: pointer;
}

.copy-card__title {
  font-size: 14px;
  font-weight: 500;
  color: rgba(var(--v-theme-on-surface), 0.87);
}

.copy-card__hint {
  color: rgba(var(--v-theme-on-surface), 0.7);
}

/* Dark text, only the icons carry the green; that keeps it readable. */
.copy-card :deep(.v-icon) {
  color: color-mix(in srgb, rgb(var(--v-theme-primary)) 75%, black);
}
</style>
