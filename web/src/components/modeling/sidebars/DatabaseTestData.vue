<template>
  <v-btn size="small" variant="tonal" :prepend-icon="running ? undefined : 'mdi-database-plus-outline'" @click="open = true">
    <v-progress-circular v-if="running" indeterminate size="14" width="2" class="mr-2" />
    {{ running ? 'Generating test data' : 'Generate test data' }}
  </v-btn>
  <v-dialog v-model="open" max-width="760" scrollable>
    <v-card>
      <v-card-title class="d-flex align-center">Generate test data<v-spacer /><v-btn icon="mdi-close" size="small" variant="text" aria-label="Close" @click="open = false" /></v-card-title>
      <v-card-text>
        <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mb-4">{{ error }}</v-alert>
        <v-alert v-else-if="running && run" type="info" variant="tonal" density="compact" class="mb-4" role="status">
          Running since {{ new Date(run.startedAt).toLocaleTimeString() }}. This can take many minutes. You can close this window and go on working.
        </v-alert>
        <v-alert v-else-if="run?.state === 'failed'" type="error" variant="tonal" density="compact" class="mb-4">{{ run.message }}</v-alert>
        <template v-else-if="run?.state === 'succeeded'">
          <v-alert type="success" variant="tonal" density="compact" class="mb-4" role="status">
            Last run, {{ new Date(run.finishedAt ?? run.startedAt).toLocaleString() }}: {{ insertedText }}<br>
            <span class="text-medium-emphasis">Written by {{ run.model }}</span>
          </v-alert>
          <v-alert v-if="run.rejected.length" type="warning" variant="tonal" density="compact" class="mb-4">
            The database did not accept {{ run.rejected.length }} rows. Can they happen in reality? Then the model may need a change.
            <ul class="rejected mt-2">
              <li v-for="(row, index) in run.rejected" :key="index">
                <strong>{{ row.table }}</strong>: {{ Object.values(row.values).map(value => value ?? 'NULL').join(', ') }}<br>
                <span class="text-medium-emphasis">{{ row.error }}</span>
              </li>
            </ul>
          </v-alert>
        </template>
        <v-textarea v-model="wishes" label="What should the data be like? (optional)" rows="4" auto-grow max-rows="12" variant="outlined" counter="4000" maxlength="4000" hide-details="auto" :disabled="running" />
        <div class="d-flex flex-wrap ga-2 mt-2 mb-4">
          <v-chip v-for="example in EXAMPLES" :key="example" size="small" variant="outlined" :disabled="running" @click="wishes = [wishes.trim(), example].filter(Boolean).join('\n')">{{ example }}</v-chip>
        </div>
        <template v-if="suggestions.length">
          <p class="text-body-2 mb-1">From the design check: cases that would show whether a suspected weakness is real</p>
          <div class="d-flex flex-column align-start ga-1 mb-4">
            <v-btn v-for="suggestion in suggestions" :key="suggestion" size="small" variant="outlined" prepend-icon="mdi-plus" class="suggestion" :disabled="running || wishes.includes(suggestion)" @click="addSuggestions([suggestion])">{{ suggestion }}</v-btn>
            <v-btn v-if="suggestions.length > 1" size="small" variant="text" :disabled="running || suggestions.every(suggestion => wishes.includes(suggestion))" @click="addSuggestions(suggestions)">Add all</v-btn>
          </div>
        </template>
        <v-select v-model="model" :items="modelItems" :loading="loadingModels" label="Language model" :hint="modelHint" persistent-hint variant="outlined" density="compact" class="mb-4" :disabled="running" />
        <v-text-field v-model.number="rows" type="number" min="1" max="30" label="Rows for each main table" hint="Numbers in your description take precedence." persistent-hint variant="outlined" density="compact" class="mb-4 rows" :disabled="running" />
        <v-textarea v-model="task" label="Task description (optional)" hint="Helps the data fit the setting. Filled in if the model belongs to a task." persistent-hint rows="2" auto-grow max-rows="6" variant="outlined" maxlength="10000" :disabled="running" />
      </v-card-text>
      <v-card-actions>
        <span class="text-caption text-medium-emphasis ml-2">The rows are added to those already there.</span>
        <v-spacer />
        <v-btn color="primary" variant="flat" :loading="starting" :disabled="running || loadingModels || !(rows >= 1 && rows <= 30)" @click="start">Generate</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { TestDataRun } from '@/services/api/types/databaseGeneration'
import databaseGenerations from '@/services/databaseGenerations'
import { useEvaluationResult } from '@/composables/useEvaluationResult'
import { useModelWorkspaceStore } from '@/stores/modelWorkspace'
import { taskText } from '@/utils/taskText'

const EXAMPLES = [
  '20 complete receipts, each with several items.',
  'Two different people with the same name.',
  'Rows to test this query, some that match and some that do not: SELECT ...'
]

const props = withDefaults(defineProps<{ generationId: string; suggestions?: string[] }>(), { suggestions: () => [] })
const emit = defineEmits<{ finished: [] }>()
const workspace = useModelWorkspaceStore()
const open = ref(false)

// 'waiting' ends the polling while there is no run yet.
const { result, reload } = useEvaluationResult<TestDataRun | { state: 'waiting' }>(
  () => props.generationId, async id => ({ data: (await databaseGenerations.latestTestData(id)).data ?? { state: 'waiting' } }))
const run = computed(() => result.value && 'id' in result.value ? result.value : null)
const running = computed(() => run.value?.state === 'running')
const insertedText = computed(() => Object.entries(run.value?.inserted ?? {}).map(([table, count]) => `${count} ${table}`).join(', '))
watch(running, (now, before) => { if (before && !now) emit('finished') })

const wishes = ref('')
// Whoever writes the rows decides whether a case is ordinary; the check only knows the structure.
const addSuggestions = (added: string[]) => {
  for (const suggestion of added) {
    const text = [wishes.value.trim(), `If this happens in everyday life: ${suggestion}`].filter(Boolean).join('\n')
    if (!wishes.value.includes(suggestion) && text.length <= 4_000) wishes.value = text
  }
}
const rows = ref(10)
const task = ref(taskText(workspace.taskVersion?.data.contentHtml ?? ''))
// null = the local model. The offer of the AI server changes, so it is asked whenever the window opens.
const model = ref<string | null>(null)
const models = ref<string[]>([])
const modelMessage = ref<string | null>(null)
const loadingModels = ref(false)
const modelItems = computed(() => [...models.value.map(name => ({ title: `${name.split('/').pop()} (AI server)`, value: name as string | null })), { title: 'Gemma 4 E4B (local, slow)', value: null }])
const modelHint = computed(() => model.value ? 'If the AI server does not answer, choose the local model.' : modelMessage.value ?? 'Runs without the AI server and can take many minutes.')
let chosen = false
watch(open, async now => {
  if (!now) return
  loadingModels.value = true
  try {
    const { data } = await databaseGenerations.testDataModels(props.generationId)
    models.value = data.models
    modelMessage.value = data.message
  } catch {
    models.value = []
    modelMessage.value = 'The models of the AI server could not be loaded.'
  } finally {
    loadingModels.value = false
  }
  if (!chosen || (model.value && !models.value.includes(model.value))) model.value = models.value[0] ?? null
  chosen = models.value.length > 0
})
// The last input comes back, so that it can be changed and run again.
const stop = watch(run, last => {
  if (!last) return
  if (!wishes.value) wishes.value = last.request.wishes
  rows.value = last.request.rows
  if (!task.value) task.value = last.request.task
  stop()
})

const starting = ref(false)
const error = ref('')
const start = async () => {
  starting.value = true
  error.value = ''
  try {
    await databaseGenerations.generateTestData(props.generationId, { wishes: wishes.value.trim(), rows: rows.value, task: task.value.trim(), model: model.value })
    await reload()
  } catch (cause) {
    error.value = (cause as { response?: { data?: { message?: string } } }).response?.data?.message ?? 'The generation could not be started.'
  } finally {
    starting.value = false
  }
}
</script>

<style scoped>
.rows { max-width: 260px; }
.suggestion { height: auto; min-height: 28px; padding-block: 4px; text-transform: none; }
.suggestion :deep(.v-btn__content) { white-space: normal; text-align: left; }
.rejected { max-height: 180px; padding-left: 18px; overflow: auto; font-size: 0.8rem; }
</style>
