<template>
  <v-textarea v-model="loop.instructions" label="Anweisung" :hint="instructionsHint" persistent-hint variant="outlined" rows="8" max-rows="24" auto-grow maxlength="20000" counter />
  <AgentModelFields :owner="loop" :catalog="catalog" :inherit="inheritModel" />
  <template v-if="!defaultsOnly">
    <AgentBlocks title="Werkzeuge" add-label="Werkzeug hinzufügen" :uses="loop.tools" :available="catalog.tools" :models="catalog.models" :tools="toolItems" :disabled="loop.tools.length >= 50" @change="setTools">
      <template #options="{ block }"><ToolApprovalFields v-if="block !== 'ask_user'" :approval="loop.interrupt_on[block]" @change="approve(block, $event)" /></template>
    </AgentBlocks>
    <slot />
    <v-expansion-panels variant="accordion" multiple>
      <v-expansion-panel v-if="deep" title="Deep Agent: Gedächtnis, Dateien, Delegation">
        <v-expansion-panel-text>
          <div class="loop-panel">
            <DeepAgentFields :model-value="deep" />
            <section>
              <h3 class="text-subtitle-2 mb-2">Eingebaute Werkzeuge mit Rückfrage</h3>
              <v-select :model-value="builtInGates" :items="BUILT_IN" label="Vor diesen Aufrufen fragen" multiple chips clearable variant="outlined" hide-details @update:model-value="gateBuiltIn" />
            </section>
          </div>
        </v-expansion-panel-text>
      </v-expansion-panel>
      <v-expansion-panel :title="`Middleware${loop.middleware.length ? ` (${loop.middleware.length})` : ''}`">
        <v-expansion-panel-text>
          <AgentBlocks title="Erweitert den Ablauf um Modell und Werkzeuge" hint="Die oberste umschließt die folgenden." add-label="Middleware hinzufügen" ordered :uses="loop.middleware" :available="catalog.middleware" :models="catalog.models" :tools="toolItems" :disabled="loop.middleware.length >= 20" @change="loop.middleware = $event" />
        </v-expansion-panel-text>
      </v-expansion-panel>
      <v-expansion-panel :title="`Strukturierte Ausgabe${loop.response_format ? ' (an)' : ''}`">
        <v-expansion-panel-text>
          <div class="loop-panel"><ResponseFormatFields :format="loop.response_format" @change="loop.response_format = $event" /></div>
        </v-expansion-panel-text>
      </v-expansion-panel>
    </v-expansion-panels>
  </template>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { AgentBlock, AgentCatalog, AgentLoop, DeepOptions, ToolApproval } from '@/services/agentDefinitions'
import AgentBlocks from './AgentBlocks.vue'
import AgentModelFields from './AgentModelFields.vue'
import DeepAgentFields from './DeepAgentFields.vue'
import ResponseFormatFields from './ResponseFormatFields.vue'
import ToolApprovalFields from './ToolApprovalFields.vue'

/** What every model loop has: the agent itself, a subagent and an agent step. `deep` holds the options of a deep agent. */
const loop = defineModel<AgentLoop>({ required: true })
const props = defineProps<{ catalog: AgentCatalog; deep?: DeepOptions; inheritModel?: boolean; instructionsHint?: string; /** A flow only passes instructions and model on to its steps. */ defaultsOnly?: boolean }>()

const BUILT_IN = [
  { value: 'task', title: 'Subagent beauftragen' },
  { value: 'write_file', title: 'Datei schreiben' },
  { value: 'edit_file', title: 'Datei bearbeiten' },
  { value: 'delete', title: 'Datei löschen' }
]
const toolItems = computed(() => loop.value.tools.map(({ name }) => ({ value: name, title: props.catalog.tools.find((tool) => tool.name === name)?.title ?? name })))

const approve = (name: string, approval: ToolApproval | null) => {
  if (approval) loop.value.interrupt_on[name] = approval
  else delete loop.value.interrupt_on[name]
}
const setTools = (tools: AgentBlock[]) => {
  for (const { name } of loop.value.tools) if (!tools.some((tool) => tool.name === name)) approve(name, null)
  loop.value.tools = tools
}
const builtInGates = computed(() => BUILT_IN.map(({ value }) => value).filter((name) => name in loop.value.interrupt_on))
const gateBuiltIn = (names: string[] | null) => BUILT_IN.forEach(({ value }) => approve(value, names?.includes(value) ? (loop.value.interrupt_on[value] ?? { allowed_decisions: ['approve', 'reject'], description: '' }) : null))
</script>

<style scoped>
.loop-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
</style>
