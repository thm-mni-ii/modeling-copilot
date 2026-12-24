<template>
  <v-dialog v-model="open" max-width="1150" scrollable persistent>
    <v-card>
      <v-card-title class="d-flex align-center ga-2">
        <span class="text-h6">Review relational schema</span>
        <v-spacer />
        <v-btn icon="mdi-close" size="small" variant="text" aria-label="Close" @click="open = false" />
      </v-card-title>
      <v-card-subtitle class="text-wrap pb-2">Correct names, types and keys. The database is created after you confirm.</v-card-subtitle>
      <v-divider />
      <v-card-text class="review-content">
        <v-progress-linear v-if="loading" indeterminate aria-label="Loading schema" />
        <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mb-3">
          {{ error }}<template v-if="!tables.length" #append><v-btn size="small" variant="text" @click="load">Try again</v-btn></template>
        </v-alert>
        <div v-if="flagged.size" class="d-flex flex-wrap align-center ga-4 mb-2">
          <span role="status">
            <v-icon :icon="openChecks ? 'mdi-alert-circle-outline' : 'mdi-check-circle'" :color="openChecks ? 'warning' : 'success'" size="20" class="mr-1" />
            {{ openChecks ? `${openChecks} of ${flagged.size} unsure types still to check` : 'All unsure types checked' }}
          </span>
          <v-switch v-model="onlyFlagged" label="Show only these columns" density="compact" color="primary" hide-details class="flex-grow-0" />
        </div>
        <p v-if="!loading && !error && !tables.length">No table could be derived from this model.</p>
        <section v-for="table in shownTables" :key="table.name" class="mb-6">
          <v-text-field
            v-model="table.newName" label="Table" density="compact" variant="outlined" class="table-name mb-1"
            :error-messages="tableNameError(table)" :hint="table.label" persistent-hint />
          <v-data-table
            :headers="headers" :items="shownColumns(table)" :items-per-page="-1" item-value="name" density="compact"
            :row-props="rowProps">
            <template #[`item.newName`]="{ item }">
              <v-text-field v-model="item.newName" :aria-label="`Name of ${item.name}`" density="compact" variant="plain" :title="item.label" :error-messages="columnNameError(table, item)" hide-details="auto" />
            </template>
            <template #[`item.type`]="{ item }">
              <v-select
                v-if="isEditable(item)" :model-value="item.type" :items="COLUMN_TYPES" :aria-label="`Type of ${item.name}`"
                density="compact" variant="plain" hide-details @update:model-value="setType(item, $event)" />
              <span v-else class="text-medium-emphasis">{{ typeText(source(table, item)) }}</span>
            </template>
            <template #[`item.details`]="{ item }">
              <div v-if="isEditable(item) && hasLength(item.type)" class="d-flex">
                <v-text-field :model-value="item.length" :label="item.type === 'char' ? 'Exact length' : 'Max. length'" type="number" min="1" :max="maxLength(item.type)" density="compact" variant="plain" hide-details="auto" :error-messages="detailError(item)" @update:model-value="item.length = toNumber($event)" />
              </div>
              <div v-else-if="isEditable(item) && item.type === 'decimal'" class="d-flex ga-2">
                <v-text-field :model-value="item.precision" type="number" min="1" max="38" label="Digits" density="compact" variant="plain" hide-details="auto" :error-messages="detailError(item)" @update:model-value="item.precision = toNumber($event)" />
                <v-text-field :model-value="item.scale" type="number" min="0" max="30" label="Decimals" density="compact" variant="plain" hide-details @update:model-value="item.scale = toNumber($event)" />
              </div>
            </template>
            <template #[`item.nullable`]="{ item }">
              <v-checkbox-btn :model-value="item.key || !item.nullable" :disabled="item.key || item.typeSource === 'technical'" :aria-label="`${item.name} is required`" @update:model-value="item.nullable = !$event" />
            </template>
            <template #[`item.key`]="{ item }">
              <v-checkbox-btn v-model="item.key" :aria-label="`${item.name} is part of the primary key`" />
            </template>
            <template #[`item.origin`]="{ item }">
              <v-btn v-if="item.check" size="small" variant="tonal" color="warning" prepend-icon="mdi-alert-circle-outline" title="The suggestion is unsure. Mark it as checked." @click="item.check = false">Please check</v-btn>
              <span v-else class="text-caption text-medium-emphasis">
                <v-icon v-if="flagged.has(item)" icon="mdi-check" color="success" size="16" />
                {{ originText(table, item) }}
              </span>
            </template>
            <template #bottom />
          </v-data-table>
          <p v-if="!hasKey(table)" class="text-error text-caption mt-1" role="alert">Choose at least one key column.</p>
        </section>
      </v-card-text>
      <v-divider />
      <v-card-actions>
        <span v-if="invalid" class="text-error text-caption ml-2">Correct the marked fields first.</span>
        <v-spacer />
        <v-btn variant="text" @click="open = false">Later</v-btn>
        <v-btn color="primary" variant="flat" :loading="confirming" :disabled="loading || invalid || !tables.length" @click="confirm">Confirm and create database</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { COLUMN_TYPES, type ColumnDraft, type ColumnType, type DatabaseGeneration, type RelationalSchema, type TableDraft } from '@/services/api/types/databaseGeneration'
import databaseGenerations from '@/services/databaseGenerations'
import { typeText } from '@/utils/columnTypes'

const props = defineProps<{ generationId: string; schema: RelationalSchema }>()
const emit = defineEmits<{ confirmed: [generation: DatabaseGeneration] }>()
const open = defineModel<boolean>({ required: true })

const headers = [
  { title: 'Column', key: 'newName', sortable: false, width: '24%' },
  { title: 'Type', key: 'type', sortable: false, width: '15%' },
  { title: 'Details', key: 'details', sortable: false, width: '21%' },
  { title: 'Required', key: 'nullable', sortable: false, width: '8%' },
  { title: 'Key', key: 'key', sortable: false, width: '7%' },
  { title: 'Type from', key: 'origin', sortable: false, width: '25%' }
]

const tables = ref<TableDraft[]>([])
/** Columns that were unsure when the dialog loaded; they stay visible after they are checked. */
const flagged = ref(new Set<ColumnDraft>())
const onlyFlagged = ref(false)
const loading = ref(false)
const confirming = ref(false)
const error = ref('')

const messageOf = (cause: unknown) => (cause as { response?: { data?: { message?: string } } }).response?.data?.message

const load = async () => {
  loading.value = true
  error.value = ''
  try {
    tables.value = (await databaseGenerations.review(props.generationId)).data.tables
    flagged.value = new Set(tables.value.flatMap(table => table.columns.filter(column => column.check)))
    onlyFlagged.value = false
  } catch (cause) {
    error.value = messageOf(cause) ?? 'The schema could not be loaded.'
  } finally {
    loading.value = false
  }
}
// Changes survive closing the dialog; the parent creates a new dialog for another run.
watch(open, isOpen => { if (isOpen && !tables.value.length && !loading.value) void load() }, { immediate: true })

const openChecks = computed(() => [...flagged.value].filter(column => column.check).length)
const shownColumns = (table: TableDraft) => onlyFlagged.value ? table.columns.filter(column => flagged.value.has(column)) : table.columns
const shownTables = computed(() => tables.value.filter(table => shownColumns(table).length || !onlyFlagged.value))

const rowProps = ({ item }: { item: ColumnDraft }) => ({ class: { 'row-check': item.check } })
const isEditable = (column: ColumnDraft) => column.typeSource === 'diagram' || column.typeSource === 'suggested'
const hasLength = (type: ColumnType) => type === 'varchar' || type === 'char'
const maxLength = (type: ColumnType) => type === 'char' ? 255 : 10_000
const setType = (column: ColumnDraft, type: ColumnType) => {
  Object.assign(column, { type, length: type === 'varchar' ? 255 : type === 'char' ? 1 : null, precision: type === 'decimal' ? 10 : null, scale: type === 'decimal' ? 2 : null, check: false })
}
const toNumber = (value: string) => value === '' ? null : Number(value)

/** The column that a foreign key column refers to, followed across tables; it determines the type. */
const target = (table: TableDraft, column: ColumnDraft) => {
  const link = props.schema.tables.find(item => item.name === table.name)?.foreignKeys.find(key => key.columns.includes(column.name))
  const targetTable = tables.value.find(item => item.name === link?.references.table)
  const targetColumn = targetTable?.columns.find(item => item.name === link?.references.columns[link.columns.indexOf(column.name)])
  return targetTable && targetColumn ? { table: targetTable, column: targetColumn } : null
}
const source = (table: TableDraft, column: ColumnDraft): ColumnDraft => {
  let current = { table, column }
  for (let step = 0; step < tables.value.length && current.column.typeSource === 'reference'; step++) {
    const next = target(current.table, current.column)
    if (!next) break
    current = next
  }
  return current.column
}
const originText = (table: TableDraft, column: ColumnDraft) => {
  if (column.typeSource === 'reference') {
    const link = target(table, column)
    return link ? `Same as ${link.table.newName}.${link.column.newName}` : 'Reference'
  }
  return { diagram: 'Stated in the diagram', technical: 'Added as key', suggested: 'Suggested' }[column.typeSource]
}

// The service checks the same rules again before it writes SQL (relational-schema/src/review.py).
const nameError = (name: string, others: string[]) => {
  if (!/^[\p{L}\p{N}_]+$/u.test(name)) return 'Use letters, digits and underscores.'
  if (new TextEncoder().encode(name).length > 63) return 'This name is too long.'
  return others.filter(other => other.toLowerCase() === name.toLowerCase()).length > 1 ? 'This name is used twice.' : ''
}
const tableNameError = (table: TableDraft) => nameError(table.newName, tables.value.map(item => item.newName))
const columnNameError = (table: TableDraft, column: ColumnDraft) => nameError(column.newName, table.columns.map(item => item.newName))
const inRange = (value: number | null, low: number, high: number) => value !== null && Number.isInteger(value) && value >= low && value <= high
const detailError = (column: ColumnDraft) => {
  if (!isEditable(column)) return ''
  if (hasLength(column.type) && !inRange(column.length, 1, maxLength(column.type))) return `1 to ${maxLength(column.type)}`
  if (column.type === 'decimal' && !inRange(column.precision, 1, 38)) return '1 to 38 digits'
  if (column.type === 'decimal' && !inRange(column.scale, 0, Math.min(30, column.precision ?? 0))) return 'Fewer decimals than digits'
  return ''
}
const hasKey = (table: TableDraft) => table.columns.some(column => column.key)
const invalid = computed(() => tables.value.some(table => tableNameError(table) || !hasKey(table)
  || table.columns.some(column => columnNameError(table, column) || detailError(column))))

const confirm = async () => {
  confirming.value = true
  error.value = ''
  try {
    const { data } = await databaseGenerations.confirm(props.generationId, tables.value.map(({ name, newName, columns }) => ({
      name, newName, columns: columns.map(({ name, newName, type, length, precision, scale, nullable, key, check }) => ({ name, newName, type, length, precision, scale, nullable, key, check }))
    })))
    open.value = false
    emit('confirmed', data)
  } catch (cause) {
    error.value = messageOf(cause) ?? 'The schema could not be confirmed.'
  } finally {
    confirming.value = false
  }
}
</script>

<style scoped>
.review-content { max-height: 70vh; }
.table-name { max-width: 380px; }
:deep(.row-check) { background: rgba(var(--v-theme-warning), 0.08); }
</style>
