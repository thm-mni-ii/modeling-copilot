<template>
  <div>
    <section v-for="table in schema.tables" :key="table.name" class="mb-4">
      <h3 class="text-subtitle-2">{{ table.name }}</h3>
      <v-table density="compact">
        <thead><tr><th scope="col">Column</th><th scope="col">Type</th><th scope="col">Key</th><th scope="col">Required</th></tr></thead>
        <tbody>
          <tr v-for="column in table.columns" :key="column.name">
            <td>{{ column.name }}</td>
            <td>{{ typeText(column) }}</td>
            <td>{{ keysOf(table, column.name) }}</td>
            <td>{{ column.nullable ? 'No' : 'Yes' }}</td>
          </tr>
        </tbody>
      </v-table>
    </section>
    <p v-if="!schema.tables.length" class="text-body-2">No table could be derived from this model.</p>
    <template v-if="schema.notTransferred.length">
      <h3 class="text-subtitle-2">Not transferred</h3>
      <ul class="text-body-2 pl-5 mb-4"><li v-for="item in schema.notTransferred" :key="`${item.elementId}:${item.code}`"><strong>{{ item.label || item.elementId }}</strong>: {{ item.reason }}</li></ul>
    </template>
    <template v-if="schema.notes.length">
      <h3 class="text-subtitle-2">Notes</h3>
      <ul class="text-body-2 pl-5 mb-4"><li v-for="(note, index) in schema.notes" :key="index">{{ note.message }}</li></ul>
    </template>
  </div>
</template>

<script setup lang="ts">
import type { RelationalSchema, RelationalTable } from '@/services/api/types/databaseGeneration'
import { typeText } from '@/utils/columnTypes'

defineProps<{ schema: RelationalSchema }>()
const keysOf = (table: RelationalTable, column: string) => [
  ...(table.primaryKey.includes(column) ? ['Primary key'] : []),
  ...table.foreignKeys.filter(key => key.columns.includes(column)).map(key => `→ ${key.references.table}.${key.references.columns[key.columns.indexOf(column)]}`),
  ...(table.uniques.some(names => names.includes(column)) ? ['Unique'] : [])
].join(', ')
</script>
