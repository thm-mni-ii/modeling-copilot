<template>
  <div class="user-test pa-2">
    <div class="d-flex align-center ga-2 mb-2">
      <h2 class="text-subtitle-1">Try out the model</h2>
      <v-spacer />
      <v-btn size="small" variant="text" prepend-icon="mdi-format-list-numbered" @click="emit('leave')">Workflow steps</v-btn>
    </div>
    <v-alert v-if="failure || run.error.value" type="error" variant="tonal" density="compact" class="mb-3">
      {{ failure || 'The run could not be loaded.' }}
      <template v-if="!failure" #append><v-btn size="small" variant="text" @click="run.reload">Try again</v-btn></template>
    </v-alert>
    <v-alert v-if="run.generation.value && run.outdated.value" type="info" variant="tonal" density="compact" class="mb-3">
      The model has changed since these tables were created.
      <template #append><v-btn size="small" variant="text" :loading="busy" @click="start">Start again</v-btn></template>
    </v-alert>

    <ol class="steps">
      <li v-for="(title, index) in STEPS" :key="title" class="step" :class="{ 'step--later': index > current }" :aria-current="index === current ? 'step' : undefined">
        <v-icon :icon="index < current ? 'mdi-check-circle' : `mdi-numeric-${index + 1}-circle${index === current ? '' : '-outline'}`" :color="index < current ? 'success' : index === current ? 'primary' : undefined" class="step-icon" />
        <div class="step-content">
          <h3 class="text-body-1" :class="{ 'font-weight-medium': index === current }">{{ title }}</h3>

          <template v-if="index === 0">
            <v-btn v-if="run.reviewable.value" block color="primary" class="mt-2" prepend-icon="mdi-table-eye" @click="run.reviewing.value = true">Show tables</v-btn>
            <template v-else-if="run.database.value">
              <v-btn block variant="tonal" class="mt-2" prepend-icon="mdi-database-search-outline" :disabled="run.browsing.value" @click="run.browsing.value = true">Open database</v-btn>
            </template>
            <p v-else-if="run.running.value" class="text-body-2 text-medium-emphasis" role="status"><v-progress-linear indeterminate class="my-2" />The model is being turned into tables.</p>
            <template v-else-if="!loading">
              <v-alert v-if="failedStep" type="error" variant="tonal" density="compact" class="my-2">{{ failedStep.resultSummary ?? 'The tables could not be created.' }}</v-alert>
              <v-btn block color="primary" class="mt-2" prepend-icon="mdi-play" :loading="busy" @click="start">Create tables from the model</v-btn>
            </template>
          </template>

          <template v-else-if="index === 1 && run.database.value">
            <p v-if="generating" class="text-body-2 text-medium-emphasis" role="status"><v-progress-linear indeterminate class="my-2" />Writing rows. This usually takes about a minute, longer if the AI server has to load the model first.</p>
            <template v-else>
              <v-alert v-if="data?.state === 'failed'" type="error" variant="tonal" density="compact" class="my-2">{{ data.message }}</v-alert>
              <template v-else-if="data">
                <p class="text-body-2" role="status">{{ inserted }} rows added{{ data.rejected.length ? `, ${data.rejected.length} refused by the database` : '' }}.</p>
                <details v-if="data.rejected.length" class="text-caption mt-1">
                  <summary>Refused rows</summary>
                  <ul class="pl-4">
                    <li v-for="(row, number) in data.rejected" :key="number"><strong>{{ row.table }}</strong>: {{ Object.values(row.values).map(value => value ?? 'NULL').join(', ') }}<br><span class="text-medium-emphasis">{{ row.error }}</span></li>
                  </ul>
                </details>
                <v-btn v-if="!formOpen" size="small" variant="text" class="px-0" prepend-icon="mdi-plus" @click="formOpen = true">Add more rows</v-btn>
              </template>
              <form v-if="formOpen || data?.state !== 'succeeded'" class="mt-2" @submit.prevent="generate">
                <v-text-field v-model.number="rows" type="number" min="1" max="30" label="Rows per table, roughly" density="compact" variant="outlined" hide-details class="mb-1" />
                <v-checkbox v-if="task" v-model="withTask" label="Include the task description" density="compact" hide-details />
                <v-select v-model="limits" :items="LIMITS" label="Rows that do not fit the model" hint="Real-life values that the tables, keys or data types cannot take. Some of them are refused." persistent-hint density="compact" variant="outlined" class="mt-2 mb-2" />
                <v-textarea v-model="wishes" label="Instructions (optional)" placeholder="For example: two people with the same name" rows="2" auto-grow max-rows="8" density="compact" variant="outlined" maxlength="4000" hide-details class="mt-1 mb-2" />
                <v-btn block type="submit" color="primary" prepend-icon="mdi-database-plus-outline" :loading="busy" :disabled="!(rows >= 1 && rows <= 30)">Generate data</v-btn>
              </form>
              <v-btn v-if="!list" block size="small" variant="text" class="mt-1" :disabled="busy" @click="check">Check only the rows already there</v-btn>
            </template>
          </template>

          <template v-else-if="index === 2 && list">
            <p v-if="list.state === 'running'" class="text-body-2 text-medium-emphasis" role="status"><v-progress-linear indeterminate class="my-2" />Checking the normal forms and trying out what goes wrong.</p>
            <template v-else>
              <v-alert v-if="list.state === 'failed'" type="error" variant="tonal" density="compact" class="my-2">{{ list.message }}</v-alert>
              <ul v-else class="forms">
                <li v-for="form in list.normalForms" :key="form.table" class="text-body-2">
                  <strong>{{ form.table }}</strong>: {{ formText(form) }}
                  <button v-for="violation in form.violations" :key="violation.id" type="button" class="violation text-caption" @click="show({ table: form.table, columns: [...violation.determinant, ...violation.dependents], rows: violation.rows, elementIds: violation.elementIds, violating: violation.dependents })">Not {{ violation.form }}: {{ violation.reason }}</button>
                </li>
              </ul>
              <v-btn size="small" variant="text" class="px-0" prepend-icon="mdi-refresh" :loading="busy" :disabled="generating" @click="check">Check again</v-btn>
            </template>
          </template>

          <DesignEvidence v-else-if="index === 3 && list?.state === 'succeeded'" :key="list.id" :evidence="list" class="mt-1" @show="show" />
        </div>
      </li>
    </ol>

    <SchemaReviewDialog v-if="run.reviewable.value" :key="`review-${run.generationId.value}`" v-model="run.reviewing.value" :generation-id="run.generationId.value" :schema="run.reviewable.value" @confirmed="run.browseWhenReady" />
    <DatabaseDialog v-if="run.database.value" ref="dialog" :key="`database-${run.generationId.value}`" v-model="run.browsing.value" :generation-id="run.generationId.value" :expires-at="run.database.value.expiresAt" :schema="run.schema.value" @changed="reset" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { DesignEvidenceList, EvidenceForm, TestDataRequest, TestDataRun } from '@/services/api/types/databaseGeneration'
import databaseGenerations from '@/services/databaseGenerations'
import { useDatabaseGeneration } from '@/composables/useDatabaseGeneration'
import { useEvaluationResult } from '@/composables/useEvaluationResult'
import { useGenerationRun } from '@/composables/useGenerationRun'
import { useModelWorkspaceStore } from '@/stores/modelWorkspace'
import { apiMessage } from '@/utils/apiMessage'
import { taskText } from '@/utils/taskText'
import DatabaseDialog from './DatabaseDialog.vue'
import type { DesignPlace } from './DatabaseDesignCheck.vue'
import DesignEvidence from './DesignEvidence.vue'
import SchemaReviewDialog from './SchemaReviewDialog.vue'

const STEPS = ['Tables', 'Data', 'Check', 'What goes wrong']
const LIMITS = [{ title: 'None', value: 'none' }, { title: 'Some', value: 'some' }, { title: 'Many (takes longer)', value: 'many' }]

const props = defineProps<{ modelId: string }>()
const emit = defineEmits<{ leave: [] }>()
const context = useDatabaseGeneration()
const workspace = useModelWorkspaceStore()

const run = useGenerationRun()
const failedStep = computed(() => run.generation.value?.steps.find(step => step.status === 'failed'))
const databaseId = computed(() => run.database.value ? run.generationId.value : '')
// 'waiting' ends the polling while there is nothing yet.
const { result: dataResult, reload: reloadData } = useEvaluationResult<TestDataRun | { state: 'waiting' }>(
  () => databaseId.value, async id => ({ data: (await databaseGenerations.latestTestData(id)).data ?? { state: 'waiting' } }), () => Boolean(databaseId.value))
const data = computed(() => dataResult.value && 'id' in dataResult.value ? dataResult.value : null)
const generating = computed(() => data.value?.state === 'running')
const inserted = computed(() => Object.values(data.value?.inserted ?? {}).reduce((sum, count) => sum + count, 0))
const { result: listResult, reload: reloadList } = useEvaluationResult<DesignEvidenceList | { state: 'waiting' }>(
  () => databaseId.value, async id => ({ data: (await databaseGenerations.latestEvidence(id)).data ?? { state: 'waiting' } }), () => Boolean(databaseId.value))
/** While rows are being written, the earlier list no longer fits. */
const list = computed(() => !generating.value && listResult.value && 'id' in listResult.value ? listResult.value : null)
const current = computed(() => !run.database.value ? 0 : !list.value ? 1 : list.value.state === 'succeeded' ? 3 : 2)

const formText = ({ highest, violations }: EvidenceForm) =>
  highest === null ? 'not determined, no repeated values' : violations.length ? highest === 'none' ? 'not in 1NF' : `at most ${highest}` : 'no violation found'

const busy = ref(false)
const failure = ref('')
const act = async (action: () => Promise<unknown>, fallback: string) => {
  if (busy.value) return
  busy.value = true
  failure.value = ''
  try {
    await action()
  } catch (cause) {
    failure.value = apiMessage(cause, fallback)
  } finally {
    busy.value = false
  }
}
const start = () => act(async () => {
  if (context) run.follow((await databaseGenerations.start(await context.saveModel())).data.id)
}, 'The tables could not be created.')

const rows = ref(8)
const limits = ref<TestDataRequest['limits']>('some')
const wishes = ref('')
const task = computed(() => taskText(workspace.taskVersion?.data.contentHtml ?? '').trim().slice(0, 10_000))
const withTask = ref(true)
const formOpen = ref(false)
const generate = () => act(async () => {
  await databaseGenerations.generateTestData(databaseId.value, { rows: rows.value, limits: limits.value, wishes: wishes.value.trim(), task: withTask.value ? task.value : '' })
  formOpen.value = false
  await reloadData()
}, 'The data could not be generated.')
const check = () => act(async () => {
  await databaseGenerations.collectEvidence(databaseId.value)
  await reloadList()
}, 'The rows could not be checked.')

const dialog = ref<InstanceType<typeof DatabaseDialog> | null>(null)
// The check starts by itself as soon as the rows are stored.
watch(generating, (now, before) => {
  if (now || !before) return
  void reloadList()
  void dialog.value?.refresh()
})
const reset = () => Promise.all([run.reload(), reloadData(), reloadList()])
const show = async (place: DesignPlace) => {
  run.browsing.value = true
  await nextTick()
  dialog.value?.showPlace(place)
}

// The panel unmounts with its tab, so everything comes from the server.
const loading = ref(true)
watch(() => props.modelId, async (modelId, _previous, onCleanup) => {
  let active = true
  onCleanup(() => { active = false })
  loading.value = true
  try {
    const last = (await databaseGenerations.latest(modelId)).data
    if (active && last && !run.generationId.value) run.generationId.value = last.id
  } catch {
    if (active) failure.value = 'The last run could not be loaded.'
  } finally {
    if (active) loading.value = false
  }
}, { immediate: true })
</script>

<style scoped>
/* The sidebar frame disables selection; texts must stay copyable. */
.user-test { height: 100%; overflow: auto; user-select: text; }
.steps { padding: 0; list-style: none; }
.step { display: flex; gap: 10px; padding-block: 10px; border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.08); }
.step--later { opacity: 0.6; }
.step-icon { flex: none; margin-top: 1px; }
.step-content { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.forms { padding: 0; list-style: none; }
.violation { display: block; text-align: left; text-decoration: underline; text-underline-offset: 2px; }
</style>
