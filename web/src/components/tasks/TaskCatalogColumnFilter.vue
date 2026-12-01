<template>
  <v-menu v-model="open" :close-on-content-click="false" location="bottom start" max-width="320">
    <template #activator="{ props: menuProps }">
      <v-btn v-bind="menuProps" :icon="model.length ? 'mdi-filter' : 'mdi-filter-outline'" :color="model.length ? 'primary-dark' : undefined" :variant="model.length ? 'tonal' : 'text'" size="x-small" :aria-label="model.length ? `${label} (${model.length} selected)` : label" :title="label" :data-tour="tour" @click.stop @keydown.stop />
    </template>
    <v-card min-width="180">
      <v-text-field v-if="searchable" v-model="query" label="Find a collection" prepend-inner-icon="mdi-magnify" density="compact" variant="outlined" clearable hide-details class="pa-2" />
      <v-list :aria-label="label" density="compact" max-height="280" class="overflow-y-auto">
        <v-list-item v-for="choice in visibleChoices" :key="choice.value">
          <v-checkbox-btn :model-value="model.includes(choice.value)" :label="choice.title" density="compact" @update:model-value="setChoice(choice.value, Boolean($event))">
            <template v-if="choice.icon" #label>
              <span class="d-inline-flex align-center ga-2"><v-icon :icon="choice.icon" :color="choice.color" size="18" aria-hidden="true" />{{ choice.title }}</span>
            </template>
          </v-checkbox-btn>
        </v-list-item>
        <v-list-item v-if="!visibleChoices.length" title="No matches" />
      </v-list>
      <v-card-actions>
        <v-btn v-if="model.length" size="small" variant="text" @click="model = []">Clear</v-btn>
        <v-spacer />
        <v-btn size="small" variant="text" @click="open = false">Done</v-btn>
      </v-card-actions>
    </v-card>
  </v-menu>
</template>

<script lang="ts">
import type { VNode } from 'vue'

export interface CatalogFilterChoice {
  value: string
  title: string
  icon?: string | (() => VNode)
  color?: string
}
</script>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

const props = defineProps<{
  label: string
  choices: CatalogFilterChoice[]
  searchable?: boolean
  tour?: string
}>()
const model = defineModel<string[]>({ required: true })
const open = ref(false)
const query = ref<string | null>('')
const visibleChoices = computed(() => {
  const search = (query.value ?? '').trim().toLocaleLowerCase()
  return props.choices.filter(({ title }) => title.toLocaleLowerCase().includes(search))
})
const setChoice = (value: string, selected: boolean) => {
  model.value = selected ? [...model.value, value] : model.value.filter((choice) => choice !== value)
}
watch(open, (value) => {
  if (!value) query.value = ''
})
</script>
