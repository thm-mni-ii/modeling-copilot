<template>
  <section>
    <h3 class="text-subtitle-2">{{ title }}</h3>
    <p v-if="hint" class="text-caption text-medium-emphasis">{{ hint }}</p>
    <v-card v-for="(entry, index) in entries" :key="entry.use.name + index" variant="outlined" class="mt-2">
      <div class="block-row">
        <div class="block-row__copy">
          <strong>{{ entry.block?.title ?? entry.use.name }}</strong>
          <span>{{ entry.block ? entry.block.summary : 'Nicht mehr vorhanden' }}</span>
        </div>
        <v-chip v-if="entry.block?.source" size="x-small">{{ entry.block.source }}</v-chip>
        <template v-if="ordered && uses.length > 1">
          <v-btn icon="mdi-arrow-up" size="x-small" variant="text" :aria-label="`${entry.use.name} nach oben`" :disabled="!index" @click="move(index, -1)" />
          <v-btn icon="mdi-arrow-down" size="x-small" variant="text" :aria-label="`${entry.use.name} nach unten`" :disabled="index === uses.length - 1" @click="move(index, 1)" />
        </template>
        <v-btn v-if="$slots.options || entry.configurable" :icon="open === index ? 'mdi-chevron-up' : 'mdi-tune'" size="x-small" variant="text" :aria-expanded="open === index" :aria-label="`${entry.block?.title ?? entry.use.name} einstellen`" @click="open = open === index ? null : index" />
        <v-btn icon="mdi-close" size="x-small" variant="text" :aria-label="`${entry.block?.title ?? entry.use.name} entfernen`" @click="remove(index)" />
      </div>
      <div v-if="open === index" class="block-options">
        <SchemaFields v-if="entry.block && entry.configurable" :schema="entry.block.config_schema" :values="entry.use.config" :models="models" :tools="tools" @change="configure(index, $event)" />
        <slot name="options" :block="entry.use.name" />
      </div>
    </v-card>
    <v-menu :close-on-content-click="false" max-height="420" @update:model-value="search = ''">
      <template #activator="{ props: menu }"><v-btn v-bind="menu" class="mt-3" variant="tonal" size="small" prepend-icon="mdi-plus" :disabled="disabled">{{ addLabel }}</v-btn></template>
      <v-card width="420" max-width="90vw">
        <v-text-field v-model="search" label="Suchen" prepend-inner-icon="mdi-magnify" variant="outlined" density="compact" hide-details autofocus class="ma-3" />
        <v-list density="compact" lines="two">
          <template v-for="group in groups" :key="group.source">
            <v-list-subheader v-if="group.source">{{ group.source }}</v-list-subheader>
            <v-list-item v-for="block in group.blocks" :key="block.name" :title="block.title" :subtitle="block.summary" @click="add(block)" />
          </template>
          <v-list-item v-if="!groups.length" title="Nichts gefunden" disabled />
        </v-list>
      </v-card>
    </v-menu>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AgentBlock, AgentCatalog, CatalogBlock, FormValues } from '@/services/agentDefinitions'
import SchemaFields from './SchemaFields.vue'

/** List of tools or middleware that a loop uses. The slot `options` adds fields to an opened entry. */
const props = defineProps<{ title: string; hint?: string; addLabel: string; uses: AgentBlock[]; available: CatalogBlock[]; models: AgentCatalog['models']; tools: { title: string; value: string }[]; ordered?: boolean; disabled?: boolean }>()
const emit = defineEmits<{ change: [uses: AgentBlock[]] }>()

const search = ref('')
const open = ref<number | null>(null)
const entries = computed(() =>
  props.uses.map((use) => {
    const block = props.available.find((entry) => entry.name === use.name)
    return { use, block, configurable: !!block && Object.keys(block.config_schema.properties ?? {}).length > 0 }
  })
)
const groups = computed(() => {
  const words = search.value.trim().toLowerCase()
  const used = new Set(props.uses.map((use) => use.name))
  const found = props.available.filter((block) => (block.multiple || !used.has(block.name)) && `${block.title} ${block.name} ${block.summary}`.toLowerCase().includes(words))
  return [...new Set(found.map((block) => block.source))].map((source) => ({ source, blocks: found.filter((block) => block.source === source) }))
})

const add = (block: CatalogBlock) => {
  open.value = Object.keys(block.config_schema.properties ?? {}).length ? props.uses.length : null
  emit('change', [...props.uses, { name: block.name, config: {} }])
}
const remove = (index: number) => {
  open.value = null
  emit('change', props.uses.filter((_, position) => position !== index))
}
const move = (index: number, step: number) => {
  const next = [...props.uses]
  next.splice(index + step, 0, ...next.splice(index, 1))
  open.value = null
  emit('change', next)
}
const configure = (index: number, change: FormValues) => emit('change', props.uses.map((use, position) => (position === index ? { ...use, config: { ...use.config, ...change } } : use)))
</script>

<style scoped>
.block-row {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 8px 8px 8px 14px;
}

.block-row__copy {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  overflow-wrap: anywhere;
}

.block-row__copy strong {
  font-size: 0.85rem;
}

.block-row__copy span {
  display: -webkit-box;
  overflow: hidden;
  font-size: 0.75rem;
  opacity: 0.75;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.block-options {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 12px 14px 16px;
  border-top: 1px solid rgb(var(--v-theme-on-surface), 0.08);
}
</style>
