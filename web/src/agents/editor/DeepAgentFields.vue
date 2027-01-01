<template>
  <v-switch v-model="deep.general_purpose" label="Allgemeiner Subagent: Der Agent darf Teilaufgaben an eine Kopie von sich abgeben" color="primary" density="compact" hide-details />
  <v-textarea v-model="deep.memory" label="Grundwissen" hint="Steht immer im Kontext, zum Beispiel Regeln des Kurses" persistent-hint variant="outlined" rows="3" auto-grow max-rows="14" maxlength="20000" />
  <v-switch v-model="deep.remember" label="Notizen behalten: Der Agent merkt sich Dinge je Person über Sitzungen hinweg" color="primary" density="compact" hide-details />
  <v-select :model-value="deep.file_tools ?? FILE_TOOLS.map((tool) => tool.value)" :items="FILE_TOOLS" label="Dateiwerkzeuge" hint="Die Dateien sind virtuell und gehören zur Sitzung" persistent-hint multiple chips variant="outlined" @update:model-value="deep.file_tools = $event.length === FILE_TOOLS.length ? null : $event" />
  <section>
    <h3 class="text-subtitle-2">Dateirechte</h3>
    <p class="text-caption text-medium-emphasis">Die erste passende Regel gilt. Ohne Regel ist alles erlaubt.</p>
    <v-card v-for="(rule, index) in deep.permissions" :key="index" variant="outlined" class="file-rule mt-2">
      <v-combobox v-model="rule.paths" class="file-rule__wide" label="Pfade" hint="Beginnen mit /, zum Beispiel /drafts/**" persistent-hint multiple chips closable-chips variant="outlined" density="compact" :rules="[validPaths]" />
      <v-select v-model="rule.operations" :items="OPERATIONS" label="Zugriff" multiple variant="outlined" density="compact" hide-details :rules="[(value: unknown[]) => value.length > 0]" />
      <v-select v-model="rule.mode" :items="MODES" label="Regel" variant="outlined" density="compact" hide-details />
      <v-btn icon="mdi-close" size="small" variant="text" aria-label="Regel entfernen" @click="deep.permissions.splice(index, 1)" />
    </v-card>
    <v-btn class="mt-3" variant="tonal" size="small" prepend-icon="mdi-plus" @click="deep.permissions.push({ operations: ['read', 'write'], paths: [], mode: 'deny' })">Regel hinzufügen</v-btn>
  </section>
</template>

<script setup lang="ts">
import type { DeepOptions } from '@/services/agentDefinitions'

/** Options of `create_deep_agent`, for the agent itself or a step of a flow. */
const deep = defineModel<DeepOptions>({ required: true })

const FILE_TOOLS = [
  { value: 'ls', title: 'Auflisten' },
  { value: 'read_file', title: 'Lesen' },
  { value: 'write_file', title: 'Schreiben' },
  { value: 'edit_file', title: 'Bearbeiten' },
  { value: 'delete', title: 'Löschen' },
  { value: 'glob', title: 'Dateien suchen' },
  { value: 'grep', title: 'Text suchen' }
]
const OPERATIONS = [
  { value: 'read', title: 'Lesen' },
  { value: 'write', title: 'Schreiben' }
]
const MODES = [
  { value: 'allow', title: 'Erlauben' },
  { value: 'deny', title: 'Verbieten' },
  { value: 'interrupt', title: 'Vorher fragen' }
]
const validPaths = (paths: string[]) => paths.every((path) => path.startsWith('/')) || 'Jeder Pfad beginnt mit /'
</script>

<style scoped>
.file-rule {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
  gap: 10px;
  align-items: center;
  padding: 12px;
}

.file-rule__wide {
  grid-column: 1 / -1;
}
</style>
