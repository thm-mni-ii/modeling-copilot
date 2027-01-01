<template>
  <div class="schema-fields">
    <template v-for="field in fields" :key="field.name">
      <v-switch v-if="field.type === 'boolean'" :model-value="field.value" :label="field.label" :hint="field.hint" :persistent-hint="!!field.hint" color="primary" density="compact" :hide-details="!field.hint" @update:model-value="set(field, $event)" />
      <component
        :is="field.type === 'array' && !field.items ? VCombobox : VAutocomplete"
        v-else-if="field.items || field.type === 'array'"
        :model-value="field.value"
        :items="field.items ?? []"
        :label="field.label"
        :hint="field.hint"
        :persistent-hint="!!field.hint"
        :multiple="field.type === 'array'"
        :chips="field.type === 'array'"
        :closable-chips="field.type === 'array'"
        :clearable="field.nullable"
        variant="outlined"
        :hide-details="!field.hint"
        no-data-text="Keine Auswahl vorhanden"
        @update:model-value="set(field, $event)"
      />
      <v-textarea v-else-if="field.multiline" :model-value="field.value" class="schema-fields__wide" :label="field.label" :hint="field.hint" persistent-hint variant="outlined" rows="3" auto-grow max-rows="12" :maxlength="field.maxLength" @update:model-value="set(field, $event)" />
      <v-text-field
        v-else-if="field.type === 'number' || field.type === 'integer'"
        :model-value="field.value"
        :label="field.label"
        :hint="field.hint"
        :persistent-hint="!!field.hint"
        type="number"
        :min="field.minimum"
        :max="field.maximum"
        :step="field.type === 'integer' ? 1 : 'any'"
        :placeholder="field.nullable ? 'Vorgabe' : undefined"
        persistent-placeholder
        variant="outlined"
        :hide-details="!field.hint"
        @input="typeNumber(field, $event)"
        @change="setNumber(field, $event)"
      />
      <v-text-field v-else :model-value="field.value" :label="field.label" :hint="field.hint" :persistent-hint="!!field.hint" variant="outlined" :maxlength="field.maxLength" :hide-details="!field.hint" @update:model-value="set(field, $event)" />
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { VAutocomplete } from 'vuetify/components/VAutocomplete'
import { VCombobox } from 'vuetify/components/VCombobox'
import type { AgentCatalog, FormValues, JsonSchema } from '@/services/agentDefinitions'

/** Form for the configuration schema of a tool, a middleware or a settings group. New options on the server appear here without a change. */
const props = defineProps<{ schema: JsonSchema; values: FormValues; models: AgentCatalog['models']; tools: { title: string; value: string }[]; omit?: string[] }>()
const emit = defineEmits<{ change: [change: FormValues] }>()

const fields = computed(() =>
  Object.entries(props.schema.properties ?? {})
    .filter(([name]) => !props.omit?.includes(name))
    .map(([name, property]) => {
      const nullable = !!property.anyOf?.some((entry) => entry.type === 'null')
      const inner = { ...property, ...property.anyOf?.find((entry) => entry.type !== 'null') }
      const choices = inner.enum?.map((value, index) => ({ value, title: inner.labels?.[index] ?? String(value) }))
      const catalog = { models: props.models.map((model) => ({ value: model.id, title: model.name ? `${model.id} · ${model.name}` : model.id })), tools: props.tools }
      return {
        name,
        nullable,
        type: inner.type,
        label: property.title ?? name,
        hint: property.description,
        multiline: inner.multiline,
        minimum: inner.minimum,
        maximum: inner.maximum,
        maxLength: inner.maxLength,
        default: property.default,
        items: choices ?? (property.options && catalog[property.options]),
        value: (name in props.values ? props.values[name] : property.default) as any
      }
    })
)
type Field = (typeof fields.value)[number]

const set = (field: Field, value: unknown) => emit('change', { [field.name]: field.nullable && (value === '' || (Array.isArray(value) && !value.length)) ? null : value })
/** Takes a complete, valid number at once, so that saving is possible without leaving the field. `setNumber` corrects the rest. */
const typeNumber = (field: Field, event: Event) => {
  const { value, valueAsNumber: number } = event.target as HTMLInputElement
  const allowed = number >= (field.minimum ?? -Infinity) && number <= (field.maximum ?? Infinity) && (field.type !== 'integer' || Number.isInteger(number))
  if (allowed && String(number) === value) set(field, number)
}
const setNumber = (field: Field, event: Event) => {
  const input = event.target as HTMLInputElement
  const number = input.valueAsNumber
  const empty = field.nullable ? null : field.default
  const limited = Math.min(field.maximum ?? Infinity, Math.max(field.minimum ?? -Infinity, field.type === 'integer' ? Math.round(number) : number))
  const value = Number.isNaN(number) ? empty : limited
  set(field, value)
  // The value may be the old one; then nothing else resets what was typed.
  input.value = value === null || value === undefined ? '' : String(value)
}
</script>

<style scoped>
.schema-fields {
  display: grid;
  align-items: start;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 16px;
}

.schema-fields__wide {
  grid-column: 1 / -1;
}
</style>
