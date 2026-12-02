<template>
  <v-dialog :model-value="true" :max-width="$slots.default ? 880 : 560" :persistent="busy" scrollable @update:model-value="!$event && emit('close')">
    <v-card>
      <v-card-title class="text-wrap">{{ title }}</v-card-title>
      <v-card-text :class="{ 'picker-catalog-body': $slots.default }">
        <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mb-3" role="alert">{{ error }}</v-alert>
        <slot>
          <v-text-field v-if="items.length" v-model="query" :label="searchLabel" prepend-inner-icon="mdi-magnify" variant="outlined" density="compact" clearable hide-details autofocus />
          <v-list v-if="filtered.length" density="compact" :aria-label="searchLabel">
            <v-list-item v-for="item in filtered" :key="item.id" class="picker-option">
              <v-checkbox :model-value="item.selected" :label="item.title" :disabled="busy" density="compact" hide-details @update:model-value="emit('toggle', item.id)" />
              <v-list-item-subtitle v-if="item.subtitle" class="picker-subtitle">{{ item.subtitle }}</v-list-item-subtitle>
            </v-list-item>
          </v-list>
          <p v-else class="text-medium-emphasis my-3">{{ items.length ? 'No results match your search.' : 'You have no collections yet.' }}</p>
          <v-list v-if="readOnlyItems.length" density="compact" aria-label="Other collections">
            <v-list-subheader>Also in</v-list-subheader>
            <v-list-item v-for="item in readOnlyItems" :key="item.id" :title="item.title" :subtitle="item.subtitle" prepend-icon="mdi-lock-outline" />
          </v-list>
        </slot>
      </v-card-text>
      <v-card-actions class="flex-wrap">
        <v-btn v-if="allowCreate" prepend-icon="mdi-plus" :disabled="busy" @click="emit('create')">New collection</v-btn>
        <v-spacer />
        <v-btn :disabled="busy" @click="emit('close')">{{ hasChanges ? 'Cancel' : 'Close' }}</v-btn>
        <v-btn color="primary" variant="flat" :disabled="!hasChanges" :loading="busy" @click="emit('save')">Save assignments</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

interface PickerItem {
  id: string
  title: string
  subtitle?: string
}

const props = defineProps<{
  title: string
  searchLabel: string
  items: (PickerItem & { selected: boolean })[]
  readOnlyItems: PickerItem[]
  error: string
  busy: boolean
  hasChanges: boolean
  allowCreate: boolean
}>()
const emit = defineEmits<{ toggle: [id: string]; create: []; save: []; close: [] }>()

const query = ref<string | null>('')
const filtered = computed(() => {
  const name = (query.value ?? '').trim().toLocaleLowerCase()
  return props.items.filter((item) => item.title.toLocaleLowerCase().includes(name))
})
</script>

<style scoped>
.v-card-text {
  max-height: 62dvh;
}
.v-card .v-card-text.picker-catalog-body {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}
.picker-catalog-body > .v-alert {
  flex-shrink: 0;
}
.picker-option :deep(.v-label) {
  overflow-wrap: anywhere;
}
.picker-subtitle {
  margin-inline-start: 40px;
  margin-top: -6px;
  padding-bottom: 4px;
}
</style>
