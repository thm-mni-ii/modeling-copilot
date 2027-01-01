<template>
  <div class="agent-sidebar">
    <SidebarPanelHeader v-if="showHeader" title="Agent" />
    <div class="agent-sidebar__controls">
      <v-select v-model="selectedId" :items="sessionItems" label="Sitzung" density="compact" variant="outlined" hide-details no-data-text="Keine Sitzungen" :loading="loadingSessions" />
      <v-switch v-model="includeArchived" label="Archivierte anzeigen" color="primary" density="compact" hide-details />
      <div class="agent-sidebar__create">
        <v-select v-model="newAgent" :items="published" item-title="title" item-value="id" label="Agent" density="compact" variant="outlined" hide-details no-data-text="Kein Agent veröffentlicht" />
        <v-btn color="primary" variant="flat" size="small" prepend-icon="mdi-plus" :loading="creating" :disabled="busy || !newAgent" @click="createSession">Neue Sitzung</v-btn>
      </div>
      <div v-if="selected" class="agent-sidebar__status">
        <v-chip :color="statusInfo.color" :prepend-icon="statusInfo.icon" size="small" label>{{ statusInfo.text }}</v-chip>
        <v-progress-circular v-if="transitional" indeterminate size="16" width="2" aria-label="Wird verarbeitet" />
        <v-btn v-if="selected.status === 'active'" size="small" variant="outlined" prepend-icon="mdi-stop" :disabled="busy" @click="runAction('stop')">Stoppen</v-btn>
        <v-btn v-if="selected.status === 'stopped' || selected.status === 'failed'" size="small" variant="outlined" color="primary" prepend-icon="mdi-play" :disabled="busy" @click="runAction('start')">Fortsetzen</v-btn>
        <v-btn v-if="selected.status === 'stopped' || selected.status === 'failed'" size="small" variant="text" prepend-icon="mdi-archive-outline" :disabled="busy" @click="runAction('archive')">Archivieren</v-btn>
        <v-btn v-if="selected.status === 'archived'" size="small" variant="outlined" prepend-icon="mdi-archive-arrow-up-outline" :disabled="busy" @click="runAction('unarchive')">Wiederherstellen</v-btn>
      </div>
      <div v-if="selected?.error" class="agent-sidebar__error" role="alert">{{ selected.error }}</div>
      <div v-if="actionError" class="agent-sidebar__error" role="alert">{{ actionError }}</div>
    </div>

    <AgentChat :session="selected" :context="runContext" :hint="inputHint" @closed="onClosed" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import agents, { agentErrorMessage, type AgentSession, type AgentSessionAction, type AgentSessionStatus } from '@/services/agents'
import agentDefinitions, { type PublishedAgent } from '@/services/agentDefinitions'
import SidebarPanelHeader from '@/components/modeling/sidebars/SidebarPanelHeader.vue'
import { useModelWorkspaceStore } from '@/stores/modelWorkspace'
import { plainText } from '@/utils/taskGuide'
import AgentChat from './AgentChat.vue'
import { diagramForAgent } from './agentContext'
import { useSessionPolling, type ClosedReason } from './useAgentSession'

withDefaults(defineProps<{ showHeader?: boolean }>(), { showHeader: true })

const workspace = useModelWorkspaceStore()

const STATUS_INFO: Record<AgentSessionStatus, { text: string; color: string; icon: string }> = {
  starting: { text: 'Startet …', color: 'info', icon: 'mdi-progress-clock' },
  active: { text: 'Aktiv', color: 'success', icon: 'mdi-check-circle-outline' },
  stopping: { text: 'Stoppt …', color: 'info', icon: 'mdi-progress-clock' },
  stopped: { text: 'Gestoppt', color: 'secondary', icon: 'mdi-stop-circle-outline' },
  archived: { text: 'Archiviert', color: 'secondary', icon: 'mdi-archive-outline' },
  failed: { text: 'Fehler', color: 'error', icon: 'mdi-alert-circle-outline' }
}

const sessions = ref<AgentSession[]>([])
const selectedId = ref<string | null>(null)
const includeArchived = ref(false)
const published = ref<PublishedAgent[]>([])
const newAgent = ref<string | null>(null)
const loadingSessions = ref(false)
const creating = ref(false)
const acting = ref(false)
const actionError = ref<string | null>(null)

const selected = computed(() => sessions.value.find((session) => session.id === selectedId.value) ?? null)
const transitional = computed(() => selected.value?.status === 'starting' || selected.value?.status === 'stopping')
const busy = computed(() => creating.value || acting.value || transitional.value)
const statusInfo = computed(() => STATUS_INFO[selected.value?.status ?? 'stopped'])

const formatDate = (value: string) => new Date(value).toLocaleString('de-DE', { dateStyle: 'short', timeStyle: 'short' })
const sessionItems = computed(() => sessions.value.map((session) => ({ title: `${session.definition.title || session.definition.id} · ${formatDate(session.created_at)} · ${STATUS_INFO[session.status].text}`, value: session.id })))

// The agent sees the open model with its unsaved changes.
const runContext = () => ({ task: plainText(workspace.taskVersion?.data.contentHtml ?? null), diagram: workspace.data.xml ? diagramForAgent(workspace.data.xml) : null })

const inputHint = computed(() => {
  if (!selected.value) return 'Ohne Sitzung kann keine Nachricht gesendet werden.'
  return transitional.value ? 'Die Sitzung wird gerade gewechselt.' : 'Die Sitzung ist nicht aktiv. Setze sie fort, um Nachrichten zu senden.'
})

const replaceSession = (session: AgentSession) => {
  const index = sessions.value.findIndex((entry) => entry.id === session.id)
  if (index >= 0) sessions.value.splice(index, 1, session)
  else sessions.value.unshift(session)
}

const loadSessions = async () => {
  loadingSessions.value = true
  try {
    const { data } = await agents.list(includeArchived.value)
    sessions.value = [...data].sort((a, b) => b.created_at.localeCompare(a.created_at))
    if (!sessions.value.some((session) => session.id === selectedId.value)) selectedId.value = sessions.value[0]?.id ?? null
  } catch (cause) {
    actionError.value = agentErrorMessage(cause)
  } finally {
    loadingSessions.value = false
  }
}

const refreshSelected = async () => {
  if (!selectedId.value) return
  try {
    replaceSession((await agents.get(selectedId.value)).data)
  } catch (cause) {
    actionError.value = agentErrorMessage(cause)
  }
}

const createSession = async () => {
  creating.value = true
  actionError.value = null
  try {
    const { data } = await agents.create(newAgent.value!)
    replaceSession(data)
    selectedId.value = data.id
  } catch (cause) {
    actionError.value = agentErrorMessage(cause)
  } finally {
    creating.value = false
  }
}

const runAction = async (action: AgentSessionAction) => {
  if (!selectedId.value) return
  acting.value = true
  actionError.value = null
  try {
    replaceSession((await agents.action(selectedId.value, action)).data)
    // Archiving and restoring change which sessions the list shows.
    if (action === 'archive' || action === 'unarchive') await loadSessions()
  } catch (cause) {
    actionError.value = agentErrorMessage(cause)
  } finally {
    acting.value = false
  }
}

useSessionPolling(selected, refreshSelected, () => {
  actionError.value = 'Die Sitzung hat nicht rechtzeitig reagiert. Bitte später erneut prüfen.'
})

const loadPublished = async () => {
  try {
    published.value = (await agentDefinitions.published()).data
    newAgent.value ??= published.value[0]?.id ?? null
  } catch (cause) {
    actionError.value = agentErrorMessage(cause)
  }
}

// The connection learned that the session is no longer active (or gone): take over the real state.
const onClosed = (reason: ClosedReason) => void (reason === 'not_found' ? loadSessions() : refreshSelected())
watch(includeArchived, loadSessions)
watch(selectedId, () => {
  actionError.value = null
})

onMounted(() => Promise.all([loadSessions(), loadPublished()]))
</script>

<style scoped>
.agent-sidebar {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
  background: #ffffff;
  overflow: hidden;
}

.agent-sidebar__controls {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border-bottom: 1px solid rgba(var(--v-theme-outline), 0.1);
}

.agent-sidebar__create {
  display: flex;
  align-items: center;
  gap: 8px;
}

.agent-sidebar__status {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.agent-sidebar__error {
  font-size: 12px;
  color: rgb(var(--v-theme-error));
}
</style>
