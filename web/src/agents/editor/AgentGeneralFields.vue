<template>
  <v-textarea v-model="definition.description" label="Beschreibung" hint="Erscheint in der Auswahl für Lernende" persistent-hint variant="outlined" rows="2" auto-grow maxlength="1000" />
  <section>
    <h3 class="text-subtitle-2 mb-2">Art</h3>
    <ChoiceCards v-model="definition.kind" :choices="AGENT_KINDS" :busy="disabled" />
  </section>
  <v-select v-if="isFlow" v-model="definition.flow.entry" :items="definition.flow.nodes.map((node) => ({ title: nodeTitle(node), value: node.id }))" label="Erster Schritt" variant="outlined" hide-details no-data-text="Füge zuerst einen Schritt hinzu" />
  <AgentLoopFields v-model="definition" :catalog="catalog" :deep="definition.kind === 'deep_agent' ? definition.deep : undefined" :defaults-only="isFlow" :instructions-hint="isFlow ? 'Gilt zusätzlich zur Anweisung jedes Agent-Schritts' : 'Rolle, Vorgehen und Grenzen des Agenten'" />
  <section>
    <h3 class="text-subtitle-2 mb-3">Grenzen</h3>
    <SchemaFields :schema="catalog.schemas.limits" :values="definition.limits" :models="[]" :tools="[]" :omit="isFlow ? [] : ['max_steps']" @change="Object.assign(definition.limits, $event)" />
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import ChoiceCards from '@/collab/sharing/ChoiceCards.vue'
import type { AgentCatalog, AgentDefinition } from '@/services/agentDefinitions'
import { AGENT_KINDS, nodeTitle } from './agentDefinition'
import AgentLoopFields from './AgentLoopFields.vue'
import SchemaFields from './SchemaFields.vue'

/** Edits the draft owned by the editor view. */
const definition = defineModel<AgentDefinition>({ required: true })
defineProps<{ catalog: AgentCatalog; disabled: boolean }>()
const isFlow = computed(() => definition.value.kind === 'flow')
</script>
