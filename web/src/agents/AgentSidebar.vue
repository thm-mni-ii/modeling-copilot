<template>
  <div class="agent-sidebar">
    <SidebarPanelHeader v-if="showHeader" title="Agent" />
    <div class="agent-sidebar__controls">
      <v-select v-model="selectedId" :items="sessionItems" label="Sitzung" density="compact" variant="outlined" hide-details no-data-text="Keine Sitzungen" :loading="loadingSessions" />
      <v-switch v-model="includeArchived" label="Archivierte anzeigen" color="primary" density="compact" hide-details />
      <div class="agent-sidebar__create">
        <v-select v-model="newModel" :items="MODELS" label="Modell" density="compact" variant="outlined" hide-details />
        <v-btn color="primary" variant="flat" size="small" prepend-icon="mdi-plus" :loading="creating" :disabled="busy" @click="createSession">Neue Sitzung</v-btn>
      </div>
      <div v-if="selected" class="agent-sidebar__status">
        <v-chip :color="statusInfo.color" :prepend-icon="statusInfo.icon" size="small" label>{{ statusInfo.text }}</v-chip>
        <v-progress-circular v-if="transitional" indeterminate size="16" width="2" aria-label="Wird verarbeitet" />
        <v-btn v-if="selected.status === 'active'" size="small" variant="outlined" prepend-icon="mdi-stop" :disabled="busy" @click="runAction('stop')">Stoppen</v-btn>
        <v-btn v-if="selected.status === 'stopped' || selected.status === 'failed'" size="small" variant="outlined" color="primary" prepend-icon="mdi-play" :disabled="busy" @click="runAction('start')">Fortsetzen</v-btn>
        <v-btn v-if="selected.status === 'stopped' || selected.status === 'failed'" size="small" variant="text" prepend-icon="mdi-archive-outline" :disabled="busy" @click="runAction('archive')">Archivieren</v-btn>
        <v-btn v-if="selected.status === 'archived'" size="small" variant="outlined" prepend-icon="mdi-archive-arrow-up-outline" :disabled="busy" @click="runAction('unarchive')">Wiederherstellen</v-btn>
        <v-btn size="small" variant="text" prepend-icon="mdi-gauge" :aria-expanded="showContext" @click="showContext = !showContext">Kontext</v-btn>
      </div>
      <div v-if="selected?.error" class="agent-sidebar__error" role="alert">{{ selected.error }}</div>
      <div v-if="actionError" class="agent-sidebar__error" role="alert">{{ actionError }}</div>
    </div>

    <AgentContextPanel v-if="showContext" :stats="contextStats" />

    <div ref="transcript" class="agent-sidebar__transcript" role="log" aria-live="polite" aria-label="Verlauf">
      <div v-if="!selected" class="agent-sidebar__hint">Wähle eine Sitzung oder lege eine neue an.</div>
      <template v-for="item in items" :key="item.seq">
        <div v-if="item.kind === 'user'" class="agent-message agent-message--user">{{ item.text }}</div>
        <div v-else-if="item.kind === 'assistant'" class="agent-message agent-message--assistant">{{ item.text }}</div>
        <div v-else-if="item.kind === 'tool'" class="agent-note"><v-icon icon="mdi-wrench-outline" size="12" />{{ item.name }} → {{ item.result ?? '…' }}</div>
        <div v-else class="agent-note agent-note--status"><v-icon icon="mdi-alert-circle-outline" size="12" />{{ item.text }}</div>
      </template>
      <div v-if="draft" class="agent-message agent-message--assistant">{{ draft }}</div>
      <div v-else-if="runState === 'running'" class="agent-note"><v-progress-circular indeterminate size="12" width="2" />Der Agent arbeitet …</div>
    </div>

    <div class="agent-sidebar__input">
      <div v-if="sessionError" class="agent-sidebar__error" role="alert">{{ sessionError }}</div>
      <div v-if="!inputEnabled" class="agent-sidebar__hint">{{ inputHint }}</div>
      <v-textarea v-model="text" label="Nachricht an den Agenten" variant="outlined" density="compact" rows="1" max-rows="5" auto-grow hide-details no-resize :disabled="!inputEnabled" @keydown.enter.exact.prevent="submit" />
      <div class="agent-sidebar__send">
        <v-btn v-if="runState === 'running'" size="small" variant="outlined" color="error" prepend-icon="mdi-close-circle-outline" @click="cancel">Abbrechen</v-btn>
        <v-btn size="small" color="primary" variant="flat" prepend-icon="mdi-send" :disabled="!inputEnabled || !text.trim() || runState === 'running'" @click="submit">Senden</v-btn>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onScopeDispose, ref, watch } from 'vue'
import agents, { agentErrorMessage, type AgentSession, type AgentSessionAction, type AgentSessionStatus } from '@/services/agents'
import SidebarPanelHeader from '@/components/modeling/sidebars/SidebarPanelHeader.vue'
import AgentContextPanel from './AgentContextPanel.vue'
import { useAgentSession } from './useAgentSession'

withDefaults(defineProps<{ showHeader?: boolean }>(), { showHeader: true })

// shortcut: static model list, replace with a catalog endpoint with the definition platform
const MODELS = ['local', 'fake', 'router']
const POLL_INTERVAL_MS = 1500
const POLL_TIMEOUT_MS = 120_000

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
const newModel = ref('local')
const loadingSessions = ref(false)
const creating = ref(false)
const acting = ref(false)
const actionError = ref<string | null>(null)
const text = ref('')
const showContext = ref(false)
const transcript = ref<HTMLElement | null>(null)

const selected = computed(() => sessions.value.find((session) => session.id === selectedId.value) ?? null)
const isActive = computed(() => selected.value?.status === 'active')
const transitional = computed(() => selected.value?.status === 'starting' || selected.value?.status === 'stopping')
const busy = computed(() => creating.value || acting.value || transitional.value)
const statusInfo = computed(() => STATUS_INFO[selected.value?.status ?? 'stopped'])

const formatDate = (value: string) => new Date(value).toLocaleString('de-DE', { dateStyle: 'short', timeStyle: 'short' })
const sessionItems = computed(() => sessions.value.map((session) => ({ title: `${formatDate(session.created_at)} · ${STATUS_INFO[session.status].text}`, value: session.id })))

const { items, draft, runState, connected, error: sessionError, closedReason, contextStats, send, cancel } =useAgentSession(selectedId, isActive)

const inputEnabled = computed(() => isActive.value && connected.value)
const inputHint = computed(() => {
  if (!selected.value) return 'Ohne Sitzung kann keine Nachricht gesendet werden.'
  if (isActive.value) return 'Verbindung wird aufgebaut …'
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
    const { data } = await agents.create(newModel.value)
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

// starting and stopping finish in the orchestrator: poll until the session settles.
let pollTimer: ReturnType<typeof setInterval> | undefined
const stopPolling = () => clearInterval(pollTimer)
watch(
  [selectedId, () => selected.value?.status],
  ([, status]) => {
    stopPolling()
    if (status !== 'starting' && status !== 'stopping') return
    const startedAt = Date.now()
    pollTimer = setInterval(() => {
      if (Date.now() - startedAt > POLL_TIMEOUT_MS) {
        stopPolling()
        actionError.value = 'Die Sitzung hat nicht rechtzeitig reagiert. Bitte später erneut prüfen.'
        return
      }
      void refreshSelected()
    }, POLL_INTERVAL_MS)
  },
  { immediate: true }
)

// The connection learned that the session is no longer active (or gone): take over the real state.
watch(closedReason, (reason) => {
  if (reason === 'not_found') void loadSessions()
  else if (reason) void refreshSelected()
})
watch(includeArchived, loadSessions)
watch(selectedId, () => {
  actionError.value = null
  text.value = ''
})

// Follow new content unless it is not rendered yet.
watch([() => items.value.length, draft, runState], async () => {
  await nextTick()
  if (transcript.value) transcript.value.scrollTop = transcript.value.scrollHeight
})

const submit = () => {
  if (send(text.value)) text.value = ''
}

onMounted(loadSessions)
onScopeDispose(stopPolling)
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

.agent-sidebar__controls,
.agent-sidebar__input {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
}

.agent-sidebar__controls {
  border-bottom: 1px solid rgba(var(--v-theme-outline), 0.1);
}

.agent-sidebar__create {
  display: flex;
  align-items: center;
  gap: 8px;
}

.agent-sidebar__status,
.agent-sidebar__send {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.agent-sidebar__send {
  justify-content: flex-end;
}

.agent-sidebar__transcript {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 8px;
  min-height: 0;
  padding: 12px;
  overflow-y: auto;
}

.agent-sidebar__hint {
  font-size: 12px;
  color: rgba(var(--v-theme-on-surface), 0.6);
}

.agent-sidebar__error {
  font-size: 12px;
  color: rgb(var(--v-theme-error));
}

.agent-message {
  max-width: 90%;
  padding: 6px 10px;
  border-radius: 8px;
  font-size: 13px;
  line-height: 1.4;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.agent-message--user {
  align-self: flex-end;
  background: rgba(var(--v-theme-primary), 0.12);
}

.agent-message--assistant {
  align-self: flex-start;
  background: rgba(var(--v-theme-on-surface), 0.06);
}

.agent-note {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.6);
  overflow-wrap: anywhere;
}

.agent-note--status {
  color: rgb(var(--v-theme-error));
}
</style>
