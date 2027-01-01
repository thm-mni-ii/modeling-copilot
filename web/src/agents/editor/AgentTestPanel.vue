<template>
  <section class="test-panel" aria-label="Testgespräch">
    <div class="test-panel__header">
      <h2 class="text-subtitle-1 font-weight-bold">Test</h2>
      <v-progress-circular v-if="busy" indeterminate size="16" width="2" aria-label="Der Test startet" />
      <v-spacer />
      <v-btn size="small" variant="tonal" prepend-icon="mdi-restart" :disabled="busy" @click="emit('restart')">{{ session ? 'Neu starten' : 'Starten' }}</v-btn>
      <v-btn icon="mdi-close" size="small" variant="text" aria-label="Test schließen" @click="emit('close')" />
    </div>
    <v-alert v-if="outdated" type="info" variant="tonal" density="compact" class="mx-3 mt-3">Der Test nutzt noch den vorigen Stand.</v-alert>
    <v-alert v-if="error || session?.error" type="error" variant="tonal" density="compact" class="mx-3 mt-3">{{ error || session?.error }}</v-alert>
    <v-expansion-panels variant="accordion" flat>
      <v-expansion-panel :title="`Aufgabe und Diagramm${task || modelId ? '' : ' (leer)'}`">
        <v-expansion-panel-text>
          <v-textarea v-model="task" label="Aufgabentext" variant="outlined" density="compact" rows="3" max-rows="8" auto-grow maxlength="50000" />
          <v-select v-model="modelId" :items="models" item-title="name" item-value="id" label="Diagramm aus „My Models“" variant="outlined" density="compact" clearable :loading="loadingDiagram" :error-messages="diagramError" hide-details="auto" no-data-text="Keine eigenen Modelle" />
        </v-expansion-panel-text>
      </v-expansion-panel>
    </v-expansion-panels>
    <AgentChat :session="session" :context="() => ({ task, diagram })" :hint="busy ? 'Der Test startet …' : 'Starte den Test, um eine Nachricht zu senden.'" :tool-titles="toolTitles" :step-titles="stepTitles" @closed="refresh" @steps="emit('steps', $event)" />
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import agents, { agentErrorMessage, type AgentSession } from '@/services/agents'
import modelService from '@/services/model/model.service'
import type { Model } from '@/services/api/types/model'
import { normalizeModelSnapshot } from '@/model/ModelSnapshot'
import AgentChat from '../AgentChat.vue'
import { diagramForAgent } from '../agentContext'
import { useSessionPolling } from '../useAgentSession'

/** Conversation with the saved draft. The session ends with the panel. */
defineProps<{ outdated: boolean; toolTitles: Record<string, string>; stepTitles: Record<string, string> }>()
const emit = defineEmits<{ restart: []; close: []; steps: [nodes: string[]] }>()

const session = ref<AgentSession | null>(null)
const starting = ref(false)
const error = ref('')
const busy = computed(() => starting.value || session.value?.status === 'starting')
let closed = false

const task = ref('')
const models = shallowRef<Model[]>([])
const modelId = ref<string | null>(null)
const diagram = shallowRef<object | null>(null)
const loadingDiagram = ref(false)
const diagramError = ref('')

const stop = async () => {
  const current = session.value
  session.value = null
  // Without this request the idle timeout of the orchestrator ends the session.
  if (current && (current.status === 'starting' || current.status === 'active')) await agents.action(current.id, 'stop').catch(() => undefined)
}

const start = async (definitionId: string) => {
  if (starting.value) return
  starting.value = true
  error.value = ''
  try {
    await stop()
    const { data } = await agents.create(definitionId, true)
    session.value = data
    if (closed) await stop()
  } catch (cause) {
    error.value = agentErrorMessage(cause)
  } finally {
    starting.value = false
  }
}
defineExpose({ start })

const refresh = async () => {
  const id = session.value?.id
  if (!id) return
  try {
    const { data } = await agents.get(id)
    if (session.value?.id === id) session.value = data
  } catch (cause) {
    error.value = agentErrorMessage(cause)
  }
}
useSessionPolling(session, refresh, () => {
  error.value = 'Der Test ist nicht rechtzeitig gestartet.'
})

watch(modelId, async (id) => {
  diagram.value = null
  diagramError.value = ''
  const model = models.value.find((entry) => entry.id === id)
  if (!model) return
  loadingDiagram.value = true
  try {
    const { data } = await modelService.getVersion(model, model.latestVersionId)
    if (modelId.value === id) diagram.value = diagramForAgent(normalizeModelSnapshot(data.data, model.name).xml)
  } catch (cause) {
    diagramError.value = agentErrorMessage(cause)
  } finally {
    loadingDiagram.value = false
  }
})

onMounted(async () => {
  try {
    models.value = (await modelService.list(0, 100, { linked: false })).data.items
  } catch (cause) {
    diagramError.value = agentErrorMessage(cause)
  }
})
onBeforeUnmount(() => {
  closed = true
  void stop()
})
</script>

<style scoped>
.test-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
  border: 1px solid rgb(var(--v-theme-on-surface), 0.13);
  border-radius: 16px;
  background: rgb(var(--v-theme-surface));
}

.test-panel__header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 8px 12px 16px;
  border-bottom: 1px solid rgb(var(--v-theme-on-surface), 0.08);
}

.test-panel > .v-alert,
.test-panel > .v-expansion-panels {
  flex: none;
}
</style>
