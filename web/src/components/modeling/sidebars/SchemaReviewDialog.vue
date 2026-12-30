<template>
  <!-- Same place and look as the database that is created from it. -->
  <v-dialog v-model="open" :max-width="docked ? undefined : 1400" scrollable persistent :content-class="docked ? 'database-docked' : undefined" :scrim="!docked" :retain-focus="!docked" :no-click-animation="docked" :scroll-strategy="docked ? 'none' : 'block'">
    <v-card :class="docked ? 'fill-height' : 'preview-card'">
      <v-card-title class="d-flex flex-wrap align-center ga-2">
        <span class="text-h6">Tables</span>
        <span class="text-caption text-medium-emphasis">Preview without rows. Select a column to change it.</span>
        <v-spacer />
        <v-btn v-if="openChecks.length" size="small" variant="tonal" color="warning" prepend-icon="mdi-alert-circle-outline" @click="showNextCheck">{{ openChecks.length }} unsure {{ openChecks.length === 1 ? 'type' : 'types' }}</v-btn>
        <span v-if="invalid" class="text-error text-caption" role="alert">Correct the marked tables first.</span>
        <v-btn color="primary" variant="flat" size="small" prepend-icon="mdi-check" :loading="confirming" :disabled="loading || invalid || !tables.length" @click="confirm">Create database</v-btn>
        <v-btn icon="mdi-close" size="small" variant="text" aria-label="Close" @click="open = false" />
      </v-card-title>
      <v-divider />
      <v-card-text class="preview-content pa-0">
        <v-list density="compact" nav class="table-list" aria-label="Tables">
          <v-list-item v-for="table in tables" :key="table.name" :active="table.name === selected?.name" :title="table.newName" prepend-icon="mdi-table" color="primary" @click="select(table)">
            <template v-if="hasError(table) || table.columns.some(column => column.check)" #append>
              <v-icon v-if="hasError(table)" icon="mdi-alert-circle" color="error" size="18" title="Needs a correction" />
              <v-icon v-else icon="mdi-alert-circle-outline" color="warning" size="18" title="Has unsure types" />
            </template>
          </v-list-item>
        </v-list>
        <div class="table-content pa-4">
          <v-progress-linear v-if="loading" indeterminate aria-label="Loading tables" />
          <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mb-3">
            {{ error }}<template v-if="!tables.length" #append><v-btn size="small" variant="text" @click="load">Try again</v-btn></template>
          </v-alert>
          <p v-if="!loading && !error && !tables.length">No table could be derived from this model.</p>
          <section v-if="selected" :key="selected.name" :aria-label="`Columns of ${selected.newName}`">
            <v-text-field v-model="selected.newName" label="Table" density="compact" variant="outlined" class="table-name mb-2" :error-messages="tableNameError(selected)" hide-details="auto" />
            <p v-if="!hasKey(selected)" class="text-error text-caption mb-1" role="alert">Choose at least one key column.</p>
            <v-data-table :headers="headers" :items="[]" density="compact" no-data-text="No rows yet.">
              <template v-for="(column, index) in selected.columns" :key="column.name" #[`header.c${index}`]>
                <v-menu :model-value="editing === column.name" :close-on-content-click="false" @update:model-value="editing = $event ? column.name : ''">
                  <template #activator="{ props: activator }">
                    <button type="button" class="column-header" v-bind="activator" :aria-label="`Change ${column.newName}`" @click="showElement(column)">
                      <DatabaseColumnHeader :name="column.newName" :type="typeText(source(selected, column))" :nullable="column.nullable && !column.key" :primary-key="column.key" :reference="target(selected, column)?.table.newName">
                        <v-icon v-if="columnNameError(selected, column) || detailError(column)" icon="mdi-alert-circle" color="error" size="14" title="Needs a correction" />
                        <v-icon v-else-if="column.check" icon="mdi-alert-circle-outline" color="warning" size="14" title="The suggested type is unsure" />
                        <v-icon v-else icon="mdi-pencil-outline" size="12" class="text-medium-emphasis" />
                      </DatabaseColumnHeader>
                    </button>
                  </template>
                  <v-card min-width="300" class="pa-4 column-form">
                    <v-text-field v-model="column.newName" label="Column" density="compact" variant="outlined" class="mb-3" :error-messages="columnNameError(selected, column)" hide-details="auto" />
                    <template v-if="isEditable(column)">
                      <v-select :model-value="column.type" :items="COLUMN_TYPES" label="Type" density="compact" variant="outlined" class="mb-3" hide-details @update:model-value="setType(column, $event)" />
                      <v-text-field v-if="hasLength(column.type)" :model-value="column.length" :label="column.type === 'char' ? 'Exact length' : 'Max. length'" type="number" min="1" :max="maxLength(column.type)" density="compact" variant="outlined" class="mb-3" hide-details="auto" :error-messages="detailError(column)" @update:model-value="column.length = toNumber($event)" />
                      <div v-else-if="column.type === 'decimal'" class="d-flex ga-2 mb-3">
                        <v-text-field :model-value="column.precision" type="number" min="1" max="38" label="Digits" density="compact" variant="outlined" hide-details="auto" :error-messages="detailError(column)" @update:model-value="column.precision = toNumber($event)" />
                        <v-text-field :model-value="column.scale" type="number" min="0" max="30" label="Decimals" density="compact" variant="outlined" hide-details @update:model-value="column.scale = toNumber($event)" />
                      </div>
                    </template>
                    <v-checkbox v-model="column.key" label="Primary key" density="compact" hide-details />
                    <v-checkbox :model-value="column.key || !column.nullable" :disabled="column.key || column.typeSource === 'technical'" label="Required" density="compact" hide-details @update:model-value="column.nullable = !$event" />
                    <p class="text-caption text-medium-emphasis mt-2">{{ originText(selected, column) }}</p>
                    <v-btn v-if="column.check" block size="small" variant="tonal" color="warning" class="mt-2" prepend-icon="mdi-check" @click="column.check = false">The type is right</v-btn>
                  </v-card>
                </v-menu>
              </template>
              <template #bottom />
            </v-data-table>
          </section>
        </div>
      </v-card-text>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { COLUMN_TYPES, type ColumnDraft, type ColumnType, type DatabaseGeneration, type RelationalSchema, type TableDraft } from '@/services/api/types/databaseGeneration'
import databaseGenerations from '@/services/databaseGenerations'
import { useDatabaseGeneration } from '@/composables/useDatabaseGeneration'
import { apiMessage } from '@/utils/apiMessage'
import { typeText } from '@/utils/columnTypes'
import DatabaseColumnHeader from './DatabaseColumnHeader.vue'

const props = defineProps<{ generationId: string; schema: RelationalSchema }>()
const emit = defineEmits<{ confirmed: [generation: DatabaseGeneration] }>()
const open = defineModel<boolean>({ required: true })

const context = useDatabaseGeneration()
const docked = Boolean(context)
watch(open, isOpen => { if (context) context.docked.value = isOpen }, { immediate: true })
onBeforeUnmount(() => { if (context) context.docked.value = false })

const tables = ref<TableDraft[]>([])
const selectedName = ref('')
const selected = computed(() => tables.value.find(table => table.name === selectedName.value) ?? tables.value[0])
/** Name of the column whose form is open. */
const editing = ref('')
const loading = ref(false)
const confirming = ref(false)
const error = ref('')
const headers = computed(() => selected.value?.columns.map((column, index) => ({ title: column.newName, key: `c${index}`, sortable: false })) ?? [])

const load = async () => {
  loading.value = true
  error.value = ''
  try {
    tables.value = (await databaseGenerations.review(props.generationId)).data.tables
  } catch (cause) {
    error.value = apiMessage(cause, 'The tables could not be loaded.')
  } finally {
    loading.value = false
  }
}
// Changes survive closing the dialog; the parent creates a new dialog for another run.
watch(open, isOpen => { if (isOpen && !tables.value.length && !loading.value) void load() }, { immediate: true })

const select = (table: TableDraft) => {
  editing.value = ''
  selectedName.value = table.name
  context?.selectElements([table.elementId])
}
const showElement = (column: ColumnDraft) => context?.selectElements([column.elementId])
const openChecks = computed(() => tables.value.flatMap(table => table.columns.filter(column => column.check).map(column => ({ table, column }))))
const showNextCheck = async () => {
  const [next] = openChecks.value
  select(next.table)
  showElement(next.column)
  await nextTick()
  editing.value = next.column.name
}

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
    return link ? `Same type as ${link.table.newName}.${link.column.newName}` : 'Reference'
  }
  return { diagram: 'Type stated in the diagram', technical: 'Added as key', suggested: column.check ? 'Suggested type, unsure' : 'Suggested type' }[column.typeSource]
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
const hasError = (table: TableDraft) => Boolean(tableNameError(table)) || !hasKey(table) || table.columns.some(column => columnNameError(table, column) || detailError(column))
const invalid = computed(() => tables.value.some(hasError))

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
    error.value = apiMessage(cause, 'The tables could not be confirmed.')
  } finally {
    confirming.value = false
  }
}
</script>

<style scoped>
.preview-card { height: 90vh; }
.preview-content { display: flex; min-height: 200px; }
.table-list { flex: 0 0 220px; overflow-y: auto; border-right: 1px solid rgba(var(--v-theme-on-surface), 0.12); }
.table-content { flex: 1; min-width: 0; overflow: auto; }
.table-name { max-width: 380px; }
.column-header { display: flex; flex-direction: column; align-items: flex-start; padding: 6px 0; white-space: nowrap; }
.column-form { max-width: 340px; }
@media (max-width: 700px) { .preview-content { flex-direction: column; } .table-list { flex: 0 0 auto; max-height: 130px; border-right: 0; } }
</style>
