<template>
  <!-- Docked, it leaves the diagram above usable, so that a selection on one side shows on the other. -->
  <v-dialog v-model="open" :max-width="docked ? undefined : 1400" scrollable persistent :content-class="docked ? 'database-docked' : undefined" :scrim="!docked" :retain-focus="!docked" :no-click-animation="docked" :scroll-strategy="docked ? 'none' : 'block'">
    <v-card :class="docked ? 'fill-height' : 'database-card'">
      <v-card-title class="d-flex flex-wrap align-center ga-2">
        <span class="text-h6">Database</span>
        <span class="text-caption text-medium-emphasis">deleted on {{ new Date(expiresAt).toLocaleDateString() }}</span>
        <v-spacer />
        <v-btn v-if="!guided" size="small" :variant="checking ? 'flat' : 'tonal'" :color="checking ? 'primary' : undefined" prepend-icon="mdi-clipboard-search-outline" :aria-pressed="checking" @click="checking = !checking">Design check</v-btn>
        <DatabaseTestData v-if="!guided" :generation-id="generationId" :suggestions="situations" @finished="dataGenerated" />
        <v-btn v-if="docked" size="small" :variant="consoleOpen ? 'flat' : 'tonal'" :color="consoleOpen ? 'primary' : undefined" prepend-icon="mdi-console" :aria-pressed="consoleOpen" @click="consoleOpen = !consoleOpen">SQL</v-btn>
        <v-btn v-if="!guided && !resetting" size="small" variant="text" prepend-icon="mdi-restore" @click="resetting = true">Reset</v-btn>
        <template v-else-if="!guided">
          <span class="text-body-2">Delete all rows and restore the tables from the model?</span>
          <v-btn size="small" color="error" variant="flat" :loading="building" @click="reset">Reset database</v-btn>
          <v-btn size="small" variant="text" @click="resetting = false">Cancel</v-btn>
        </template>
        <v-btn v-if="context" :icon="docked ? 'mdi-arrow-expand' : 'mdi-dock-bottom'" size="small" variant="text" :aria-label="docked ? 'Show in a large window' : 'Show below the diagram'" :title="docked ? 'Show in a large window' : 'Show below the diagram'" @click="besideDiagram = !besideDiagram" />
        <v-btn icon="mdi-close" size="small" variant="text" aria-label="Close" @click="open = false" />
      </v-card-title>
      <v-divider />
      <v-card-text v-show="!docked || !consoleOpen" class="database-content pa-0">
        <v-list density="compact" nav class="table-list" aria-label="Tables">
          <v-list-item v-for="table in tables ?? []" :key="table.name" :active="table.name === selected?.name" :title="table.name" :prepend-icon="table.view ? 'mdi-table-eye' : 'mdi-table'" color="primary" @click="select({ table: table.name, columns: [], rows: [] })" />
        </v-list>
        <div class="table-content pa-4">
          <DatabaseTableEditor v-if="selected" ref="editor" :generation-id="generationId" :table="selected" :highlight="selection?.table === selected.name ? selection : null" @changed="loadLog" @altered="altered" @select="(columns, row) => select({ table: selected!.name, columns, rows: row ? [row] : [] })" />
          <p v-else-if="tables">This database has no tables.</p>
        </div>
        <DatabaseDesignCheck v-if="checking" class="design-check pa-4" :generation-id="generationId" :shown="shownCheck" @checked="loadChecks" @select="selectFinding" />
      </v-card-text>
      <v-divider />
      <div v-show="!docked || consoleOpen" class="pa-4 console" :class="{ 'console--alone': docked }">
        <section aria-label="SQL" class="statement">
          <div class="d-flex align-start ga-2">
            <v-textarea
              v-model="statement" label="SQL statement" rows="2" auto-grow max-rows="6" density="compact" variant="outlined" class="statement-input" spellcheck="false"
              hint="One statement at a time. Ctrl+Enter runs it, Ctrl+↑ and Ctrl+↓ bring back earlier ones." persistent-hint
              @keydown.ctrl.up.prevent="recall(-1)" @keydown.ctrl.down.prevent="recall(1)" @keydown.ctrl.enter.prevent="run(statement)" @keydown.meta.enter.prevent="run(statement)" />
            <v-btn color="primary" prepend-icon="mdi-play" :loading="executing" :disabled="!statement.trim()" @click="run(statement)">Run</v-btn>
          </div>
          <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mt-2">{{ error }}</v-alert>
          <template v-else-if="answer">
            <p class="text-caption text-medium-emphasis mt-2" role="status">{{ answerText }}</p>
            <v-data-table v-if="answer.rows.length" :headers="answerHeaders" :items="answer.rows" density="compact" class="answer" />
          </template>
        </section>
        <DatabaseLog :entries="log" :busy="executing" @use="statement = $event" @repeat="run($event, 'log')" />
      </div>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useDatabaseGeneration } from '@/composables/useDatabaseGeneration'
import type { DatabaseLogEntry, DatabaseResult, DatabaseTable, DesignCheck, RelationalTable } from '@/services/api/types/databaseGeneration'
import databaseGenerations from '@/services/databaseGenerations'
import { elementsOf, tableOf, type TableSelection } from '@/utils/schemaLinks'
import DatabaseDesignCheck, { type DesignPlace } from './DatabaseDesignCheck.vue'
import DatabaseLog from './DatabaseLog.vue'
import DatabaseTableEditor from './DatabaseTableEditor.vue'
import DatabaseTestData from './DatabaseTestData.vue'

/** `guided` leaves out what gives the weaknesses away. */
const props = defineProps<{ generationId: string; expiresAt: string; schema: RelationalTable[]; guided?: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const open = defineModel<boolean>({ required: true })

const editor = ref<InstanceType<typeof DatabaseTableEditor> | null>(null)
const selectedName = ref('')
const tables = ref<DatabaseTable[] | null>(null)
const selected = computed(() => tables.value?.find(table => table.name === selectedName.value) ?? tables.value?.[0])
const messageOf = (cause: unknown) => (cause as { response?: { data?: { message?: string } } }).response?.data?.message ?? 'The database could not be reached.'

const context = useDatabaseGeneration()
const besideDiagram = ref(true)
const consoleOpen = ref(false)
const docked = computed(() => Boolean(context && besideDiagram.value))
watch([open, docked], () => { if (context) context.docked.value = open.value && docked.value }, { immediate: true })
onBeforeUnmount(() => { if (context) context.docked.value = false })

const selection = ref<TableSelection | null>(null)
const show = (target: TableSelection) => {
  selection.value = target
  selectedName.value = target.table
  consoleOpen.value = false
}
const select = (target: TableSelection) => {
  show(target)
  context?.selectElements(elementsOf(props.schema, target.table, target.columns))
}
watch(() => context?.selectedElementIds.value, ids => {
  const target = ids && tableOf(props.schema, ids)
  if (target) show(target)
})

const checking = ref(false)
const checks = ref<DesignCheck[]>([])
// The newest one. The check with data repeats the suspicions of the structure and says what became of them.
const shownCheck = computed(() => [...checks.value].sort((a, b) => b.startedAt.localeCompare(a.startedAt))[0] ?? null)
const situations = computed(() => shownCheck.value?.findings.filter(finding => finding.status !== 'confirmed').map(finding => finding.situation) ?? [])
const loadChecks = async () => {
  if (props.guided) return
  try {
    checks.value = (await databaseGenerations.designChecks(props.generationId)).data
  } catch (cause) {
    error.value = messageOf(cause)
  }
}
const selectFinding = ({ elementIds, ...place }: DesignPlace) => {
  show({ ...place, rowsFirst: true })
  context?.selectElements(elementIds)
}

const loadTables = async () => {
  try {
    tables.value = (await databaseGenerations.tables(props.generationId)).data
  } catch (cause) {
    error.value = messageOf(cause)
  }
}

const log = ref<DatabaseLogEntry[]>([])
const loadLog = async () => {
  try {
    log.value = (await databaseGenerations.log(props.generationId)).data
  } catch { /* The next action loads it again. */ }
}
const refresh = async () => {
  await Promise.all([loadTables(), loadLog()])
  void editor.value?.reload()
}
// A new key makes the earlier check outdated.
defineExpose({ refresh, showPlace: selectFinding })
const altered = () => Promise.all([refresh(), loadChecks()])
const dataGenerated = async () => {
  await refresh()
  emit('changed')
}

const statement = ref('')
const history = computed(() => log.value.filter(entry => entry.source === 'sql').map(entry => entry.sql).filter((sql, index, all) => sql !== all[index - 1]))
let recalled = 0
watch(() => history.value.length, length => { recalled = length })
const recall = (step: number) => {
  recalled = Math.min(Math.max(recalled + step, 0), history.value.length)
  statement.value = history.value[recalled] ?? ''
}
const executing = ref(false)
const error = ref('')
const answer = ref<DatabaseResult | null>(null)
const answerHeaders = computed(() => answer.value?.columns.map((title, index) => ({ title, key: `c${index}`, value: (row: Record<number, string | null>) => row[index] ?? 'NULL' })) ?? [])
const answerText = computed(() => {
  const { rows = [], rowCount = null, truncated = false, command = null } = answer.value ?? {}
  return command ? `${command} done` : rowCount !== null ? `${rowCount} rows changed` : truncated ? `First ${rows.length} rows` : `${rows.length} rows`
})
const run = async (sql: string, source: 'sql' | 'log' = 'sql') => {
  if (executing.value || !sql.trim()) return
  executing.value = true
  error.value = ''
  answer.value = null
  try {
    answer.value = (await databaseGenerations.query(props.generationId, sql, source)).data
    await refresh()
  } catch (cause) {
    error.value = messageOf(cause)
    void loadLog()
  } finally {
    executing.value = false
  }
}

watch(open, isOpen => { if (isOpen) void Promise.all([loadTables(), loadLog(), loadChecks()]) }, { immediate: true })

const resetting = ref(false)
const building = ref(false)
const reset = async () => {
  building.value = true
  error.value = ''
  answer.value = null
  try {
    await databaseGenerations.createDatabase(props.generationId)
    resetting.value = false
    await Promise.all([refresh(), loadChecks()])
    emit('changed')
  } catch (cause) {
    error.value = messageOf(cause)
  } finally {
    building.value = false
  }
}
</script>

<style scoped>
.database-card { height: 90vh; }
.database-content { display: flex; min-height: 200px; }
.table-list { flex: 0 0 220px; overflow-y: auto; border-right: 1px solid rgba(var(--v-theme-on-surface), 0.12); }
.table-content { flex: 1; min-width: 0; overflow: auto; }
.design-check { flex: 0 0 360px; overflow-y: auto; border-left: 1px solid rgba(var(--v-theme-on-surface), 0.12); }
.console { display: flex; flex-direction: column; gap: 8px; flex: 0 0 auto; max-height: 65%; }
.console--alone { flex: 1 1 auto; min-height: 0; max-height: none; }
/* A long result scrolls here, so that the log below stays visible. */
.statement { flex: 0 1 auto; min-height: 110px; overflow: auto; }
.statement-input :deep(textarea) { font-family: monospace; }
@media (max-width: 700px) { .database-content { flex-direction: column; } .table-list { flex: 0 0 auto; max-height: 130px; border-right: 0; } .design-check { flex: 0 0 auto; border-left: 0; } }
</style>

<!-- The content of a dialog is outside of the scope of this component. -->
<style>
.v-dialog > .v-overlay__content.database-docked { bottom: 0; width: 100%; max-width: 100%; height: var(--database-dock-height); max-height: var(--database-dock-height); margin: 0; }
:root { --database-dock-height: 48dvh; }
</style>
