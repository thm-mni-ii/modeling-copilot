<template>
  <AgentNameField :name="field.name" :taken="taken" separator="_" hint="Kleinbuchstaben, Ziffern und Unterstriche" @rename="emit('rename', $event)" />
  <v-text-field v-model="field.description" label="Bedeutung" variant="outlined" maxlength="1000" hide-details />
  <v-select v-model="field.type" :items="STATE_TYPES" :label="field.append ? 'Art der Einträge' : 'Art'" variant="outlined" hide-details />
  <v-switch v-model="field.append" label="Sammeln: Jeder Wert wird an eine Liste angehängt" hint="Nötig, wenn parallele Schritte in dasselbe Feld schreiben" persistent-hint color="primary" density="compact" />
  <v-switch v-model="field.keep" label="Über die Nachricht hinaus behalten" hint="Sonst beginnt jede Nachricht mit einem leeren Feld" persistent-hint color="primary" density="compact" />
</template>

<script setup lang="ts">
import type { StateField } from '@/services/agentDefinitions'
import { STATE_TYPES } from './agentDefinition'
import AgentNameField from './AgentNameField.vue'

/** A value that the steps of a flow share. */
const field = defineModel<StateField>({ required: true })
defineProps<{ taken: string[] }>()
const emit = defineEmits<{ rename: [name: string] }>()
</script>
