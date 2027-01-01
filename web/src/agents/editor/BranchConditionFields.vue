<template>
  <v-combobox :model-value="condition?.field ?? null" :items="fields" :return-object="false" label="Wenn" hint="Feld, auch mit Pfad wie result.score" persistent-hint variant="outlined" density="compact" @update:model-value="change({ field: $event ?? '' })" />
  <v-select :model-value="condition?.operator ?? 'equals'" :items="OPERATORS" label="Vergleich" variant="outlined" density="compact" hide-details @update:model-value="change({ operator: $event })" />
  <v-text-field v-if="!condition || !['empty', 'not_empty'].includes(condition.operator)" :model-value="condition?.value ?? ''" label="Wert" hint="true und false stehen für Ja und Nein" persistent-hint variant="outlined" density="compact" maxlength="200" @change="change({ value: parse(($event.target as HTMLInputElement).value) })" />
</template>

<script setup lang="ts">
import type { BranchCondition } from '@/services/agentDefinitions'

const props = defineProps<{ condition: BranchCondition | null; fields: { title: string; value: string }[] }>()
const emit = defineEmits<{ change: [condition: BranchCondition | null] }>()

const OPERATORS: { value: BranchCondition['operator']; title: string }[] = [
  { value: 'equals', title: 'ist gleich' },
  { value: 'not_equals', title: 'ist nicht gleich' },
  { value: 'greater', title: 'ist größer als' },
  { value: 'less', title: 'ist kleiner als' },
  { value: 'contains', title: 'enthält' },
  { value: 'empty', title: 'ist leer' },
  { value: 'not_empty', title: 'ist nicht leer' }
]
const parse = (text: string) => (text === 'true' ? true : text === 'false' ? false : text !== '' && !Number.isNaN(Number(text)) ? Number(text) : text)
// The server accepts only this form of a path; anything else would make the draft impossible to save.
const PATH = /^[a-z][a-z0-9_]{0,39}(\.[A-Za-z0-9_-]{1,60}){0,5}$/
const change = (part: Partial<BranchCondition>) => {
  const next = { field: '', operator: 'equals' as const, value: null, ...props.condition, ...part }
  emit('change', PATH.test(next.field) ? next : null)
}
</script>
