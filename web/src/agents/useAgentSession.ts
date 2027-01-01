import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'
import { useBearerToken } from '@/composables/useBearerToken'
import { renewFeedbacksystemToken } from '@/services/auth/fbsOidc'
import type { ApprovalDecision } from '@/services/agentDefinitions'
import agents, { agentErrorMessage, type AgentAnswer, type AgentEvent, type AgentRequest, type AgentRunContext, type AgentSession } from '@/services/agents'

export type TranscriptItem =
  | { kind: 'user'; seq: number; text: string }
  | { kind: 'assistant'; seq: number; text: string; internal?: boolean }
  | { kind: 'tool'; seq: number; id: string; name: string; args: unknown; result?: string }
  | { kind: 'question'; seq: number; text: string; answer: string }
  | { kind: 'decision'; seq: number; tool: string; decision: ApprovalDecision; text: string }
  /** Structured answer, or in a test what a step wrote into the state. */
  | { kind: 'data'; seq: number; step: string | null; value: unknown }
  /** Verdict of the self-check, only in a test. */
  | { kind: 'evaluation'; seq: number; result: string; text: string }
  | { kind: 'status'; seq: number; text: string }

export interface ContextSnapshot {
  seq: number
  runId: string
  /** Subagent or flow step that made the call; null is the main agent. */
  agent: string | null
  segments: { system: number; tools: number; history: number; tool_results: number }
  used: number
  exact: boolean
  outputTokens: number | null
  contextWindow: number
  free: number
}

export interface ContextStats {
  last: ContextSnapshot | null
  totals: { modelCalls: number; inputTokens: number; outputTokens: number; exactCalls: number }
  lastRun: { calls: number; inputTokens: number; outputTokens: number; exact: boolean } | null
}

export type RunState = 'idle' | 'running' | 'waiting_input'
export type ClosedReason = 'not_active' | 'not_found'

const MAX_RECONNECTS = 3
// Calls that the transcript shows as a question, not as a tool.
const QUESTION_TOOL = 'ask_user'
const ERRORS: Record<string, string> = {
  run_in_progress: 'Der Agent arbeitet noch.',
  waiting_input: 'Der Agent wartet auf deine Antwort.',
  nothing_to_answer: 'Die Frage ist nicht mehr offen.',
  invalid_message: 'Die Nachricht ist ungültig oder zu lang.'
}
const AUTH_FAILED = 4401
const NOT_FOUND = 4404
const NOT_ACTIVE = 4409

/** Owns the live connection and the transcript of one agent session. */
export const useAgentSession = (sessionId: Ref<string | null>, active: Ref<boolean>, context: () => AgentRunContext) => {
  const { bearerToken } = useBearerToken()
  const items = ref<TranscriptItem[]>([])
  /** Text in progress by step: parallel steps of a flow write at the same time. */
  const drafts = ref<Record<string, string>>({})
  const runState = ref<RunState>('idle')
  const requests = ref<AgentRequest[]>([])
  /** Graph nodes that run right now: a step of a flow, or `model` and `tools` of an agent. */
  const activeSteps = ref<{ taskId: string; node: string }[]>([])
  const connected = ref(false)
  const error = ref<string | null>(null)
  const closedReason = ref<ClosedReason | null>(null)
  const snapshots = ref<ContextSnapshot[]>([])

  // Input and output tokens only count where the model reported them (exact snapshots).
  const contextStats = computed<ContextStats>(() => {
    const all = snapshots.value
    const sum = (list: ContextSnapshot[]) => ({
      inputTokens: list.reduce((total, s) => total + (s.exact ? s.used : 0), 0),
      outputTokens: list.reduce((total, s) => total + (s.exact ? (s.outputTokens ?? 0) : 0), 0)
    })
    const latest = all[all.length - 1]
    const last = all.filter((s) => s.agent === null).pop() ?? latest ?? null
    const run = latest ? all.filter((s) => s.runId === latest.runId) : []
    return {
      last,
      totals: { modelCalls: all.length, exactCalls: all.filter((s) => s.exact).length, ...sum(all) },
      lastRun: last ? { calls: run.length, exact: run.every((s) => s.exact), ...sum(run) } : null
    }
  })

  let lastSeq = 0
  let socket: WebSocket | null = null
  let generation = 0
  let attempts = 0
  let tokenRenewed = false
  let retryTimer: ReturnType<typeof setTimeout> | undefined

  const handle = (event: AgentEvent) => {
    const { data } = event
    if (event.seq === null) {
      if (event.type === 'ready') {
        connected.value = true
        attempts = 0
        tokenRenewed = false
        error.value = null
        runState.value = data.run_state
      } else if (event.type === 'step_started') activeSteps.value.push({ taskId: data.task_id, node: data.node })
      else if (event.type === 'message_delta') drafts.value[data.node ?? ''] = (drafts.value[data.node ?? ''] ?? '') + (data.text ?? '')
      else if (event.type === 'error') {
        error.value = ERRORS[data.code] ?? 'Der Agent konnte die Nachricht nicht verarbeiten.'
      }
      return
    }
    // Replay after a reconnect and the history load can overlap: every persisted event counts once.
    if (event.seq <= lastSeq) return
    lastSeq = event.seq
    const seq = event.seq
    switch (event.type) {
      case 'user_message':
        items.value.push({ kind: 'user', seq, text: data.text })
        break
      case 'run_started':
        drafts.value = {}
        error.value = null
        runState.value = 'running'
        break
      case 'session_status':
        runState.value = data.run_state
        break
      case 'step':
        activeSteps.value = activeSteps.value.filter((step) => step.taskId !== data.task_id)
        if (data.state) items.value.push({ kind: 'data', seq, step: data.node, value: data.state })
        break
      case 'evaluation':
        items.value.push({ kind: 'evaluation', seq, result: data.result, text: data.explanation })
        break
      case 'structured_output':
        if (!data.internal) items.value.push({ kind: 'data', seq, step: null, value: data.value })
        break
      case 'input_requested':
        drafts.value = {}
        requests.value = data.requests
        runState.value = 'waiting_input'
        break
      case 'input_received':
        requests.value.forEach((request, index) => {
          const answer: AgentAnswer = data.answers[index]
          if (request.kind === 'question') items.value.push({ kind: 'question', seq, text: request.text, answer: answer.text })
          else items.value.push({ kind: 'decision', seq, tool: request.tool, decision: answer.decision!, text: answer.text })
        })
        requests.value = []
        runState.value = 'running'
        break
      case 'message':
        delete drafts.value[data.node ?? '']
        items.value.push({ kind: 'assistant', seq, text: data.text, internal: data.internal })
        break
      case 'tool_call':
        if (data.name !== QUESTION_TOOL) items.value.push({ kind: 'tool', seq, id: data.id, name: data.name, args: data.args })
        break
      case 'tool_result': {
        const tool = items.value.find((item) => item.kind === 'tool' && item.id === data.tool_call_id)
        if (tool?.kind === 'tool') tool.result = typeof data.content === 'string' ? data.content : JSON.stringify(data.content)
        break
      }
      case 'context_snapshot':
        snapshots.value.push({
          seq,
          runId: data.run_id,
          agent: data.agent ?? null,
          segments: data.segments,
          used: data.used,
          exact: Boolean(data.exact),
          outputTokens: data.output_tokens ?? null,
          contextWindow: data.context_window,
          free: data.free
        })
        break
      case 'run_completed':
      case 'run_cancelled':
      case 'run_failed':
        drafts.value = {}
        requests.value = []
        activeSteps.value = []
        runState.value = 'idle'
        if (event.type === 'run_cancelled') items.value.push({ kind: 'status', seq, text: 'Lauf abgebrochen' })
        if (event.type === 'run_failed') items.value.push({ kind: 'status', seq, text: `Lauf fehlgeschlagen: ${data.error ?? 'unbekannter Fehler'}` })
        break
    }
  }

  const disconnect = () => {
    generation++
    clearTimeout(retryTimer)
    socket?.close()
    socket = null
    connected.value = false
    runState.value = 'idle'
    activeSteps.value = []
    drafts.value = {}
  }

  const reset = () => {
    items.value = []
    requests.value = []
    snapshots.value = []
    lastSeq = 0
    attempts = 0
    tokenRenewed = false
    error.value = null
    closedReason.value = null
  }

  const connect = () => {
    const id = sessionId.value
    if (!id) return
    const current = generation
    const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${scheme}://${window.location.host}/api/v1/agent-sessions/${id}/ws?after_seq=${lastSeq}`)
    socket = ws
    ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token: bearerToken.value }))
    ws.onmessage = (message) => {
      if (current !== generation) return
      try {
        handle(JSON.parse(message.data))
      } catch {
        // A malformed frame must not take the connection down.
      }
    }
    ws.onclose = async (event) => {
      if (current !== generation) return
      socket = null
      connected.value = false
      drafts.value = {}
      if (event.code === NOT_ACTIVE || event.code === NOT_FOUND) {
        closedReason.value = event.code === NOT_ACTIVE ? 'not_active' : 'not_found'
        return
      }
      if (event.code === AUTH_FAILED) {
        // One renewal per failure streak, then the user has to sign in again.
        if (tokenRenewed || !(await renewFeedbacksystemToken()) || current !== generation) {
          if (current === generation) error.value = 'Anmeldung abgelaufen'
          return
        }
        tokenRenewed = true
        connect()
        return
      }
      if (!active.value) return
      if (attempts >= MAX_RECONNECTS) {
        error.value = 'Verbindung zum Agenten verloren'
        return
      }
      retryTimer = setTimeout(connect, 1000 * 2 ** attempts++)
    }
  }

  const loadHistory = async (id: string) => {
    const current = generation
    try {
      const { data } = await agents.events(id, lastSeq)
      if (current !== generation) return
      data.forEach(handle)
      // Nothing runs in a session without a connection.
      runState.value = 'idle'
    } catch (cause) {
      if (current === generation) error.value = agentErrorMessage(cause)
    }
  }

  watch(
    [sessionId, active],
    ([id, isActive], [previousId]) => {
      disconnect()
      if (id !== previousId) reset()
      closedReason.value = null
      if (!id) return
      if (isActive) connect()
      else void loadHistory(id)
    },
    { immediate: true }
  )

  const send = (text: string) => {
    const message = text.trim()
    if (!message || !connected.value || runState.value !== 'idle' || !socket) return false
    socket.send(JSON.stringify({ type: 'message', data: { text: message, context: context() } }))
    runState.value = 'running'
    return true
  }

  /** One answer per open request, in the same order. */
  const answer = (answers: AgentAnswer[]) => {
    if (!connected.value || runState.value !== 'waiting_input' || !socket) return
    socket.send(JSON.stringify({ type: 'resume', data: { answers, context: context() } }))
  }

  const cancel = () => {
    if (connected.value && runState.value !== 'idle') socket?.send(JSON.stringify({ type: 'cancel' }))
  }

  onScopeDispose(() => {
    disconnect()
  })

  return { items, drafts, runState, requests, activeSteps, connected, error, closedReason, contextStats, send, answer, cancel }
}

const POLL_INTERVAL_MS = 1500
const POLL_TIMEOUT_MS = 120_000

/** Starting and stopping finish in the orchestrator: poll until the session settles. */
export const useSessionPolling = (session: Ref<AgentSession | null>, refresh: () => Promise<void>, onTimeout: () => void) => {
  let timer: ReturnType<typeof setInterval> | undefined
  const stop = () => clearInterval(timer)
  watch(
    [() => session.value?.id, () => session.value?.status],
    ([, status]) => {
      stop()
      if (status !== 'starting' && status !== 'stopping') return
      const startedAt = Date.now()
      timer = setInterval(() => {
        if (Date.now() - startedAt > POLL_TIMEOUT_MS) {
          stop()
          onTimeout()
        } else void refresh()
      }, POLL_INTERVAL_MS)
    },
    { immediate: true }
  )
  onScopeDispose(stop)
}
