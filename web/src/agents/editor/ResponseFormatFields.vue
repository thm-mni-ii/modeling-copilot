<template>
  <v-switch :model-value="!!format" label="Antwort als Daten mit festen Feldern statt als Text" color="primary" density="compact" hide-details @update:model-value="emit('change', $event ? { strategy: 'auto', json_schema: { type: 'object', properties: {}, required: [] } } : null)" />
  <template v-if="format">
    <template v-if="!asJson">
      <v-card v-for="[name, property] in Object.entries(format.json_schema.properties ?? {})" :key="name" variant="outlined" class="response-field">
        <v-text-field :model-value="name" label="Feld" variant="outlined" density="compact" maxlength="40" hide-details @change="rename(name, $event)" />
        <v-select :model-value="typeOf(property)" :items="TYPES" label="Art" variant="outlined" density="compact" hide-details @update:model-value="change(name, { ...SHAPES[$event as Shape], description: property.description })" />
        <v-btn icon="mdi-close" size="small" variant="text" :aria-label="`Feld ${name} entfernen`" @click="removeField(name)" />
        <v-text-field :model-value="property.description" class="response-field__wide" label="Bedeutung" variant="outlined" density="compact" maxlength="500" hide-details @update:model-value="change(name, { ...property, description: $event })" />
        <v-combobox v-if="property.enum" :model-value="property.enum" class="response-field__wide" label="Erlaubte Werte" multiple chips closable-chips variant="outlined" density="compact" hide-details @update:model-value="change(name, { ...property, enum: $event })" />
        <v-checkbox :model-value="format.json_schema.required?.includes(name)" class="response-field__wide" label="Immer angeben" density="compact" color="primary" hide-details @update:model-value="require(name, !!$event)" />
      </v-card>
    </template>
    <v-textarea v-else :model-value="text" label="JSON-Schema" variant="outlined" rows="10" auto-grow max-rows="24" class="response-json" :error-messages="jsonError" @change="commitJson" />
    <div class="d-flex flex-wrap ga-2">
      <v-btn v-if="!asJson" variant="tonal" size="small" prepend-icon="mdi-plus" @click="addField">Feld hinzufügen</v-btn>
      <v-btn variant="text" size="small" :disabled="!simple" @click="json = !json">{{ asJson ? 'Als Formular bearbeiten' : 'Als JSON-Schema bearbeiten' }}</v-btn>
    </div>
    <v-select :model-value="format.strategy" :items="STRATEGIES" label="Verfahren" variant="outlined" hide-details @update:model-value="emit('change', { ...format, strategy: $event })" />
  </template>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { JsonSchema, ResponseFormat } from '@/services/agentDefinitions'
import { freeName, slug } from './agentDefinition'

/** Structured output: a form for flat objects, JSON Schema for everything else. */
const props = defineProps<{ format: ResponseFormat | null }>()
const emit = defineEmits<{ change: [format: ResponseFormat | null] }>()

const SHAPES = {
  string: { type: 'string' },
  number: { type: 'number' },
  integer: { type: 'integer' },
  boolean: { type: 'boolean' },
  enum: { type: 'string', enum: [] as unknown[] },
  list: { type: 'array', items: { type: 'string' } }
} satisfies Record<string, JsonSchema>
type Shape = keyof typeof SHAPES
const TYPES: { value: Shape; title: string }[] = [
  { value: 'string', title: 'Text' },
  { value: 'number', title: 'Zahl' },
  { value: 'integer', title: 'Ganze Zahl' },
  { value: 'boolean', title: 'Ja/Nein' },
  { value: 'enum', title: 'Auswahl' },
  { value: 'list', title: 'Liste von Texten' }
]
const STRATEGIES = [
  { value: 'auto', title: 'Automatisch' },
  { value: 'tool', title: 'Über einen Werkzeugaufruf' },
  { value: 'provider', title: 'Über den Modellserver (muss es unterstützen)' }
]
const typeOf = (property: JsonSchema): Shape => (property.enum ? 'enum' : property.type === 'array' ? 'list' : (property.type as Shape))

// The form must not drop what it cannot show.
const KNOWN = new Set(['type', 'description', 'enum', 'items', 'title'])
const simple = computed(() => {
  const schema = props.format?.json_schema ?? {}
  return (
    Object.keys(schema).every((key) => ['type', 'title', 'description', 'properties', 'required'].includes(key)) &&
    Object.values(schema.properties ?? {}).every((property) => Object.keys(property).every((key) => KNOWN.has(key)) && typeOf(property) in SHAPES && (!property.items || JSON.stringify(property.items) === '{"type":"string"}'))
  )
})
const json = ref(false)
const jsonError = ref('')
const asJson = computed(() => json.value || !simple.value)
const text = computed(() => JSON.stringify(props.format?.json_schema, null, 2))
const commitJson = (event: Event) => {
  try {
    const schema = JSON.parse((event.target as HTMLTextAreaElement).value)
    if (!schema || typeof schema !== 'object' || Array.isArray(schema)) throw new Error('Es muss ein Objekt sein.')
    jsonError.value = ''
    update(schema)
  } catch (cause) {
    jsonError.value = `Kein gültiges JSON: ${(cause as Error).message}`
  }
}

const update = (schema: JsonSchema) => emit('change', { ...props.format!, json_schema: schema })
const properties = () => Object.entries(props.format!.json_schema.properties ?? {})
const required = () => props.format!.json_schema.required ?? []
const change = (name: string, property: JsonSchema) => update({ ...props.format!.json_schema, properties: { ...props.format!.json_schema.properties, [name]: property } })
const addField = () => {
  const name = freeName('field', properties().map(([key]) => key), '_')
  update({ ...props.format!.json_schema, properties: { ...props.format!.json_schema.properties, [name]: { type: 'string', description: '' } }, required: [...required(), name] })
}
const removeField = (name: string) => update({ ...props.format!.json_schema, properties: Object.fromEntries(properties().filter(([key]) => key !== name)), required: required().filter((key) => key !== name) })
const require = (name: string, on: boolean) => update({ ...props.format!.json_schema, required: on ? [...required(), name] : required().filter((key) => key !== name) })
const rename = (from: string, event: Event) => {
  const input = event.target as HTMLInputElement
  const to = slug(input.value, 40, '_')
  if (!to || to === from || properties().some(([key]) => key === to)) {
    input.value = from
    return
  }
  update({ ...props.format!.json_schema, properties: Object.fromEntries(properties().map(([key, value]) => [key === from ? to : key, value])), required: required().map((key) => (key === from ? to : key)) })
}
</script>

<style scoped>
.response-field {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
  gap: 10px;
  align-items: center;
  padding: 12px;
}

.response-field__wide {
  grid-column: 1 / -1;
}

.response-json :deep(textarea) {
  font-family: monospace;
  font-size: 0.8rem;
}
</style>
