<template>
  <v-dialog v-model="open" max-width="700" scrollable persistent>
    <v-card>
      <v-card-title>Alter table {{ table.name }}</v-card-title>
      <v-card-subtitle class="text-wrap pb-2">Change types and the primary key. Existing values are converted. Other changes are possible with ALTER TABLE in the SQL field.</v-card-subtitle>
      <v-divider />
      <v-card-text>
        <v-table density="compact">
          <thead><tr><th scope="col">Column</th><th scope="col">Primary key</th><th scope="col">Now</th><th scope="col">New type</th><th scope="col">Details</th></tr></thead>
          <tbody>
            <tr v-for="(column, index) in columns" :key="column.name">
              <td>{{ column.name }}</td>
              <td><v-checkbox-btn v-model="key" :value="column.name" density="compact" :aria-label="`${column.name} belongs to the primary key`" /></td>
              <td class="text-medium-emphasis">{{ typeText(table.columns[index]) }}</td>
              <td><v-select :model-value="column.type" :items="typesFor(table.columns[index])" :aria-label="`New type of ${column.name}`" density="compact" variant="plain" hide-details class="type-field" @update:model-value="setType(column, $event)" /></td>
              <td>
                <v-text-field v-if="column.type === 'varchar' || column.type === 'char'" :model-value="column.length" type="number" :label="column.type === 'char' ? 'Exact length' : 'Max. length'" density="compact" variant="plain" hide-details @update:model-value="column.length = toNumber($event)" />
                <div v-else-if="column.type === 'decimal'" class="d-flex ga-2">
                  <v-text-field :model-value="column.precision" type="number" label="Digits" density="compact" variant="plain" hide-details @update:model-value="column.precision = toNumber($event)" />
                  <v-text-field :model-value="column.scale" type="number" label="Decimals" density="compact" variant="plain" hide-details @update:model-value="column.scale = toNumber($event)" />
                </div>
              </td>
            </tr>
          </tbody>
        </v-table>
      </v-card-text>
      <v-alert v-if="keyMissing" type="warning" variant="tonal" density="compact" class="mx-4 mb-2 flex-grow-0">Choose at least one column for the primary key.</v-alert>
      <v-alert v-else-if="keyChanged" type="info" variant="tonal" density="compact" class="mx-4 mb-2 flex-grow-0">This changes only the database. A reset or a new run brings back the key from the diagram, so change it there as well to keep it. All columns of the key are required and stay required if you remove them later.</v-alert>
      <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mx-4 mb-2 flex-grow-0">{{ error }}</v-alert>
      <v-alert v-if="warning" type="warning" variant="tonal" density="compact" class="mx-4 mb-2 flex-grow-0">{{ warning }}</v-alert>
      <v-divider />
      <v-card-actions>
        <v-spacer />
        <v-btn variant="text" @click="open = false">Cancel</v-btn>
        <v-btn v-if="warning" color="error" variant="flat" :loading="saving" :disabled="keyMissing" @click="save(true)">Change anyway</v-btn>
        <v-btn v-else color="primary" variant="flat" :loading="saving" :disabled="keyMissing || !(changed.length || keyChanged)" @click="save(false)">Alter table</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { COLUMN_TYPES, type DatabaseColumn, type DatabaseColumnType, type DatabaseTable } from '@/services/api/types/databaseGeneration'
import databaseGenerations from '@/services/databaseGenerations'
import { typeText } from '@/utils/columnTypes'

const props = defineProps<{ generationId: string; table: DatabaseTable }>()
const emit = defineEmits<{ altered: []; failed: [] }>()
const open = defineModel<boolean>({ required: true })

const pickType = ({ name, type, length, precision, scale }: DatabaseColumn): DatabaseColumnType => ({ name, type, length, precision, scale })
const columns = ref<DatabaseColumnType[]>([])
const key = ref<string[]>([])
const saving = ref(false)
const error = ref('')
const warning = ref('')
watch(open, isOpen => {
  if (!isOpen) return
  columns.value = props.table.columns.map(pickType)
  key.value = [...props.table.primaryKey]
  error.value = ''
}, { immediate: true })
// A warning only holds for exactly the change it was given for.
watch([columns, key], () => { warning.value = '' }, { deep: true })

const changed = computed(() => columns.value.filter((column, index) => typeText(column) !== typeText(props.table.columns[index])))
const keyChanged = computed(() => key.value.length !== props.table.primaryKey.length || key.value.some(name => !props.table.primaryKey.includes(name)))
const keyMissing = computed(() => props.table.primaryKey.length > 0 && !key.value.length)
/** An own type of PostgreSQL can be kept or replaced, but not chosen here. */
const typesFor = (column: DatabaseColumn): string[] => (COLUMN_TYPES as readonly string[]).includes(column.type) ? [...COLUMN_TYPES] : [column.type, ...COLUMN_TYPES]
const setType = (column: DatabaseColumnType, type: string) => {
  Object.assign(column, { type, length: type === 'varchar' ? 255 : type === 'char' ? 1 : null, precision: type === 'decimal' ? 10 : null, scale: type === 'decimal' ? 2 : null })
}
const toNumber = (value: string) => value === '' ? null : Math.trunc(Number(value))

const save = async (allowLoss: boolean) => {
  saving.value = true
  error.value = ''
  try {
    await databaseGenerations.alterTable(props.generationId, props.table.name, changed.value, keyChanged.value ? props.table.columns.map(column => column.name).filter(name => key.value.includes(name)) : null, allowLoss)
    open.value = false
    emit('altered')
  } catch (cause) {
    const answer = (cause as { response?: { data?: { code?: string; message?: string } } }).response?.data
    warning.value = answer?.code === 'VALUES_WOULD_CHANGE' ? answer.message ?? '' : ''
    if (!warning.value) error.value = answer?.message ?? 'The table could not be changed.'
    emit('failed')
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.type-field { min-width: 120px; }
</style>
