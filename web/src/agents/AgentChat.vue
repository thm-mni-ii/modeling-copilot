<template>
  <div class="agent-chat">
    <div ref="transcript" class="agent-chat__transcript" role="log" aria-live="polite" aria-label="Verlauf">
      <template v-for="(item, index) in items" :key="index">
        <div v-if="item.kind === 'user'" class="agent-message agent-message--user">{{ item.text }}</div>
        <div v-else-if="item.kind === 'assistant'" class="agent-message agent-message--assistant" :class="{ 'agent-message--internal': item.internal }">
          <div v-if="item.internal" class="agent-message__label">Internes Ergebnis, für Nutzende nicht sichtbar</div>
          {{ item.text }}
        </div>
        <template v-else-if="item.kind === 'question'">
          <div class="agent-message agent-message--assistant">{{ item.text }}</div>
          <div class="agent-message agent-message--user">{{ item.answer }}</div>
        </template>
        <div v-else-if="item.kind === 'decision'" class="agent-note"><v-icon :icon="item.decision === 'reject' ? 'mdi-close' : 'mdi-check'" size="12" />{{ toolTitle(item.tool) }}: {{ DECISION_RESULT[item.decision] }}{{ item.text ? ` (${item.text})` : '' }}</div>
        <details v-else-if="item.kind === 'tool'" class="agent-tool">
          <summary class="agent-note"><v-icon icon="mdi-wrench-outline" size="12" />{{ toolTitle(item.name) }}<v-icon v-if="item.result !== undefined" icon="mdi-check" size="12" aria-label="fertig" /></summary>
          <pre>{{ JSON.stringify(item.args, null, 2) }}</pre>
          <pre v-if="item.result !== undefined">{{ item.result }}</pre>
        </details>
        <details v-else-if="item.kind === 'data'" class="agent-tool" :open="!item.step">
          <summary class="agent-note"><v-icon icon="mdi-database-outline" size="12" />{{ item.step ? `Zustand nach „${stepTitles?.[item.step] ?? item.step}“` : 'Strukturierte Antwort' }}</summary>
          <pre>{{ JSON.stringify(item.value, null, 2) }}</pre>
        </details>
        <div v-else-if="item.kind === 'evaluation'" class="agent-note"><v-icon icon="mdi-clipboard-check-outline" size="12" />Selbstprüfung: {{ EVALUATION[item.result] ?? item.result }}. {{ item.text }}</div>
        <div v-else class="agent-note agent-note--status"><v-icon icon="mdi-alert-circle-outline" size="12" />{{ item.text }}</div>
      </template>
      <div v-for="(partial, node) in drafts" :key="node" class="agent-message agent-message--assistant">{{ partial }}</div>
      <div v-if="runState === 'running' && !Object.keys(drafts).length" class="agent-note"><v-progress-circular indeterminate size="12" width="2" />Der Agent arbeitet …</div>
      <v-card v-if="runState === 'waiting_input' && requests.length" variant="outlined" class="agent-request">
        <v-form :disabled="!connected" @submit.prevent="submitAnswers">
          <div v-for="(request, index) in requests" :key="index" class="agent-request__entry">
            <template v-if="request.kind === 'question'">
              <strong>{{ request.text }}</strong>
              <v-textarea v-model="answers[index].text" label="Deine Antwort" variant="outlined" density="compact" rows="1" max-rows="5" auto-grow hide-details @keydown.enter.exact.prevent="submitAnswers" />
            </template>
            <template v-else>
              <strong>Darf der Agent „{{ toolTitle(request.tool) }}“ ausführen?</strong>
              <span v-if="request.text">{{ request.text }}</span>
              <pre v-if="Object.keys(request.args).length && answers[index].decision !== 'edit'">{{ JSON.stringify(request.args, null, 2) }}</pre>
              <v-chip-group v-model="answers[index].decision" mandatory column selected-class="text-primary" :aria-label="`Entscheidung zu ${toolTitle(request.tool)}`">
                <v-chip v-for="option in DECISIONS.filter((entry) => request.decisions.includes(entry.value))" :key="option.value" :value="option.value" size="small" variant="outlined" filter>{{ option.title }}</v-chip>
              </v-chip-group>
              <v-textarea v-if="answers[index].decision === 'edit'" v-model="edits[index]" label="Neue Argumente (JSON)" variant="outlined" density="compact" rows="3" auto-grow :error-messages="parseArgs(edits[index]) ? '' : 'Kein gültiges JSON-Objekt'" />
              <v-text-field v-if="answers[index].decision === 'reject'" v-model="answers[index].text" label="Grund (optional)" variant="outlined" density="compact" hide-details />
              <v-textarea v-if="answers[index].decision === 'respond'" v-model="answers[index].text" label="Antwort statt des Werkzeugs" variant="outlined" density="compact" rows="2" auto-grow hide-details />
            </template>
          </div>
          <div class="agent-chat__actions">
            <v-btn size="small" variant="text" :disabled="!connected" @click="cancel">Abbrechen</v-btn>
            <v-btn type="submit" size="small" color="primary" variant="flat" :disabled="!connected || !answersComplete">Weiter</v-btn>
          </div>
        </v-form>
      </v-card>
    </div>

    <AgentContextPanel v-if="showContext" :stats="contextStats" />

    <div class="agent-chat__input">
      <div v-if="error" class="agent-chat__error" role="alert">{{ error }}</div>
      <div v-if="!enabled" class="agent-chat__hint">{{ isActive ? 'Verbindung wird aufgebaut …' : hint }}</div>
      <v-textarea v-model="text" label="Nachricht an den Agenten" variant="outlined" density="compact" rows="1" max-rows="5" auto-grow hide-details no-resize :disabled="!enabled || runState === 'waiting_input'" @keydown.enter.exact.prevent="submit" />
      <div class="agent-chat__actions">
        <v-btn size="small" variant="text" prepend-icon="mdi-gauge" :aria-expanded="showContext" @click="showContext = !showContext">Kontext</v-btn>
        <v-spacer />
        <v-btn v-if="runState === 'running'" size="small" variant="outlined" color="error" prepend-icon="mdi-close-circle-outline" @click="cancel">Abbrechen</v-btn>
        <v-btn size="small" color="primary" variant="flat" prepend-icon="mdi-send" :disabled="!enabled || !text.trim() || runState !== 'idle'" @click="submit">Senden</v-btn>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { ApprovalDecision } from '@/services/agentDefinitions'
import type { AgentAnswer, AgentRunContext, AgentSession } from '@/services/agents'
import AgentContextPanel from './AgentContextPanel.vue'
import { DECISIONS } from './editor/agentDefinition'
import { useAgentSession, type ClosedReason } from './useAgentSession'

/** Conversation with one session, for learners in the model editor and for tests in the agent editor. */
const props = defineProps<{ session: AgentSession | null; context: () => AgentRunContext; hint: string; toolTitles?: Record<string, string>; stepTitles?: Record<string, string> }>()
const emit = defineEmits<{ closed: [reason: ClosedReason]; steps: [nodes: string[]] }>()

const TOOL_TITLES: Record<string, string> = { get_diagram: 'Diagramm lesen', get_task: 'Aufgabe lesen', get_current_time: 'Uhrzeit', load_skill: 'Skill laden', task: 'Subagent beauftragen', write_todos: 'Plan aktualisieren' }
const toolTitle = (name: string) => props.toolTitles?.[name] ?? TOOL_TITLES[name] ?? name

const sessionId = computed(() => props.session?.id ?? null)
const isActive = computed(() => props.session?.status === 'active')
const { items, drafts, runState, requests, activeSteps, connected, error, closedReason, contextStats, send, answer, cancel } = useAgentSession(sessionId, isActive, () => props.context())

const text = ref('')
const showContext = ref(false)
const transcript = ref<HTMLElement | null>(null)
const answers = ref<AgentAnswer[]>([])
const edits = ref<string[]>([])
const DECISION_RESULT: Record<ApprovalDecision, string> = { approve: 'erlaubt', edit: 'mit geänderten Argumenten erlaubt', reject: 'abgelehnt', respond: 'selbst beantwortet' }
const EVALUATION: Record<string, string> = { satisfied: 'erfüllt', needs_revision: 'Nachbesserung verlangt', max_iterations_reached: 'nicht erfüllt, Höchstzahl erreicht', failed: 'nicht prüfbar', grader_error: 'fehlgeschlagen' }
const parseArgs = (json: string): Record<string, unknown> | null => {
  try {
    const value = JSON.parse(json)
    return value && typeof value === 'object' && !Array.isArray(value) ? value : null
  } catch {
    return null
  }
}
const enabled = computed(() => isActive.value && connected.value)
const answersComplete = computed(() =>
  requests.value.every((request, index) => {
    const { text = '', decision } = answers.value[index] ?? {}
    if (request.kind === 'question' || decision === 'respond') return !!text.trim()
    return decision === 'edit' ? !!parseArgs(edits.value[index]) : !!decision
  })
)

const submit = () => {
  if (send(text.value)) text.value = ''
}
const submitAnswers = () => {
  if (!answersComplete.value) return
  answer(
    answers.value.map(({ text, decision }, index) => {
      if (requests.value[index].kind === 'question') return { text }
      return { decision, text: decision === 'reject' || decision === 'respond' ? text : '', ...(decision === 'edit' ? { args: parseArgs(edits.value[index])! } : {}) }
    })
  )
}

watch(
  requests,
  (open) => {
    answers.value = open.map(() => ({ text: '' }))
    edits.value = open.map((request) => (request.kind === 'approval' ? JSON.stringify(request.args, null, 2) : ''))
  },
  { immediate: true, flush: 'sync' }
)
watch(closedReason, (reason) => reason && emit('closed', reason))
watch(activeSteps, (steps) => emit('steps', steps.map((step) => step.node)), { deep: true })
watch(sessionId, () => (text.value = ''))
// Follow new content once it is rendered.
watch([() => items.value.length, () => Object.values(drafts.value).join(''), runState], async () => {
  await nextTick()
  if (transcript.value) transcript.value.scrollTop = transcript.value.scrollHeight
})
</script>

<style scoped>
.agent-chat {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
}

.agent-chat__transcript {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 8px;
  min-height: 0;
  padding: 12px;
  overflow-y: auto;
}

.agent-chat__input {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
}

.agent-chat__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
}

.agent-chat__hint {
  font-size: 12px;
  color: rgba(var(--v-theme-on-surface), 0.6);
}

.agent-chat__error {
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

.agent-message--internal {
  background: none;
  border: 1px dashed rgba(var(--v-theme-on-surface), 0.3);
}

.agent-message__label {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.6);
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

.agent-tool summary {
  cursor: pointer;
}

.agent-chat pre {
  max-height: 200px;
  margin: 4px 0 0;
  padding: 6px 8px;
  overflow: auto;
  border-radius: 6px;
  background: rgba(var(--v-theme-on-surface), 0.04);
  font-size: 11px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.agent-request {
  flex: none;
  padding: 12px;
  border-color: rgb(var(--v-theme-primary));
}

.agent-request__entry {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 12px;
  font-size: 13px;
}
</style>
