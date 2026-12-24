<template>
  <v-select
    v-if="column.type === 'boolean'" v-model="value" :items="[{ title: 'true', value: 't' }, { title: 'false', value: 'f' }]" :aria-label="column.name" :placeholder="placeholder" persistent-placeholder
    density="compact" variant="underlined" hide-details clearable class="value-field" @update:model-value="value = $event ?? null" />
  <v-text-field
    v-else :model-value="shown" :type="inputType" :step="inputType === 'text' ? undefined : 1" :aria-label="column.name" :placeholder="placeholder" persistent-placeholder autocomplete="off"
    density="compact" variant="underlined" hide-details class="value-field" :append-inner-icon="suggestions !== undefined ? 'mdi-menu-down' : undefined"
    @update:model-value="enter" @focus="openMenu" @click="openMenu" @blur="menu = menuShown" @keydown.enter.prevent="submit" @keydown.esc="menu = false" @keydown.tab="menu = false">
    <v-menu v-if="suggestions !== undefined" v-model="menuShown" activator="parent" :open-on-click="false" max-height="280">
      <v-list density="compact" :aria-label="`Existing values for ${column.name}`">
        <v-list-item v-for="(item, index) in matching" :key="index" :title="item.value" :subtitle="item.details" @click="pick(item)" />
        <v-list-item v-if="!matching.length" :title="!suggestions ? 'Loading…' : 'The referenced table is empty.'" disabled />
      </v-list>
    </v-menu>
  </v-text-field>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { DatabaseColumn } from '@/services/api/types/databaseGeneration'

/** A row of the referenced table; `fill` has the values for all columns of the foreign key. */
export interface Suggestion { value: string; details: string; fill: Record<string, string> }

/** `suggestions` is only set for a column of a foreign key, and null until they are loaded. */
const props = defineProps<{ column: DatabaseColumn; suggestions?: Suggestion[] | null }>()
const emit = defineEmits<{ save: []; focus: []; pick: [fill: Record<string, string>] }>()
/** An empty field means no value. */
const value = defineModel<string | null>({ required: true })

// Numbers stay text, so that no digit is lost; the database checks them.
const inputType = computed(() => ({ date: 'date', time: 'time', datetime: 'datetime-local' }[props.column.type] ?? 'text'))
const shown = computed(() => inputType.value === 'datetime-local' ? value.value?.replace(' ', 'T') : value.value)
const placeholder = computed(() => props.column.hasDefault ? 'default' : props.column.nullable ? 'NULL' : '')
const enter = (text: string) => {
  value.value = !text ? null : inputType.value === 'datetime-local' ? text.replace('T', ' ') : text
  menu.value = true
}

// Suggestions only help; any other value can be entered and is judged by the database.
const menu = ref(false)
// Nothing to suggest for the entered text: do not cover the page with an empty menu.
const menuShown = computed({ get: () => menu.value && (matching.value.length > 0 || !value.value), set: shown => { menu.value = shown } })
const submit = () => {
  menu.value = false
  emit('save')
}
const openMenu = () => {
  emit('focus')
  menu.value = true
}
const matching = computed(() => {
  const all = props.suggestions ?? []
  const text = value.value?.toLowerCase()
  // A value that is already complete shows the alternatives instead of only itself.
  return (!text || all.some(item => item.value === value.value) ? all : all.filter(item => `${item.value} ${item.details}`.toLowerCase().includes(text))).slice(0, 100)
})
const pick = (item: Suggestion) => {
  emit('pick', item.fill)
  menu.value = false
}
</script>

<style scoped>
.value-field { min-width: 110px; }
</style>
