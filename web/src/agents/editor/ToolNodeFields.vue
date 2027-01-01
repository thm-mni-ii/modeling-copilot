<template>
  <v-autocomplete :model-value="node.tool?.name ?? null" :items="tools" item-title="title" item-value="name" label="Werkzeug" variant="outlined" hide-details @update:model-value="choose" />
  <template v-if="tool && node.tool">
    <p class="text-body-2 text-medium-emphasis">{{ tool.summary }}</p>
    <SchemaFields v-if="Object.keys(tool.config_schema.properties ?? {}).length" :schema="tool.config_schema" :values="node.tool.config" :models="catalog.models" :tools="[]" @change="Object.assign(node.tool.config, $event)" />
    <section v-if="Object.keys(inputs).length">
      <h3 class="text-subtitle-2 mb-2">Argumente</h3>
      <div v-for="(schema, name) in inputs" :key="name" class="argument">
        <v-select :model-value="node.arguments[name]?.field ?? FIXED" :items="[{ title: 'Fester Wert', value: FIXED }, ...fields]" :label="`${name}${tool.input_schema?.required?.includes(name) ? ' (Pflicht)' : ''}`" variant="outlined" density="compact" :hint="schema.description" persistent-hint @update:model-value="setSource(name, $event)" />
        <v-text-field v-if="!node.arguments[name]?.field" :model-value="display(node.arguments[name]?.value)" label="Wert" :placeholder="schema.type && schema.type !== 'string' ? `JSON (${schema.type})` : ''" variant="outlined" density="compact" hide-details @change="setValue(name, schema, ($event.target as HTMLInputElement).value)" />
      </div>
    </section>
  </template>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { AgentCatalog, JsonSchema, ToolFlowNode } from '@/services/agentDefinitions'
import SchemaFields from './SchemaFields.vue'

/** Tool of a step and where its arguments come from. */
const node = defineModel<ToolFlowNode>({ required: true })
const props = defineProps<{ catalog: AgentCatalog; fields: { title: string; value: string }[] }>()

const FIXED = ''
// A question needs a model that asks; a flow has its own step for it.
const tools = computed(() => props.catalog.tools.filter((entry) => entry.name !== 'ask_user').map((entry) => ({ ...entry, title: entry.source ? `${entry.source}: ${entry.title}` : entry.title })))
const tool = computed(() => tools.value.find((entry) => entry.name === node.value.tool?.name))
const inputs = computed(() => tool.value?.input_schema?.properties ?? {})

const choose = (name: string) => {
  node.value.tool = { name, config: {} }
  node.value.arguments = {}
}
const setSource = (name: string, field: string) => (node.value.arguments[name] = { field: field || null, value: null })
const display = (value: unknown) => (value === null || value === undefined ? '' : typeof value === 'string' ? value : JSON.stringify(value))
const setValue = (name: string, schema: JsonSchema, text: string) => {
  if (!text) {
    delete node.value.arguments[name]
    return
  }
  let value: unknown = text
  if (schema.type !== 'string') {
    try {
      value = JSON.parse(text)
    } catch {
      // Stays a text; the tool reports a wrong type.
    }
  }
  node.value.arguments[name] = { field: null, value }
}
</script>

<style scoped>
.argument {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}
</style>
