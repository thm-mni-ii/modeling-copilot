<template>
  <!-- `compact` für die schmale Sidebar: der Code in einer Zeile, die ganze Karte kopiert. Sonst vier Kästchen mit Button, wie im Dialog. -->
  <v-card v-if="compact" variant="outlined" color="primary" class="code-card code-card--compact" role="button" tabindex="0" :aria-label="`Copy code ${code}`" @click="copy" @keydown.enter.prevent="copy" @keydown.space.prevent="copy">
    <div class="code-card__title">Join with this code</div>
    <div class="code-card__line">{{ code }}</div>
    <div class="code-card__title">
      <v-icon :icon="copied ? 'mdi-check' : 'mdi-content-copy'" size="14" />
      {{ copied ? 'Code copied' : 'Click to copy' }}
    </div>
  </v-card>
  <v-card v-else variant="outlined" color="primary" class="code-card">
    <div class="code-card__title">Share this code</div>
    <div class="code-card__boxes" role="group" :aria-label="`Code ${code}`">
      <span v-for="(char, index) in code" :key="index" class="code-card__box">{{ char }}</span>
    </div>
    <v-btn variant="outlined" size="small" class="mt-3" :prepend-icon="copied ? 'mdi-check' : 'mdi-content-copy'" @click="copy">{{ copied ? 'Code copied' : 'Copy code' }}</v-btn>
  </v-card>
</template>

<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { notifyError } from '@/composables/useNotifications'
import { collabSettings } from '@/collab/settings/collabSettings'

const props = defineProps<{ code: string; compact?: boolean }>()
const emit = defineEmits<{ copied: [] }>()

const copied = ref(false)
let timer: ReturnType<typeof setTimeout> | null = null

const copy = async () => {
  try {
    await navigator.clipboard.writeText(props.code)
    copied.value = true
    emit('copied')
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => (copied.value = false), collabSettings.hints.copiedMs)
  } catch {
    notifyError('The code could not be copied.')
  }
}

onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
})
</script>

<style scoped>
.code-card {
  padding: 14px 12px 12px;
  text-align: center;
  background: rgba(var(--v-theme-primary), 0.1);
}

.code-card__title {
  margin-bottom: 10px;
  font-size: 13px;
  color: rgba(var(--v-theme-on-surface), 0.7);
}

.code-card--compact {
  padding: 10px 8px;
  cursor: pointer;
  /* Die Schrift des Codes folgt der Breite der Karte: die Sidebar lässt sich schmal und breit ziehen. */
  container-type: inline-size;
}

.code-card__line {
  margin: 2px 0;
  font-family: monospace;
  font-size: clamp(14px, 17cqi, 30px);
  font-weight: 500;
  line-height: 1.2;
  /* Der Abstand nach dem letzten Zeichen wird links ausgeglichen, damit der Code mittig steht. */
  letter-spacing: 0.27em;
  text-indent: 0.27em;
  white-space: nowrap;
  color: rgb(var(--v-theme-on-surface));
}

.code-card__boxes {
  display: flex;
  justify-content: center;
  gap: 8px;
}

.code-card__box {
  display: grid;
  place-items: center;
  width: 54px;
  height: 64px;
  border: 1.5px solid rgb(var(--v-theme-primary));
  border-radius: 10px;
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-on-surface));
  font-family: monospace;
  font-size: 32px;
  font-weight: 500;
}
</style>
