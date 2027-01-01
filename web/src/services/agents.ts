import http from '@/services/api/httpClient'
import type { AgentKind, ApprovalDecision } from '@/services/agentDefinitions'

export type AgentSessionStatus = 'starting' | 'active' | 'stopping' | 'stopped' | 'archived' | 'failed'
export type AgentSessionAction = 'start' | 'stop' | 'archive' | 'unarchive'

export interface AgentSession {
  id: string
  owner_id: string
  status: AgentSessionStatus
  /** Version 0 is a test of a saved draft. */
  definition: { id: string; version: number; title: string; kind: AgentKind; model: string }
  definition_hash: string
  error: string | null
  created_at: string
  updated_at: string
  last_activity_at: string | null
}

/** What the agent's tools can read; sent with every message. */
export interface AgentRunContext {
  task: string
  diagram: object | null
}

/** Something a waiting run needs from the user. */
export type AgentRequest = { interrupt_id: string; kind: 'question'; text: string } | { interrupt_id: string; kind: 'approval'; tool: string; text: string; args: Record<string, unknown>; decisions: ApprovalDecision[] }

/** Questions take `text`. Approvals take a `decision`: `edit` with `args`, `respond` with `text`, `reject` with an optional reason. */
export interface AgentAnswer {
  decision?: ApprovalDecision
  text: string
  args?: Record<string, unknown>
}

/** Event envelope: transient events carry `seq: null`, persisted ones a gap-free sequence number. */
export interface AgentEvent {
  v: number
  type: string
  seq: number | null
  ts: string
  data: Record<string, any>
}

/** API errors are `{code, message}`; fall back to the transport error. */
export const agentErrorMessage = (error: unknown) => (error as { response?: { data?: { message?: string } } }).response?.data?.message ?? (error as Error).message

export default {
  list: (includeArchived = false) => http.get<AgentSession[]>('/v1/agent-sessions', { params: { include_archived: includeArchived } }),
  get: (id: string) => http.get<AgentSession>(`/v1/agent-sessions/${id}`),
  create: (definitionId: string, test = false) => http.post<AgentSession>('/v1/agent-sessions', { definition_id: definitionId, test }),
  action: (id: string, action: AgentSessionAction) => http.post<AgentSession>(`/v1/agent-sessions/${id}/${action}`),
  events: (id: string, afterSeq = 0) => http.get<AgentEvent[]>(`/v1/agent-sessions/${id}/events`, { params: { after_seq: afterSeq } })
}
