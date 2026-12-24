<template>
  <section ref="root" :aria-label="`Rows of ${table.name}`">
    <div class="d-flex flex-wrap align-center ga-2 mb-2">
      <h3 class="text-subtitle-1">{{ table.name }}</h3>
      <span v-if="result" class="text-caption text-medium-emphasis">{{ result.truncated ? `first ${result.rows.length} of ${result.rowCount} rows` : `${result.rowCount} rows` }}</span>
      <span v-if="table.view" class="text-caption text-medium-emphasis">View, read only</span>
      <span v-else-if="!editable" class="text-caption text-medium-emphasis">Without a primary key, rows can only be changed with SQL.</span>
      <v-spacer />
      <span class="text-caption" role="status">{{ done }}</span>
      <v-btn v-if="deleted" size="small" variant="text" prepend-icon="mdi-undo" @click="restore">Undo</v-btn>
      <v-btn v-if="!table.view" size="small" variant="tonal" prepend-icon="mdi-table-cog" @click="altering = true">Alter table</v-btn>
    </div>
    <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mb-2" closable @click:close="error = ''">{{ error }}</v-alert>
    <v-data-table v-model:page="page" :headers="headers" :items="items" :loading="loading" item-value="id" density="compact" no-data-text="No rows yet." :row-props="rowProps">
      <template v-for="(column, index) in table.columns" :key="column.name" #[`header.c${index}`]="{ column: header, toggleSort, isSorted, getSortIcon }">
        <button type="button" class="column-header" @click="toggleSort(header); emit('select', [column.name])">
          <span><v-icon v-if="table.primaryKey.includes(column.name)" icon="mdi-key-variant" size="14" title="Primary key" /> {{ column.name }}{{ column.nullable ? '' : ' *' }} <v-icon v-if="isSorted(header)" :icon="getSortIcon(header)" size="14" /></span>
          <span class="text-caption text-medium-emphasis">{{ typeText(column) }}{{ referenceText(column) }}</span>
        </button>
      </template>
      <template v-for="(column, index) in table.columns" :key="column.name" #[`item.c${index}`]="{ item }">
        <DatabaseValueField
          v-if="draft?.id === item.id" v-model="draft.values[index]" :column="column" :suggestions="suggestionsFor(column)"
          @focus="loadSuggestions(column)" @pick="fill(draft.values, $event)" @save="save" />
        <span v-else-if="item.values[index] === null" class="text-disabled">NULL</span>
        <span v-else class="cell">{{ column.type === 'boolean' ? item.values[index] === 't' : item.values[index] }}</span>
      </template>
      <template #[`item.actions`]="{ item }">
        <div v-if="editable" class="text-no-wrap text-right">
          <template v-if="draft?.id === item.id">
            <v-btn size="small" variant="text" color="primary" :loading="saving" @click="save">Save</v-btn>
            <v-btn size="small" variant="text" @click="draft = null">Cancel</v-btn>
          </template>
          <template v-else>
            <v-btn icon="mdi-pencil-outline" size="small" variant="text" aria-label="Edit row" title="Edit (or double-click the row)" @click="edit(item)" />
            <v-btn icon="mdi-delete-outline" size="small" variant="text" aria-label="Delete row" :disabled="saving" @click="remove(item)" />
          </template>
        </div>
      </template>
      <!-- Always the last line of the page, whichever page is open. -->
      <template v-if="!table.view" #[`body.append`]>
        <tr class="row-new">
          <td v-for="(column, index) in table.columns" :key="column.name">
            <DatabaseValueField
              v-model="fresh[index]" :column="column" :suggestions="suggestionsFor(column)"
              @focus="loadSuggestions(column)" @pick="fill(fresh, $event)" @save="insert" />
          </td>
          <td class="text-right"><v-btn size="small" color="primary" variant="tonal" :loading="saving" @click="insert">Insert</v-btn></td>
        </tr>
      </template>
    </v-data-table>
    <DatabaseAlterDialog v-if="!table.view" v-model="altering" :generation-id="generationId" :table="table" @altered="emit('altered')" @failed="emit('changed')" />
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { DatabaseColumn, DatabaseResult, DatabaseTable } from '@/services/api/types/databaseGeneration'
import databaseGenerations from '@/services/databaseGenerations'
import { typeText } from '@/utils/columnTypes'
import type { TableSelection } from '@/utils/schemaLinks'
import DatabaseAlterDialog from './DatabaseAlterDialog.vue'
import DatabaseValueField, { type Suggestion } from './DatabaseValueField.vue'

type Values = (string | null)[]
interface Row { id: string; values: Values }

const props = defineProps<{ generationId: string; table: DatabaseTable; highlight?: TableSelection | null }>()
/** `changed` after every attempt to change rows, `altered` when the columns are different now. */
const emit = defineEmits<{ changed: []; altered: []; select: [columns: string[], row?: Record<string, string | null>] }>()

const root = ref<HTMLElement | null>(null)
const result = ref<DatabaseResult | null>(null)
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const done = ref('')
const altering = ref(false)
const deleted = ref<Values | null>(null)
/** The row being changed. */
const draft = ref<{ id: string; key: Record<string, string | null>; before: Values; values: Values } | null>(null)
/** The empty last line. */
const fresh = ref<Values>([])

const editable = computed(() => !props.table.view && props.table.primaryKey.length > 0)
const position = (name: string) => props.table.columns.findIndex(column => column.name === name)
const keyOf = (values: Values) => Object.fromEntries(props.table.primaryKey.map(name => [name, values[position(name)]]))
// The key identifies a row, so that a change survives reloading.
const rows = computed<Row[]>(() => (result.value?.rows ?? []).map((values, index) => ({ id: editable.value ? JSON.stringify(keyOf(values)) : String(index), values })))
const marked = computed(() => new Set(editable.value ? props.highlight?.rows.map(row => JSON.stringify(Object.fromEntries(props.table.primaryKey.map(name => [name, row[name]])))) : []))
const items = computed(() => props.highlight?.rowsFirst ? [...rows.value.filter(row => marked.value.has(row.id)), ...rows.value.filter(row => !marked.value.has(row.id))] : rows.value)
const page = ref(1)
watch(() => props.highlight, highlight => { if (highlight?.rowsFirst) page.value = 1 })
const markedColumn = (column: DatabaseColumn) => props.highlight?.columns.includes(column.name) ? 'marked-column' : undefined
const rowOf = (values: Values) => Object.fromEntries(props.table.columns.map((column, index) => [column.name, values[index]]))
const headers = computed(() => [
  ...props.table.columns.map((column, index) => ({ title: column.name, key: `c${index}`, value: (item: Record<string, any>) => (item as Row).values[index],
    headerProps: { class: markedColumn(column) },
    cellProps: ({ item }: { item: Row }) => ({ class: [markedColumn(column), marked.value.has(item.id) && props.highlight?.violating?.includes(column.name) && 'violating-cell'], onClick: () => emit('select', [column.name], rowOf(item.values)) })
  })),
  { title: '', key: 'actions', sortable: false, width: 150 }
])
const referenceOf = (column: DatabaseColumn) => props.table.foreignKeys.find(key => key.columns.includes(column.name))
const referenceText = (column: DatabaseColumn) => {
  const link = referenceOf(column)
  return link ? ` → ${link.references.table}` : ''
}
const messageOf = (cause: unknown) => (cause as { response?: { data?: { message?: string } } }).response?.data?.message ?? 'The database could not be reached.'

const suggestions = ref<Record<string, DatabaseResult>>({})
const loadSuggestions = async (column: DatabaseColumn) => {
  const name = referenceOf(column)?.references.table
  if (!name || suggestions.value[name]) return
  try {
    suggestions.value[name] = (await databaseGenerations.rows(props.generationId, name)).data
  } catch { /* Without suggestions the value can still be entered. */ }
}
const suggestionsFor = (column: DatabaseColumn): Suggestion[] | null | undefined => {
  const link = referenceOf(column)
  const found = link && suggestions.value[link.references.table]
  if (!link) return undefined
  if (!found) return null
  const targets = link.references.columns.map(name => found.columns.indexOf(name))
  const own = targets[link.columns.indexOf(column.name)]
  return found.rows.filter(row => row[own] !== null).map(row => ({
    value: row[own] ?? '',
    // The other values of the row tell apart what a bare number does not.
    details: row.flatMap((value, index) => index === own || value === null ? [] : [value]).slice(0, 3).join(' · '),
    fill: Object.fromEntries(link.columns.map((name, index) => [name, row[targets[index]] ?? '']))
  }))
}
const fill = (values: Values, picked: Record<string, string>) => {
  for (const [name, value] of Object.entries(picked)) values[position(name)] = value
}

let request = 0
const load = async () => {
  const current = ++request
  loading.value = true
  suggestions.value = {}
  try {
    const { data } = await databaseGenerations.rows(props.generationId, props.table.name)
    if (current === request) result.value = data
  } catch (cause) {
    if (current === request) error.value = messageOf(cause)
  } finally {
    if (current === request) loading.value = false
  }
}
const clear = () => { fresh.value = props.table.columns.map(() => null) }
// Changed columns make entered values meaningless; a mere refresh keeps them.
watch(() => JSON.stringify([props.generationId, props.table]), () => {
  draft.value = null
  result.value = null
  deleted.value = null
  error.value = ''
  done.value = ''
  clear()
  void load()
}, { immediate: true })
defineExpose({ reload: load })

const edit = (row: Row) => {
  if (!editable.value || draft.value?.id === row.id) return
  error.value = ''
  draft.value = { id: row.id, key: keyOf(row.values), before: [...row.values], values: [...row.values] }
}
const rowProps = ({ item }: { item: Row }) => ({ class: marked.value.has(item.id) ? 'marked-row' : undefined, onDblclick: () => edit(item) })

const change = async (action: () => Promise<unknown>, message: string) => {
  if (saving.value) return false
  // The browser reports a half-entered date as empty, which would silently become NULL.
  if ([...root.value?.querySelectorAll('input') ?? []].some(input => input.validity.badInput)) {
    error.value = 'A date or time is incomplete.'
    return false
  }
  saving.value = true
  error.value = ''
  done.value = ''
  deleted.value = null
  try {
    await action()
    done.value = message
    await load()
    return true
  } catch (cause) {
    error.value = messageOf(cause)
    return false
  } finally {
    saving.value = false
    emit('changed')
  }
}
/** Only entered or changed values are sent, so the database reports whatever is missing. */
const changed = (values: Values, before: Values = []) => Object.fromEntries(props.table.columns.flatMap((column, index) => values[index] === (before[index] ?? null) ? [] : [[column.name, values[index]]]))

const insert = async () => {
  if (!await change(() => databaseGenerations.insertRow(props.generationId, props.table.name, changed(fresh.value)), 'Row inserted')) return
  clear()
  await nextTick()
  root.value?.querySelector<HTMLInputElement>('.row-new input')?.focus()
}
const save = async () => {
  const row = draft.value
  if (row && await change(() => databaseGenerations.updateRow(props.generationId, props.table.name, row.key, changed(row.values, row.before)), 'Row saved')) draft.value = null
}
const remove = async (row: Row) => {
  if (await change(() => databaseGenerations.deleteRow(props.generationId, props.table.name, keyOf(row.values)), 'Row deleted')) deleted.value = row.values
}
const restore = () => {
  const values = deleted.value
  if (values) void change(() => databaseGenerations.insertRow(props.generationId, props.table.name, Object.fromEntries(props.table.columns.map((column, index) => [column.name, values[index]]))), 'Row restored')
}
</script>

<style scoped>
.column-header { display: flex; flex-direction: column; align-items: flex-start; padding: 6px 0; white-space: nowrap; }
.cell { overflow-wrap: anywhere; }
/* Insert, Edit and Delete stay in view when a wide table scrolls. */
:deep(th:last-child), :deep(td:last-child) { position: sticky; right: 0; background: rgb(var(--v-theme-surface)); }
/* Columns by color, rows by an edge as well, so that both stay recognizable where they cross. */
:deep(.marked-column) { background: rgba(var(--v-theme-primary), 0.1) !important; }
:deep(.marked-row > td) { background: rgba(var(--v-theme-primary), 0.16); }
:deep(.marked-row > td:first-child) { box-shadow: inset 3px 0 rgb(var(--v-theme-primary)); }
/* Bold and underlined as well, so that color is not the only sign. */
:deep(.marked-row > .violating-cell) { background: rgba(var(--v-theme-warning), 0.28) !important; font-weight: 700; text-decoration: underline; }
.row-new { background: rgba(var(--v-theme-primary), 0.06); }
</style>
