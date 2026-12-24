<template>
  <div class="user-test pa-2">
    <div class="d-flex align-center ga-2 mb-2">
      <h2 class="text-subtitle-1">User Test Run</h2>
      <span v-if="test" class="text-caption text-medium-emphasis">Round {{ test.round }}</span>
      <v-spacer />
      <v-btn size="small" variant="text" prepend-icon="mdi-format-list-numbered" @click="emit('leave', testId || null)">Single steps</v-btn>
    </div>

    <v-alert v-if="failure || error" type="error" variant="tonal" density="compact" class="mb-3">
      {{ failure || 'The test could not be loaded.' }}
      <template #append><v-btn v-if="error" size="small" variant="text" @click="reload">Try again</v-btn></template>
    </v-alert>
    <v-alert v-if="test?.retest" :type="RETEST[test.retest.status].type" variant="tonal" density="compact" class="mb-3" :title="RETEST[test.retest.status].title">
      <p class="text-body-2 mb-1">{{ test.retest.event }}</p>
      <p class="text-body-2">{{ test.retest.statement }}</p>
    </v-alert>

    <ol class="steps">
      <li v-for="(step, index) in steps" :key="step.id" class="step" :class="{ 'step--later': index > current }" :aria-current="index === current ? 'step' : undefined">
        <v-icon :icon="index < current ? 'mdi-check-circle' : `mdi-numeric-${index + 1}-circle${index === current ? '' : '-outline'}`" :color="index < current ? 'success' : index === current ? 'primary' : undefined" class="step-icon" />
        <div class="step-content">
          <h3 class="text-body-1" :class="{ 'font-weight-medium': index === current }">{{ step.title }}</h3>

          <template v-if="step.id === 'tables'">
            <template v-if="index === current">
              <v-btn v-if="run.reviewable.value" block color="primary" class="mt-2" prepend-icon="mdi-table-edit" @click="run.reviewing.value = true">Review tables</v-btn>
              <template v-else-if="startFailed">
                <v-alert v-if="run.generation.value" type="error" variant="tonal" density="compact" class="my-2">{{ failedStep?.resultSummary ?? 'The tables could not be created.' }}</v-alert>
                <v-btn block color="primary" :loading="busy" @click="start(false)">Start again</v-btn>
              </template>
              <v-btn v-else-if="run.database.value && failure" block color="primary" class="mt-2" :loading="busy" @click="prepare">Try again</v-btn>
              <p v-else class="text-body-2 text-medium-emphasis" role="status"><v-progress-linear indeterminate class="my-2" />Your model is being turned into tables.</p>
            </template>
          </template>

          <template v-else-if="step.id === 'data'">
            <template v-if="index === current && test?.phase === 'failed'">
              <v-alert type="error" variant="tonal" density="compact" class="my-2">{{ test.message }}</v-alert>
              <v-btn block color="primary" :loading="busy" @click="prepare">Try again</v-btn>
            </template>
            <p v-else-if="index === current" class="text-body-2 text-medium-emphasis" role="status"><v-progress-linear indeterminate class="my-2" />{{ STAGES[test?.stage ?? 'structure'] }}</p>
            <p v-else-if="test?.data" class="text-caption text-medium-emphasis">{{ test.data.rowCount }} rows, written by {{ test.data.model }}</p>
          </template>

          <template v-else-if="step.id === 'predict' && test?.task">
            <p class="text-body-2 mt-1 situation">{{ test.task.situation }}</p>
            <v-table density="compact" class="my-2 fields">
              <caption class="text-caption text-medium-emphasis text-left">{{ KINDS[test.task.kind].action }} <strong>{{ test.task.table }}</strong>{{ test.task.entry ? `, entry ${test.task.entry}` : '' }}</caption>
              <tbody>
                <tr v-for="field in test.task.fields" :key="field.label"><th scope="row">{{ field.label }}</th><td>{{ field.value }}<span v-if="field.means" class="text-medium-emphasis"> ({{ field.means }})</span></td></tr>
              </tbody>
            </v-table>
            <p class="text-body-2 font-weight-medium">{{ test.task.question }}</p>
            <form v-if="index === current" class="mt-1" @submit.prevent="predict">
              <v-radio-group v-model="expectation" density="compact" hide-details label="My prediction">
                <v-radio v-for="option in OPTIONS" :key="option" :value="option" :label="KINDS[test.task.kind][option]" />
              </v-radio-group>
              <v-textarea v-model="reason" label="What will happen, and why?" rows="2" auto-grow variant="outlined" density="compact" maxlength="2000" hide-details class="my-2" />
              <v-btn block type="submit" color="primary" :loading="busy" :disabled="!expectation || !reason.trim()">Save prediction</v-btn>
            </form>
            <p v-else-if="test.prediction" class="text-body-2 answer mt-1"><strong>{{ KINDS[test.task.kind][test.prediction.expectation] }}.</strong> {{ test.prediction.text }}</p>
          </template>

          <template v-else-if="step.id === 'try'">
            <v-btn v-if="index === current" block color="primary" class="mt-2" prepend-icon="mdi-play" :loading="busy" @click="carryOut">Carry it out in my database</v-btn>
            <template v-else-if="test?.outcome">
              <p class="text-body-2 font-weight-medium" role="status">{{ test.outcome.statement }}</p>
              <p v-if="test.outcome.answer" class="text-caption text-medium-emphasis">Answer of the database: {{ test.outcome.answer }}</p>
            </template>
          </template>

          <template v-else-if="step.id === 'explain' && test?.outcome">
            <p class="text-body-2 mt-1">{{ test.outcome.reflection }}</p>
            <v-btn size="small" variant="text" class="px-0" prepend-icon="mdi-crosshairs-gps" @click="showOutcome">Show it in the diagram and the table</v-btn>
            <form v-if="index === current" @submit.prevent="explain">
              <v-textarea v-model="explanation" label="Your explanation" rows="3" auto-grow variant="outlined" density="compact" maxlength="2000" hide-details class="my-2" />
              <v-btn block type="submit" color="primary" :loading="busy" :disabled="!explanation.trim()">Save explanation</v-btn>
            </form>
            <p v-else class="text-body-2 answer">{{ test.explanation }}</p>
          </template>

          <template v-else-if="step.id === 'revise' && index === current">
            <template v-if="test?.phase === 'clear'">
              <p class="text-body-2 mt-1">No everyday case caused a problem in {{ test.data?.rowCount }} rows. This does not prove that your design has no weakness.</p>
              <p v-if="test.notObserved" class="text-body-2 mt-1">{{ test.notObserved === 1 ? 'One case' : `${test.notObserved} cases` }} that might be difficult did not come up in these rows. Another round writes new ones.</p>
            </template>
            <p v-else-if="!test?.outcome?.occurred" class="text-body-2 mt-1">The case caused no problem this time. Another round looks for a new one.</p>
            <p v-else class="text-body-2 mt-1">Change your model so that this case works. Your last case is then tried again.</p>
            <p v-if="!run.outdated.value" class="text-caption text-medium-emphasis mt-1">Your model has not changed since this round.</p>
            <v-btn block color="primary" class="mt-2" prepend-icon="mdi-refresh" :loading="busy" @click="start(true)">Test again</v-btn>
          </template>
        </div>
      </li>
    </ol>

    <v-btn v-if="run.database.value && !run.browsing.value" block variant="tonal" class="mt-3" prepend-icon="mdi-database-search-outline" @click="run.browsing.value = true">Open database</v-btn>
    <v-alert v-else-if="databaseGone" type="info" variant="tonal" density="compact" class="mt-3">
      The database of this round no longer exists.
      <template #append><v-btn size="small" variant="text" :loading="busy" @click="start(true)">Test again</v-btn></template>
    </v-alert>
    <SchemaReviewDialog v-if="run.reviewable.value" :key="`review-${run.generationId.value}`" v-model="run.reviewing.value" :generation-id="run.generationId.value" :schema="run.reviewable.value" @confirmed="run.browseWhenReady" />
    <DatabaseDialog v-if="run.database.value" ref="dialog" :key="`database-${run.generationId.value}`" v-model="run.browsing.value" guided :generation-id="run.generationId.value" :expires-at="run.database.value.expiresAt" :schema="run.schema.value" @changed="run.reload" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import type { UserTest } from '@/services/api/types/databaseGeneration'
import databaseGenerations from '@/services/databaseGenerations'
import { useDatabaseGeneration } from '@/composables/useDatabaseGeneration'
import { useEvaluationResult } from '@/composables/useEvaluationResult'
import { useGenerationRun } from '@/composables/useGenerationRun'
import { useModelWorkspaceStore } from '@/stores/modelWorkspace'
import { apiMessage } from '@/utils/apiMessage'
import { taskText } from '@/utils/taskText'
import { isFinished } from '@/utils/workflowSteps'
import DatabaseDialog from './DatabaseDialog.vue'
import SchemaReviewDialog from './SchemaReviewDialog.vue'

type Expectation = NonNullable<UserTest['prediction']>['expectation']

const OPTIONS: Expectation[] = ['works', 'fails', 'unsure']
const KINDS: Record<NonNullable<UserTest['task']>['kind'], Record<Expectation | 'action', string>> = {
  insert: { action: 'New entry in', works: 'It will be stored', fails: 'It will not be stored', unsure: 'I am not sure' },
  update: { action: 'Change in', works: 'There will be one clear answer', fails: 'There will be no clear answer', unsure: 'I am not sure' },
  delete: { action: 'Delete from', works: 'Everything else is still known', fails: 'More than this entry is lost', unsure: 'I am not sure' },
  search: { action: 'Search in', works: 'It will find what I am looking for', fails: 'It will not find it', unsure: 'I am not sure' },
  full: { action: 'Already filled in', works: 'There is a place for it', fails: 'There is no place for it', unsure: 'I am not sure' }
}
const STAGES: Record<NonNullable<UserTest['stage']>, string> = {
  structure: 'Looking at your tables.', data: 'Writing everyday rows for your tables. This usually takes one to three minutes.',
  check: 'Trying out everyday cases.', task: 'Choosing a case for you.'
}
const RETEST = {
  solved: { type: 'success', title: 'Your last case works now' }, open: { type: 'warning', title: 'Your last case is still open' }, unclear: { type: 'info', title: 'Your last case did not come up' }
} as const

const props = defineProps<{ modelId: string; testId: string | null }>()
const emit = defineEmits<{ leave: [testId: string | null] }>()
const context = useDatabaseGeneration()
const workspace = useModelWorkspaceStore()

const busy = ref(false)
const failure = ref('')
const testId = ref(props.testId ?? '')
const { result: test, error, reload } = useEvaluationResult<UserTest>(() => testId.value, id => databaseGenerations.userTest(id), () => Boolean(testId.value))
const run = useGenerationRun()
watch(() => test.value?.generationId, id => { if (id && id !== run.generationId.value) run.generationId.value = id }, { immediate: true })

const steps = computed(() => [
  { id: 'tables', title: 'Create the tables' }, { id: 'data', title: 'Fill them with everyday data' },
  ...(test.value?.phase === 'clear' ? [{ id: 'revise', title: 'Result' }] : [
    { id: 'predict', title: 'Predict what happens' }, { id: 'try', title: 'Try it out' }, { id: 'explain', title: 'Explain it' }, { id: 'revise', title: 'Improve your model' }])
])
const current = computed(() => ({ structure: 0, preparing: 1, failed: 1, predict: 2, clear: 2, try: 3, explain: 4, revise: 5 })[test.value?.phase ?? 'structure'])
const startFailed = computed(() => run.generation.value ? isFinished(run.generation.value.state) && !run.database.value : Boolean(failure.value))
const failedStep = computed(() => run.generation.value?.steps.find(step => step.status === 'failed'))
// One database per person: another run may have replaced it. Before that, the tables are still being created.
const databaseGone = computed(() => Boolean(run.generation.value && !run.running.value && !run.database.value && test.value && !['structure', 'clear'].includes(test.value.phase)))

const act = async (action: () => Promise<unknown>, fallback: string) => {
  if (busy.value) return false
  busy.value = true
  failure.value = ''
  try {
    await action()
    await reload()
    return true
  } catch (cause) {
    failure.value = apiMessage(cause, fallback)
    return false
  } finally {
    busy.value = false
  }
}

const start = (continues: boolean) => act(async () => {
  if (!context) return
  const { data } = await databaseGenerations.startUserTest(await context.saveModel(), continues, taskText(workspace.taskVersion?.data.contentHtml ?? ''))
  expectation.value = null
  reason.value = explanation.value = ''
  run.follow(data.generationId)
  testId.value = data.id
}, 'The test could not be started.')
onMounted(() => { if (!props.testId) void start(false) })

const prepare = () => act(() => databaseGenerations.prepareUserTest(testId.value), 'The database could not be filled.')
// Goes on by itself as soon as the confirmed tables exist, also after the page was closed in between.
watch(() => test.value?.phase === 'structure' && test.value.generationId === run.generation.value?.id && Boolean(run.database.value), ready => { if (ready) void prepare() })

const dialog = ref<InstanceType<typeof DatabaseDialog> | null>(null)
const showOutcome = async () => {
  const outcome = test.value?.outcome
  if (!outcome) return
  context?.selectElements(outcome.elementIds)
  run.browsing.value = Boolean(run.database.value)
  await nextTick()
  await dialog.value?.refresh()
  dialog.value?.showPlace(outcome)
}
watch(() => test.value?.data, data => { if (data && run.browsing.value) void dialog.value?.refresh() })
watch(() => test.value?.phase, (phase, before) => {
  // The table of the case, but nothing in it that would give the result away.
  if (phase === 'predict' && before === 'preparing' && test.value?.task) {
    dialog.value?.showPlace({ table: test.value.task.table, columns: [], rows: [], elementIds: [] })
  }
})

const expectation = ref<Expectation | null>(null)
const reason = ref('')
const predict = () => act(async () => {
  if (expectation.value) await databaseGenerations.predict(testId.value, { expectation: expectation.value, text: reason.value.trim() })
}, 'Your prediction could not be saved.')
const carryOut = async () => {
  if (await act(() => databaseGenerations.carryOut(testId.value), 'The case could not be carried out.')) await showOutcome()
}
const explanation = ref('')
const explain = () => act(() => databaseGenerations.explain(testId.value, explanation.value.trim()), 'Your explanation could not be saved.')
</script>

<style scoped>
/* The sidebar frame disables selection; texts must stay copyable. */
.user-test { height: 100%; overflow: auto; user-select: text; }
.steps { padding: 0; list-style: none; }
.step { display: flex; gap: 10px; padding-block: 10px; border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.08); }
.step--later { opacity: 0.6; }
.step-icon { flex: none; margin-top: 1px; }
.step-content { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.situation { white-space: pre-line; }
.fields th { width: 40%; font-weight: 500; }
.fields caption { caption-side: top; padding-bottom: 4px; }
.answer { padding-left: 10px; border-left: 3px solid rgba(var(--v-theme-primary), 0.4); white-space: pre-line; }
</style>
