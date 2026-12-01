<template>
  <div>
    <strong class="text-h5">{{ Math.floor(result.overall.percent) }} % erkannt</strong>
    <p v-if="requirement" class="text-body-2 mt-1">{{ requirement }} benötigt, um die Aufgabe abzuschließen.</p>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { GateResult } from '@/utils/completionGate'

// Deliberately names no categories: detailed feedback is only available through "Ich brauche Hilfe".
const props = defineProps<{ result: GateResult }>()
// The thresholds come from the task configuration: overall, per category or both.
const requirement = computed(() => {
  const overall = props.result.overall.required
  const values = props.result.categories.flatMap((row) => (row.required == null ? [] : [row.required]))
  if (overall != null) return values.length ? `${overall} % insgesamt und zusätzliche Mindestwerte in einzelnen Bereichen` : `${overall} %`
  if (!values.length) return null
  const [low, high] = [Math.min(...values), Math.max(...values)]
  if (values.length < props.result.categories.length) return 'Mindestwerte in einzelnen Bereichen'
  return low === high ? `${low} % in jedem Bereich` : `Je nach Bereich ${low} bis ${high} %`
})
</script>
