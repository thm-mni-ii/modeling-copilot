<template>
  <div>
    <div class="d-flex align-center ga-2">
      <v-select v-model="owner.model" :items="items" :label="inherit ? 'Modell (ohne Auswahl: wie der Agent)' : 'Modell'" :clearable="inherit" variant="outlined" hide-details />
      <v-btn icon="mdi-tune" variant="text" size="small" aria-label="Modell einstellen" :aria-expanded="open" :color="adjusted ? 'primary' : undefined" @click="open = !open" />
    </div>
    <SchemaFields v-if="open" class="mt-4" :schema="catalog.schemas.model_settings" :values="owner.model_settings" :models="catalog.models" :tools="[]" @change="Object.assign(owner.model_settings, $event)" />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AgentCatalog, FormValues } from '@/services/agentDefinitions'
import SchemaFields from './SchemaFields.vue'

/** Model and its standard parameters; edits the loop or router that the editor view owns. */
const props = defineProps<{ owner: { model: string | null; model_settings: FormValues }; catalog: AgentCatalog; inherit?: boolean }>()
const owner = computed(() => props.owner)
const open = ref(false)
const adjusted = computed(() => Object.values(props.owner.model_settings).some((value) => value !== null))
const items = computed(() => props.catalog.models.map((model) => ({ title: `${model.id}${model.name ? ` · ${model.name}` : ''}${model.available ? '' : ' (nicht eingerichtet)'}`, value: model.id, props: { disabled: !model.available } })))
</script>
