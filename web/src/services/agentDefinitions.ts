import http from '@/services/api/httpClient'

export type AgentKind = 'agent' | 'deep_agent' | 'flow'

/** Values of a generated form, see SchemaFields.vue. */
export type FormValues = Record<string, unknown>

/** A registered tool or middleware with its configuration. */
export interface AgentBlock {
  name: string
  config: FormValues
}

export type ApprovalDecision = 'approve' | 'edit' | 'reject' | 'respond'
export interface ToolApproval {
  allowed_decisions: ApprovalDecision[]
  description: string
}

export interface ResponseFormat {
  strategy: 'auto' | 'tool' | 'provider'
  json_schema: JsonSchema
}

export interface FileRule {
  operations: ('read' | 'write')[]
  paths: string[]
  mode: 'allow' | 'deny' | 'interrupt'
}

/** Options that only a deep agent knows. */
export interface DeepOptions {
  general_purpose: boolean
  file_tools: string[] | null
  memory: string
  remember: boolean
  permissions: FileRule[]
}

/** What every model loop has: the agent, a subagent and an agent step. */
export interface AgentLoop {
  instructions: string
  model: string | null
  model_settings: FormValues
  tools: AgentBlock[]
  middleware: AgentBlock[]
  interrupt_on: Record<string, ToolApproval>
  response_format: ResponseFormat | null
}

export interface AgentSkill {
  name: string
  description: string
  content: string
}

export interface AgentSubagent extends AgentLoop {
  name: string
  description: string
  skills: string[]
}

export interface StateField {
  name: string
  type: 'text' | 'number' | 'boolean' | 'list' | 'object'
  description: string
  append: boolean
  keep: boolean
}

interface WorkFlowNode {
  id: string
  title: string
  writes: string | null
  next: string[]
  on_error: string | null
  policy: FormValues
}

export interface AgentFlowNode extends WorkFlowNode, AgentLoop {
  type: 'agent'
  harness: 'agent' | 'deep_agent'
  subagents: string[]
  skills: string[]
  deep: DeepOptions
  reads: string[]
}

/** A fixed value, or with `field` the content of a state field. */
export interface ToolArgument {
  field: string | null
  value: unknown
}

export interface ToolFlowNode extends WorkFlowNode {
  type: 'tool'
  tool: AgentBlock | null
  arguments: Record<string, ToolArgument>
}

export interface BranchCondition {
  field: string
  operator: 'equals' | 'not_equals' | 'greater' | 'less' | 'contains' | 'empty' | 'not_empty'
  value: string | number | boolean | null
}

export interface RouterFlowNode {
  type: 'router'
  id: string
  title: string
  decide_by: 'model' | 'rules'
  instructions: string
  model: string | null
  model_settings: FormValues
  reads: string[]
  branches: { name: string; description: string; target: string | null; condition: BranchCondition | null }[]
  fallback: string | null
  max_visits: number
}

export interface InputFlowNode {
  type: 'input'
  id: string
  title: string
  question: string
  writes: string | null
  next: string[]
}

export type FlowNode = AgentFlowNode | ToolFlowNode | RouterFlowNode | InputFlowNode

/** Same shape as `Definition` in agents/src/modeling_agents/definitions.py. */
export interface AgentDefinition extends AgentLoop {
  id: string
  version: number
  title: string
  description: string
  kind: AgentKind
  subagents: AgentSubagent[]
  skills: AgentSkill[]
  deep: DeepOptions
  flow: { entry: string | null; state: StateField[]; nodes: FlowNode[] }
  limits: FormValues
}

/** `where` is `general`, `subagent:<name>`, `skill:<name>`, `state:<name>` or `node:<id>`. */
export interface DefinitionIssue {
  code: string
  where: string
  detail: string
}

export interface AgentVersion {
  version: number
  published_at: string
  published_by: string
}

export interface AgentDefinitionDetail {
  id: string
  draft: AgentDefinition
  revision: number
  active_version: number | null
  unpublished_changes: boolean
  archived: boolean
  updated_at: string
  updated_by: string
  issues: DefinitionIssue[]
  versions: AgentVersion[]
}

export interface PublishedAgent {
  id: string
  version: number
  title: string
  description: string
}

/** Part of JSON Schema that the forms use; `options`, `labels` and `multiline` are our own hints, see registry.py. */
export interface JsonSchema {
  type?: string
  title?: string
  description?: string
  default?: unknown
  enum?: unknown[]
  anyOf?: JsonSchema[]
  items?: JsonSchema
  properties?: Record<string, JsonSchema>
  required?: string[]
  minimum?: number
  maximum?: number
  maxLength?: number
  options?: 'models' | 'tools'
  labels?: string[]
  multiline?: boolean
}

/** A tool or middleware that definitions can use. */
export interface CatalogBlock {
  name: string
  title: string
  summary: string
  /** Title of the MCP server; null: built in. */
  source: string | null
  config_schema: JsonSchema
  input_schema: JsonSchema | null
  multiple: boolean
}

export interface AgentCatalog {
  models: { id: string; name: string | null; context_window: number; available: boolean }[]
  tools: CatalogBlock[]
  middleware: CatalogBlock[]
  schemas: { model_settings: JsonSchema; limits: JsonSchema; policy: JsonSchema }
}

/** Connection to an MCP server; header values refer to secrets such as `${MCP_TOKEN}`. */
export interface McpServer {
  id: string
  title: string
  description: string
  url: string
  transport: 'streamable_http' | 'sse'
  headers: Record<string, string>
  enabled: boolean
}

export interface McpServerDetail extends McpServer {
  revision: number
  tools: { name: string; title: string; summary: string }[]
  refreshed_at: string
  updated_at: string
  updated_by: string
}

const PATH = '/v1/agent-definitions'
const SERVERS = '/v1/agent-mcp-servers'

export default {
  list: () => http.get<AgentDefinitionDetail[]>(PATH),
  published: () => http.get<PublishedAgent[]>(`${PATH}/published`),
  catalog: () => http.get<AgentCatalog>(`${PATH}/catalog`),
  get: (id: string) => http.get<AgentDefinitionDetail>(`${PATH}/${id}`),
  create: (definition: Partial<AgentDefinition>) => http.post<AgentDefinitionDetail>(PATH, { definition }),
  check: (definition: AgentDefinition) => http.post<DefinitionIssue[]>(`${PATH}/check`, { definition }),
  save: (definition: AgentDefinition, revision: number) => http.put<AgentDefinitionDetail>(`${PATH}/${definition.id}/draft`, { definition, revision }),
  publish: (id: string, revision: number) => http.post<AgentDefinitionDetail>(`${PATH}/${id}/publish`, { revision }),
  version: (id: string, version: number) => http.get<AgentDefinition>(`${PATH}/${id}/versions/${version}`),
  activate: (id: string, version: number, revision: number) => http.post<AgentDefinitionDetail>(`${PATH}/${id}/versions/${version}/activate`, { revision }),
  archive: (id: string, archived: boolean, revision: number) => http.post<AgentDefinitionDetail>(`${PATH}/${id}/archived`, { archived, revision }),
  servers: () => http.get<McpServerDetail[]>(SERVERS),
  /** Both also connect to the server and load its tools. */
  connectServer: (server: McpServer) => http.post<McpServerDetail>(SERVERS, { server }),
  saveServer: (server: McpServer, revision: number) => http.put<McpServerDetail>(`${SERVERS}/${server.id}`, { server, revision })
}
