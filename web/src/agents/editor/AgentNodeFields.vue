<template>
  <v-text-field v-model="node.title" label="Titel" :placeholder="NODE_TYPES[node.type].title" persistent-placeholder variant="outlined" maxlength="120" hide-details />

  <template v-if="node.type === 'agent'">
    <v-select v-model="node.harness" :items="HARNESSES" label="Arbeitsweise" variant="outlined" hide-details />
    <AgentLoopFields v-model="node" :catalog="catalog" :deep="node.harness === 'deep_agent' ? node.deep : undefined" inherit-model instructions-hint="Was dieser Schritt tut und was sein Ergebnis ist">
      <v-select v-if="definition.subagents.length" v-model="node.subagents" :items="definition.subagents.map((entry) => entry.name)" label="Subagenten" multiple chips variant="outlined" hide-details />
      <v-select v-if="definition.skills.length" v-model="node.skills" :items="definition.skills.map((entry) => entry.name)" label="Skills" multiple chips variant="outlined" hide-details />
    </AgentLoopFields>
  </template>

  <ToolNodeFields v-else-if="node.type === 'tool'" v-model="node" :catalog="catalog" :fields="fields" />

  <v-textarea v-else-if="node.type === 'input'" v-model="node.question" label="Frage" variant="outlined" rows="2" auto-grow maxlength="1000" hide-details />

  <template v-else>
    <v-btn-toggle v-model="node.decide_by" mandatory color="primary" variant="outlined" density="comfortable" aria-label="Wer entscheidet?">
      <v-btn value="model" prepend-icon="mdi-robot-outline">Modell</v-btn>
      <v-btn value="rules" prepend-icon="mdi-format-list-checks">Regeln</v-btn>
    </v-btn-toggle>
    <template v-if="node.decide_by === 'model'">
      <v-textarea v-model="node.instructions" label="Anweisung" hint="Wonach das Modell den Zweig auswählt" persistent-hint variant="outlined" rows="3" auto-grow maxlength="20000" />
      <AgentModelFields :owner="node" :catalog="catalog" inherit />
    </template>
    <p v-else class="text-body-2 text-medium-emphasis">Der erste Zweig, dessen Regel zutrifft, wird genommen.</p>
  </template>

  <section v-if="node.type === 'agent' || node.type === 'input' || (node.type === 'router' && node.decide_by === 'model')">
    <h3 v-if="node.type !== 'input'" class="text-subtitle-2 mb-2">Zustand</h3>
    <v-select v-if="node.type !== 'input'" v-model="node.reads" :items="fields" label="Liest" hint="Diese Werte bekommt das Modell zusätzlich zum Gespräch" persistent-hint multiple chips closable-chips variant="outlined" class="mb-4" />
    <v-select v-if="node.type !== 'router'" v-model="node.writes" :items="writable" label="Schreibt das Ergebnis in" :placeholder="node.type === 'agent' ? 'Antwort an die Person' : 'Nur ins Gespräch'" persistent-placeholder :hint="node.type === 'agent' ? 'Mit einem Feld bleibt das Ergebnis intern' : undefined" persistent-hint clearable variant="outlined" no-data-text="Lege zuerst ein Zustandsfeld an" />
  </section>
  <v-select v-else-if="node.type === 'tool'" v-model="node.writes" :items="writable" label="Schreibt das Ergebnis in" clearable variant="outlined" hide-details no-data-text="Lege zuerst ein Zustandsfeld an" />

  <template v-if="node.type === 'router'">
    <section>
      <h3 class="text-subtitle-2 mb-2">Zweige</h3>
      <v-card v-for="(branch, index) in node.branches" :key="index" variant="outlined" class="branch">
        <AgentNameField :name="branch.name" :hint="node.decide_by === 'rules' ? 'Kleinbuchstaben, Ziffern und Bindestriche' : undefined" :taken="node.branches.map((entry) => entry.name)" @rename="branch.name = $event" />
        <v-select v-model="branch.target" :items="targets" label="Führt zu" variant="outlined" hide-details />
        <v-btn icon="mdi-delete-outline" variant="text" size="small" :aria-label="`Zweig ${branch.name} entfernen`" @click="node.branches.splice(index, 1)" />
        <v-text-field v-if="node.decide_by === 'model'" v-model="branch.description" class="branch__wide" label="Wann passt dieser Zweig?" variant="outlined" maxlength="1000" hide-details />
        <div v-else class="branch__wide branch__rule"><BranchConditionFields :condition="branch.condition" :fields="fields" @change="branch.condition = $event" /></div>
      </v-card>
      <v-btn variant="tonal" size="small" prepend-icon="mdi-plus" :disabled="node.branches.length >= 10" @click="addBranch">Zweig hinzufügen</v-btn>
    </section>
    <v-select v-model="node.fallback" :items="targets" label="Sonst" hint="Wenn kein Zweig passt oder die Verzweigung zu oft erreicht wurde" persistent-hint variant="outlined" />
    <v-select v-model="node.max_visits" :items="[1, 2, 3, 4, 5, 10, 20]" label="Höchstens so oft je Lauf entscheiden" variant="outlined" hide-details />
  </template>
  <v-select v-else v-model="node.next" :items="targets.slice(1)" label="Danach" placeholder="Ende" persistent-placeholder hint="Mehrere Schritte laufen gleichzeitig" persistent-hint multiple chips closable-chips variant="outlined" />

  <v-expansion-panels v-if="node.type === 'agent' || node.type === 'tool'" variant="accordion">
    <v-expansion-panel title="Ausführung: Fehler, Zeitlimit, Parallelität">
      <v-expansion-panel-text>
        <v-select v-model="node.on_error" :items="targets.slice(1)" label="Bei einem Fehler weiter mit" placeholder="Lauf beenden" persistent-placeholder clearable variant="outlined" class="mb-4" hide-details />
        <SchemaFields :schema="catalog.schemas.policy" :values="node.policy" :models="[]" :tools="[]" @change="Object.assign(node.policy, $event)" />
      </v-expansion-panel-text>
    </v-expansion-panel>
  </v-expansion-panels>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { AgentCatalog, AgentDefinition, FlowNode } from '@/services/agentDefinitions'
import { freeName, NODE_TYPES, nodeTitle, readableFields } from './agentDefinition'
import AgentLoopFields from './AgentLoopFields.vue'
import AgentModelFields from './AgentModelFields.vue'
import AgentNameField from './AgentNameField.vue'
import BranchConditionFields from './BranchConditionFields.vue'
import SchemaFields from './SchemaFields.vue'
import ToolNodeFields from './ToolNodeFields.vue'

const node = defineModel<FlowNode>({ required: true })
const props = defineProps<{ definition: AgentDefinition; catalog: AgentCatalog }>()

const HARNESSES = [
  { title: 'Agent', value: 'agent' },
  { title: 'Deep Agent', value: 'deep_agent' }
]
const targets = computed(() => [{ title: 'Ende', value: null as string | null }, ...props.definition.flow.nodes.map((entry) => ({ title: nodeTitle(entry), value: entry.id }))])
const fields = computed(() => readableFields(props.definition))
const writable = computed(() => props.definition.flow.state.map((field) => field.name))

const addBranch = () => {
  if (node.value.type !== 'router') return
  const name = freeName('option', node.value.branches.map((entry) => entry.name))
  node.value.branches.push({ name, description: '', target: null, condition: null })
}
</script>

<style scoped>
.branch {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
  gap: 12px;
  align-items: start;
  margin-bottom: 12px;
  padding: 14px;
}

.branch__wide {
  grid-column: 1 / -1;
}

.branch__rule {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px;
}
</style>
