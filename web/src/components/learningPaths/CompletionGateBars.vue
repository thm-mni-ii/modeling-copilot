<template>
  <div>
    <div v-for="row in result.categories" :key="row.key" class="gate-row">
      <div class="d-flex justify-space-between ga-2 text-caption">
        <strong>{{ row.label }}</strong>
        <span>{{ format(row.percent) }}<span v-if="row.required != null" class="text-medium-emphasis"> · mind. {{ format(row.required) }}</span></span>
      </div>
      <div class="gate-bar">
        <v-progress-linear :model-value="row.percent" :color="row.required == null ? 'primary' : row.met ? 'success' : 'error'" :height="6" rounded :aria-label="`${row.label}: ${format(row.percent)}${row.required == null ? '' : `, nötig ${format(row.required)}`}`" />
        <span v-if="row.required != null" class="gate-marker" :style="{ left: `${row.required}%` }" />
      </div>
    </div>
    <div class="gate-total">
      <span class="text-caption">Gesamt erkannt</span>
      <strong :class="['text-h6', result.gated ? (result.passed ? 'text-success' : 'text-error') : '']">{{ format(result.overall.percent) }}</strong>
      <span v-if="result.overall.required != null" class="text-caption text-medium-emphasis">mind. {{ format(result.overall.required) }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import type { GateResult } from '@/utils/completionGate'

defineProps<{ result: GateResult }>()

const number = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 0 })
// Rounded down so a bar never looks reached while it is not.
const format = (value: number) => `${number.format(Math.floor(value))} %`
</script>

<style scoped>
.gate-row { margin-bottom: 12px; }
.gate-bar { position: relative; margin-top: 4px; }
.gate-marker { position: absolute; top: -3px; bottom: -3px; width: 2px; margin-left: -1px; background: rgb(var(--v-theme-on-surface)); border-radius: 1px; pointer-events: none; }
.gate-total { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; margin-top: 16px; }
</style>
