import http from '@/services/api/httpClient'

export type AgentSessionStatus = 'starting' | 'active' | 'stopping' | 'stopped' | 'archived' | 'failed'
export type AgentSessionAction = 'start' | 'stop' | 'archive' | 'unarchive'

export interface AgentSession {
  id: string
  owner_id: string
  status: AgentSessionStatus
  definition: { id: string; version: number; model: string; [key: string]: unknown }
  definition_hash: string
  error: string | null
  created_at: string
  updated_at: string
  last_activity_at: string | null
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
  create: (modelId?: string) => http.post<AgentSession>('/v1/agent-sessions', modelId ? { model_id: modelId } : {}),
  action: (id: string, action: AgentSessionAction) => http.post<AgentSession>(`/v1/agent-sessions/${id}/${action}`),
  events: (id: string, afterSeq = 0) => http.get<AgentEvent[]>(`/v1/agent-sessions/${id}/events`, { params: { after_seq: afterSeq } })
}
