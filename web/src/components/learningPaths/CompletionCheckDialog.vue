<template>
  <v-dialog v-model="open" max-width="520" :persistent="busy" aria-label="Abgabeprüfung">
    <v-card>
      <v-card-title class="text-wrap">{{ title }}</v-card-title>
      <v-card-text>
        <template v-if="!result">
          <p v-if="error" class="mb-0">{{ error }}</p>
          <v-progress-linear v-else indeterminate color="primary" rounded height="6" aria-label="Prüfung läuft" />
        </template>
        <template v-else>
          <CompletionSummary :result="result" />
          <template v-if="result.passed">
            <v-alert type="success" variant="tonal" density="compact" class="mt-4">
              Du hast genug erreicht. Nach der Abgabe steht deine Punktzahl fest; dein Modell kannst du weiter bearbeiten.
            </v-alert>
            <v-checkbox v-model="acknowledged" class="mt-2" density="compact" hide-details label="Ich möchte jetzt abgeben." />
          </template>
          <v-alert v-else type="info" variant="tonal" density="compact" class="mt-4">
            <template v-if="helpAvailable">Hier erhältst du keine Hinweise zu deinem Modell. Nutze dafür „Ich brauche Hilfe“: Die Modellprüfung zeigt deinen Fortschritt mit Markierungen direkt im Modell.</template>
            <template v-else>Modelliere weiter und schließe dann erneut ab.</template>
          </v-alert>
        </template>
      </v-card-text>
      <v-card-actions class="flex-wrap">
        <v-btn v-if="result && !result.passed && helpAvailable" variant="text" prepend-icon="mdi-help-circle-outline" @click="emit('help')">Wie bekomme ich Feedback?</v-btn>
        <v-spacer />
        <v-btn :variant="result?.passed ? 'text' : 'flat'" :color="result?.passed ? undefined : 'primary'" :disabled="busy" @click="open = false">Weiter modellieren</v-btn>
        <v-btn v-if="result?.passed" color="#a33d32" variant="flat" prepend-icon="mdi-lock-outline" :loading="busy" :disabled="!acknowledged" @click="emit('submit')">Aufgabe abgeben</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import CompletionSummary from './CompletionSummary.vue'
import type { GateResult } from '@/utils/completionGate'

const props = defineProps<{ result: GateResult | null; error?: string; busy?: boolean; helpAvailable?: boolean }>()
const emit = defineEmits<{ submit: []; help: [] }>()
const open = defineModel<boolean>({ default: false })
const acknowledged = ref(false)
watch(() => props.result, () => { acknowledged.value = false })
const title = computed(() => {
  if (!props.result) return props.error ? 'Prüfung nicht möglich' : 'Dein Modell wird geprüft …'
  return props.result.passed ? 'Bereit zur Abgabe' : 'Noch nicht abgabebereit'
})
</script>
