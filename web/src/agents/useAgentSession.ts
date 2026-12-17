import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'
import { useBearerToken } from '@/composables/useBearerToken'
import { renewFeedbacksystemToken } from '@/services/auth/fbsOidc'
import agents, { agentErrorMessage, type AgentEvent } from '@/services/agents'

export type TranscriptItem =
  | { kind: 'user'; seq: number; text: string }
  | { kind: 'assistant'; seq: number; text: string }
  | { kind: 'tool'; seq: number; id: string; name: string; args: unknown; result?: string }
  | { kind: 'status'; seq: number; text: string }

export interface ContextSnapshot {
  seq: number
  runId: string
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

export type RunState = 'idle' | 'running'
export type ClosedReason = 'not_active' | 'not_found'

const MAX_RECONNECTS = 3
const AUTH_FAILED = 4401
const NOT_FOUND = 4404
const NOT_ACTIVE = 4409

/** Owns the live connection and the transcript of one agent session. */
export const useAgentSession = (sessionId: Ref<string | null>, active: Ref<boolean>) => {
  const { bearerToken } = useBearerToken()
  const items = ref<TranscriptItem[]>([])
  const draft = ref('')
  const runState = ref<RunState>('idle')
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
    const last = all[all.length - 1] ?? null
    const run = last ? all.filter((s) => s.runId === last.runId) : []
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
        runState.value = data.run_state === 'running' ? 'running' : 'idle'
      } else if (event.type === 'message_delta') draft.value += data.text ?? ''
      else if (event.type === 'error') error.value = String(data.code ?? 'error')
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
        draft.value = ''
        runState.value = 'running'
        break
      case 'session_status':
        runState.value = data.run_state === 'running' ? 'running' : 'idle'
        break
      case 'message':
        draft.value = ''
        items.value.push({ kind: 'assistant', seq, text: data.text })
        break
      case 'tool_call':
        items.value.push({ kind: 'tool', seq, id: data.id, name: data.name, args: data.args })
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
        draft.value = ''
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
    draft.value = ''
  }

  const reset = () => {
    items.value = []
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
      draft.value = ''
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
    socket.send(JSON.stringify({ type: 'message', data: { text: message } }))
    runState.value = 'running'
    return true
  }

  const cancel = () => {
    if (connected.value && runState.value === 'running') socket?.send(JSON.stringify({ type: 'cancel' }))
  }

  onScopeDispose(() => {
    disconnect()
  })

  return { items, draft, runState, connected, error, closedReason, contextStats, send, cancel }
}
