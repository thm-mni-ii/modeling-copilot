<template>
  <v-expansion-panels v-model="expandedSteps" multiple variant="accordion">
    <v-expansion-panel v-for="(step, index) in steps" :key="step.id" :value="step.id" elevation="0" class="workflow-step">
      <v-expansion-panel-title class="workflow-step-title">
        <v-icon :color="stepColor(step.status)" :icon="stepIcon(step.status)" size="18" class="mr-3" />
        <div class="workflow-step-label">
          <span class="text-body-2">{{ index + 1 }}. {{ step.label }}</span>
          <span class="text-caption" :class="step.status === 'failed' ? 'text-error' : 'text-medium-emphasis'">{{ stepLabel(step.status) }}</span>
        </div>
      </v-expansion-panel-title>
      <v-expansion-panel-text>
        <p v-if="step.resultSummary && !step.result" class="text-caption step-summary mb-2">{{ step.resultSummary }}</p>
        <slot v-if="step.result" name="result" :step="step" :result="step.result" />
        <p v-else-if="!step.resultSummary" class="text-caption text-medium-emphasis">{{ isFinished(step.status) ? 'No structured result was recorded for this step.' : 'The result will appear when this step finishes.' }}</p>
      </v-expansion-panel-text>
    </v-expansion-panel>
  </v-expansion-panels>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import type { EvaluationStep } from '@/services/api/types/evaluation'
import type { JsonObject } from '@/services/api/types/common'
import { isFinished, stepColor, stepIcon, stepLabel } from '@/utils/workflowSteps'

const props = defineProps<{ steps: EvaluationStep[] }>()
defineSlots<{ result(props: { step: EvaluationStep; result: JsonObject }): unknown }>()
// Failed steps open by themselves, once.
const expandedSteps = ref<string[]>(props.steps.filter(step => step.status === 'failed').map(step => step.id))
watch(() => props.steps.filter(step => step.status === 'failed').map(step => step.id).join(','), (ids, previous) => {
  const known = new Set(previous?.split(',') ?? [])
  expandedSteps.value.push(...ids.split(',').filter(id => id && !known.has(id) && !expandedSteps.value.includes(id)))
})
</script>

<style scoped>
.workflow-step { border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.08); }
.workflow-step-title { padding: 12px 8px; }
.workflow-step-label { display: flex; flex-direction: column; gap: 3px; min-width: 0; overflow-wrap: anywhere; }
.step-summary { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
