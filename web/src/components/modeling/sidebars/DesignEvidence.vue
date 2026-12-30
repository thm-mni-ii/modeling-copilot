<template>
  <section aria-label="What goes wrong">
    <template v-if="evidence.items.length">
      <p class="text-caption text-medium-emphasis mb-1">Nothing of a run stays in the database.</p>
      <v-expansion-panels variant="accordion" @update:model-value="open">
        <v-expansion-panel v-for="item in evidence.items" :key="item.id" :value="item.id" elevation="0" class="entry">
          <v-expansion-panel-title class="px-1 py-2">
            <div>
              <span class="text-caption text-medium-emphasis">{{ KINDS[item.test] }} · {{ item.table }}</span>
              <p class="text-body-2">{{ item.question }}</p>
            </div>
          </v-expansion-panel-title>
          <v-expansion-panel-text>
            <pre class="sql">{{ item.sql.map(statement => `${statement};`).join('\n') }}</pre>
            <v-btn block size="small" color="primary" variant="tonal" class="mt-2" prepend-icon="mdi-play" :loading="running === item.id" :disabled="Boolean(running)" @click="run(item)">Run</v-btn>
            <v-alert v-if="failures[item.id]" type="error" variant="tonal" density="compact" class="mt-2">{{ failures[item.id] }}</v-alert>
            <div v-if="outcomes[item.id]" role="status" class="mt-2">
              <p class="text-body-2 font-weight-medium">{{ outcomes[item.id].statement }}</p>
              <template v-for="(result, index) in outcomes[item.id].results" :key="index">
                <p v-if="result.error" class="text-caption text-error">{{ result.error }}</p>
                <v-table v-else-if="result.rows.length" density="compact" class="result">
                  <thead><tr><th v-for="name in Object.keys(result.rows[0])" :key="name" scope="col">{{ name }}</th></tr></thead>
                  <tbody><tr v-for="(row, number) in result.rows" :key="number"><td v-for="(value, name) in row" :key="name">{{ value ?? 'NULL' }}</td></tr></tbody>
                </v-table>
                <p v-else class="text-caption text-medium-emphasis">{{ result.rowCount ?? 0 }} rows</p>
              </template>
              <v-alert density="compact" variant="tonal" color="primary" icon="mdi-lightbulb-on-outline" class="mt-2 text-body-2">
                {{ item.learning }}
                <p v-if="item.violates" class="text-caption mt-1">Violated: {{ item.violates }}</p>
              </v-alert>
            </div>
          </v-expansion-panel-text>
        </v-expansion-panel>
      </v-expansion-panels>
      <p v-if="evidence.wordedBy" class="text-caption text-medium-emphasis mt-2">Found by rules and tried in the database, worded by {{ evidence.wordedBy }}.</p>
      <p v-else class="text-caption text-medium-emphasis mt-2">The language model did not answer, so these are the plain texts.</p>
    </template>
    <p v-else class="text-body-2">These rows show no problem. This does not prove that the design has none. Other rows may show one.</p>
    <p v-if="evidence.coincidences" class="text-caption text-medium-emphasis">{{ evidence.coincidences }} left out, because the language model considers them an accident of these rows.</p>
  </section>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import type { DesignEvidenceList, EvidenceItem, EvidenceOutcome } from '@/services/api/types/databaseGeneration'
import databaseGenerations from '@/services/databaseGenerations'
import { apiMessage } from '@/utils/apiMessage'

const KINDS: Record<EvidenceItem['test'], string> = {
  store_two_things: 'Key too narrow', store_alone: 'Insertion anomaly', change_fact: 'Update anomaly', delete_one: 'Deletion anomaly',
  split_field: 'Search fails', add_value: 'No room for another value', wrong_type: 'Type does not fit', other_notation: 'Same value, other notation', contradiction: 'Can contradict itself', second_partner: 'Only one partner possible', refused_row: 'Row refused'
}

const props = defineProps<{ evidence: DesignEvidenceList }>()
const emit = defineEmits<{ show: [item: EvidenceItem] }>()

const open = (id: unknown) => {
  const item = props.evidence.items.find(item => item.id === id)
  if (item) emit('show', item)
}

const running = ref('')
const outcomes = ref<Record<string, EvidenceOutcome>>({})
const failures = ref<Record<string, string>>({})
const run = async (item: EvidenceItem) => {
  running.value = item.id
  delete failures.value[item.id]
  try {
    outcomes.value[item.id] = (await databaseGenerations.runEvidence(props.evidence.id, item.id)).data
  } catch (cause) {
    delete outcomes.value[item.id]
    failures.value[item.id] = apiMessage(cause, 'The statement could not be run.')
  } finally {
    running.value = ''
  }
}
</script>

<style scoped>
.entry { background: transparent; border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.12); }
.entry :deep(.v-expansion-panel-text__wrapper) { padding: 0 4px 12px; }
.sql { padding: 8px; font-size: 0.75rem; white-space: pre-wrap; overflow-wrap: anywhere; background: rgba(var(--v-theme-on-surface), 0.05); border-radius: 4px; }
.result { max-height: 220px; overflow: auto; }
</style>
