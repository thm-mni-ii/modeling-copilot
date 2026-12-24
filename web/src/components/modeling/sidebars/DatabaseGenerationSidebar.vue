<template>
  <div class="database-generation pa-2">
    <v-btn block color="primary" prepend-icon="mdi-play" :loading="starting" :disabled="running || !modelId" @click="start">Start</v-btn>
    <v-btn block class="mt-2" color="primary" variant="tonal" prepend-icon="mdi-school-outline" :disabled="starting || running || !modelId" @click="emit('guided', true)">Start User Test Run</v-btn>
    <v-btn v-if="openTest" block class="mt-1" size="small" variant="text" @click="emit('guided', false)">Continue the last User Test Run</v-btn>
    <v-alert v-if="startError || error" type="error" variant="tonal" density="compact" class="mt-3">
      {{ startError || 'The result could not be loaded.' }}
      <v-btn v-if="!startError" size="small" variant="text" @click="reload">Try again</v-btn>
    </v-alert>
    <template v-if="generation">
      <div class="d-flex flex-wrap align-center ga-2 mt-3">
        <v-chip :color="stepColor(generation.state)" size="small" variant="tonal">{{ stepLabel(generation.state) }}</v-chip>
        <span class="text-caption text-medium-emphasis" role="status">{{ finishedSteps(generation.steps) }} / {{ generation.steps.length }} steps finished</span>
      </div>
      <p class="text-caption text-medium-emphasis mt-1 mb-2">Started {{ new Date(generation.startedAt).toLocaleString() }}</p>
      <v-progress-linear v-if="running" :model-value="100 * finishedSteps(generation.steps) / generation.steps.length" aria-label="Workflow progress" />
      <v-alert v-if="outdated" type="info" variant="tonal" density="compact" class="mb-2">The model has changed since this run.</v-alert>
      <p v-if="generation.reusedFrom" class="text-caption text-medium-emphasis mb-2">The model has not changed, so the analysis from {{ new Date(generation.reusedFrom).toLocaleString() }} is used.</p>
      <v-btn v-if="reviewable" block class="mb-2" color="warning" variant="flat" prepend-icon="mdi-table-edit" @click="reviewing = true">Review schema</v-btn>
      <template v-else-if="database">
        <v-btn block class="mb-2" color="primary" variant="flat" prepend-icon="mdi-database-search-outline" @click="browsing = true">Open database</v-btn>
        <DatabaseDialog :key="`database-${generation.id}`" v-model="browsing" :generation-id="generation.id" :expires-at="database.expiresAt" :schema="schema" @changed="reload" />
      </template>
      <v-btn v-else-if="creatable" block class="mb-2" color="primary" variant="flat" prepend-icon="mdi-database-plus-outline" :loading="creating" @click="createDatabase">Create database</v-btn>
      <p v-if="!reviewable && generation.state === 'succeeded'" class="text-caption text-medium-emphasis mb-2">To change the confirmed schema, start again. Your last changes are filled in.</p>
      <SchemaReviewDialog v-if="reviewable" :key="`review-${generation.id}`" v-model="reviewing" :generation-id="generation.id" :schema="reviewable" @confirmed="browseWhenReady" />
      <WorkflowStepList :key="generation.id" :steps="generation.steps">
        <template #result="{ step, result }">
          <p v-if="step.resultSummary" class="text-caption mb-2">{{ step.resultSummary }}</p>
          <template v-if="result.schema === 'relational-sql/v1'">
            <div v-for="(statements, dialect) in (result.sql as Record<string, string[]>)" :key="dialect" class="mb-2">
              <span class="text-caption font-weight-medium">{{ dialectNames[dialect] ?? dialect }}</span>
              <JsonResultViewer :data="result" :text="statements.join('\n\n')" :title="`SQL: ${dialectNames[dialect] ?? dialect}`" />
            </div>
          </template>
          <template v-else-if="result.schema === 'user-database/v1'" />
          <JsonResultViewer v-else :data="result" :title="step.label">
            <template v-if="result.schema === 'relational-schema/v1'" #dialog><RelationalSchemaTables :schema="(result as unknown as RelationalSchema)" /></template>
            <template v-else-if="result.schema === 'column-types/v1'" #dialog>
              <v-table density="compact" class="mb-4">
                <thead><tr><th scope="col">Table</th><th scope="col">Column</th><th scope="col">Suggested type</th><th scope="col">Note</th></tr></thead>
                <tbody>
                  <tr v-for="item in (result.columns as unknown as ColumnSuggestion[])" :key="`${item.table}.${item.column}`"><td>{{ item.table }}</td><td>{{ item.column }}</td><td>{{ typeText(item) }}</td><td>{{ item.check ? 'Please check' : '' }}</td></tr>
                </tbody>
              </v-table>
            </template>
          </JsonResultViewer>
        </template>
      </WorkflowStepList>
    </template>
    <p v-else-if="!loading && !error" class="text-caption text-medium-emphasis mt-3">Draw a model and start the run. Each step then shows its result here.</p>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ColumnSuggestion, RelationalSchema } from '@/services/api/types/databaseGeneration'
import databaseGenerations from '@/services/databaseGenerations'
import { useDatabaseGeneration } from '@/composables/useDatabaseGeneration'
import { useGenerationRun } from '@/composables/useGenerationRun'
import { apiMessage } from '@/utils/apiMessage'
import { finishedSteps, isFinished, stepColor, stepLabel } from '@/utils/workflowSteps'
import DatabaseDialog from './DatabaseDialog.vue'
import JsonResultViewer from './JsonResultViewer.vue'
import { typeText } from '@/utils/columnTypes'
import RelationalSchemaTables from './RelationalSchemaTables.vue'
import SchemaReviewDialog from './SchemaReviewDialog.vue'
import WorkflowStepList from './WorkflowStepList.vue'

const props = defineProps<{ modelId: string | null; openTest: boolean }>()
const emit = defineEmits<{ guided: [fresh: boolean] }>()
const context = useDatabaseGeneration()
const dialectNames: Record<string, string> = { postgresql: 'PostgreSQL', mysql: 'MySQL' }

const { generationId, generation, loading, error, reload, stepOf, running, outdated, reviewing, reviewable, follow, browsing, database, schema, browseWhenReady } = useGenerationRun()
const creatable = computed(() => isFinished(generation.value?.state ?? '') && stepOf('render_sql')?.status === 'succeeded')
const creating = ref(false)
const createDatabase = async () => {
  creating.value = true
  startError.value = ''
  try {
    await databaseGenerations.createDatabase(generationId.value)
    browseWhenReady()
  } catch (cause) {
    startError.value = apiMessage(cause, 'The database could not be created.')
    void reload()
  } finally {
    creating.value = false
  }
}

const starting = ref(false)
const startError = ref('')
const start = async () => {
  if (!context) return
  starting.value = true
  startError.value = ''
  try {
    follow((await databaseGenerations.start(await context.saveModel())).data.id)
  } catch (cause) {
    startError.value = apiMessage(cause, 'The run could not be started.')
  } finally {
    starting.value = false
  }
}

// The panel unmounts with its tab, so the last run comes from the server.
watch(() => props.modelId, async (modelId, _previous, onCleanup) => {
  let active = true
  onCleanup(() => { active = false })
  generationId.value = ''
  if (!modelId) return
  try {
    const last = (await databaseGenerations.latest(modelId)).data
    if (active && last && !generationId.value) generationId.value = last.id
  } catch {
    if (active) startError.value = 'The last run could not be loaded.'
  }
}, { immediate: true })
</script>

<style scoped>
/* The sidebar frame disables selection; results must stay copyable. */
.database-generation { height: 100%; overflow: auto; user-select: text; }
</style>
