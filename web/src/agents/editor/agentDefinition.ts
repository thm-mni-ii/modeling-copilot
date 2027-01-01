import type { AgentBlock, AgentDefinition, AgentKind, AgentLoop, AgentSkill, AgentSubagent, ApprovalDecision, DeepOptions, DefinitionIssue, FlowNode, StateField } from '@/services/agentDefinitions'

export const AGENT_KINDS: { value: AgentKind; icon: string; title: string; hint: string }[] = [
  { value: 'agent', icon: 'mdi-robot-outline', title: 'Agent', hint: 'Ein Modell antwortet und nutzt dabei Werkzeuge. Passt für die meisten Fälle. (LangChain)' },
  { value: 'deep_agent', icon: 'mdi-file-tree-outline', title: 'Deep Agent', hint: 'Plant mehrere Schritte und gibt Teilaufgaben an Subagenten ab. Braucht mehr Modellaufrufe und Zeit. (Deep Agents)' },
  { value: 'flow', icon: 'mdi-sitemap-outline', title: 'Ablauf', hint: 'Du legst die Schritte, Verzweigungen und Rückfragen selbst fest. (LangGraph)' }
]
export const kindOf = (kind: AgentKind) => AGENT_KINDS.find((entry) => entry.value === kind)!

export const NODE_TYPES: Record<FlowNode['type'], { icon: string; title: string; hint: string }> = {
  agent: { icon: 'mdi-robot-outline', title: 'Agent', hint: 'Ein Modell arbeitet mit eigener Anweisung und eigenen Werkzeugen' },
  tool: { icon: 'mdi-wrench-outline', title: 'Werkzeug', hint: 'Ruft ein Werkzeug direkt auf, ohne Modell' },
  router: { icon: 'mdi-source-branch', title: 'Verzweigung', hint: 'Ein Modell oder feste Regeln wählen den nächsten Schritt' },
  input: { icon: 'mdi-account-question-outline', title: 'Rückfrage', hint: 'Der Ablauf wartet auf eine Antwort' }
}
export const nodeTitle = (node: FlowNode) => node.title || NODE_TYPES[node.type].title

/** What the editor shows on the right: `general` or an entry of one of the lists. */
export type Selection = { section: 'general' } | { section: 'node' | 'state' | 'subagent' | 'skill'; index: number }
export const selectionKey = (selection: Selection) => (selection.section === 'general' ? 'general' : `${selection.section}:${selection.index}`)

/** Names reach the model and the graph, so the server accepts only this form. */
export const slug = (text: string, maxLength = 40, separator: '-' | '_' = '-') =>
  text
    .toLowerCase()
    .replace(/ä/g, 'ae')
    .replace(/ö/g, 'oe')
    .replace(/ü/g, 'ue')
    .replace(/ß/g, 'ss')
    .replace(/[^a-z0-9]+/g, separator)
    .replace(/^[^a-z]+/, '')
    .slice(0, maxLength)
    .replace(/[-_]+$/, '')

export const freeName = (base: string, taken: string[], separator: '-' | '_' = '-') => {
  if (!taken.includes(base)) return base
  let number = 2
  while (taken.includes(`${base}${separator}${number}`)) number++
  return `${base}${separator}${number}`
}

const newLoop = (): AgentLoop => ({ instructions: '', model: null, model_settings: {}, tools: [], middleware: [], interrupt_on: {}, response_format: null })
const newDeep = (): DeepOptions => ({ general_purpose: true, file_tools: null, memory: '', remember: false, permissions: [] })

export const newNode = (type: FlowNode['type'], definition: AgentDefinition): FlowNode => {
  const id = freeName({ agent: 'agent', tool: 'tool', router: 'branch', input: 'question' }[type], definition.flow.nodes.map((node) => node.id))
  const work = { id, title: '', writes: null, next: [], on_error: null, policy: {} }
  if (type === 'input') return { type, id, title: '', question: '', writes: null, next: [] }
  if (type === 'tool') return { type, ...work, tool: null, arguments: {} }
  if (type === 'router') return { type, id, title: '', decide_by: 'model', instructions: '', model: null, model_settings: {}, reads: [], branches: [], fallback: null, max_visits: 3 }
  return { type, ...work, ...newLoop(), harness: 'agent', subagents: [], skills: [], deep: newDeep(), reads: [] }
}
export const newSubagent = (definition: AgentDefinition): AgentSubagent => ({ name: freeName('helper', definition.subagents.map((entry) => entry.name)), description: '', skills: [], ...newLoop() })
export const newSkill = (definition: AgentDefinition): AgentSkill => ({ name: freeName('skill', definition.skills.map((entry) => entry.name)), description: '', content: '' })
export const newStateField = (definition: AgentDefinition): StateField => ({ name: freeName('result', definition.flow.state.map((entry) => entry.name), '_'), type: 'text', description: '', append: false, keep: false })

export const STATE_TYPES: { value: StateField['type']; title: string }[] = [
  { value: 'text', title: 'Text' },
  { value: 'number', title: 'Zahl' },
  { value: 'boolean', title: 'Ja/Nein' },
  { value: 'list', title: 'Liste' },
  { value: 'object', title: 'Objekt' }
]
/** Readable in every step without a state field of its own. */
const PLATFORM_FIELDS = [
  { value: 'user_message', title: 'Letzte Nachricht' },
  { value: 'task', title: 'Aufgabentext' },
  { value: 'diagram', title: 'Diagramm' }
]
/** What a step can read: platform data, state fields, and the values inside a structured result. */
export const readableFields = (definition: AgentDefinition) => [
  ...PLATFORM_FIELDS,
  ...definition.flow.state.flatMap((field) => {
    const writers = field.append ? [] : definition.flow.nodes.filter((node) => node.type === 'agent' && node.writes === field.name)
    const inner = writers.flatMap((node) => Object.entries((node.type === 'agent' && node.response_format?.json_schema.properties) || {}))
    return [{ value: field.name, title: field.name }, ...new Map(inner.map(([name]) => [name, { value: `${field.name}.${name}`, title: `${field.name} › ${name}` }])).values()]
  })
]

export const DECISIONS: { value: ApprovalDecision; title: string }[] = [
  { value: 'approve', title: 'Erlauben' },
  { value: 'edit', title: 'Argumente ändern' },
  { value: 'reject', title: 'Ablehnen' },
  { value: 'respond', title: 'Selbst antworten' }
]

/** Removes a step; connections to it end the flow instead. */
export const removeNode = (definition: AgentDefinition, index: number) => {
  const [removed] = definition.flow.nodes.splice(index, 1)
  const release = (target: string | null) => (target === removed.id ? null : target)
  for (const node of definition.flow.nodes) {
    if (node.type === 'router') {
      node.fallback = release(node.fallback)
      node.branches.forEach((branch) => (branch.target = release(branch.target)))
      continue
    }
    node.next = node.next.filter((target) => target !== removed.id)
    if (node.type !== 'input') node.on_error = release(node.on_error)
  }
  if (definition.flow.entry === removed.id) definition.flow.entry = definition.flow.nodes[0]?.id ?? null
}

/** Renames (or with null removes) a subagent or skill wherever it is used. */
export const replaceReference = (definition: AgentDefinition, list: 'subagents' | 'skills', from: string, to: string | null) => {
  const replace = (names: string[]) => names.flatMap((name) => (name !== from ? [name] : to ? [to] : []))
  for (const node of definition.flow.nodes) if (node.type === 'agent') node[list] = replace(node[list])
  if (list === 'skills') for (const subagent of definition.subagents) subagent.skills = replace(subagent.skills)
}

/** Renames a state field in every step. A removed field stays visible there as an open issue. */
export const renameStateField = (definition: AgentDefinition, from: string, to: string) => {
  const path = (value: string) => (value.split('.')[0] === from ? to + value.slice(from.length) : value)
  for (const node of definition.flow.nodes) {
    if ('writes' in node && node.writes === from) node.writes = to
    if ('reads' in node) node.reads = node.reads.map(path)
    if (node.type === 'tool') for (const argument of Object.values(node.arguments)) argument.field = argument.field && path(argument.field)
    if (node.type === 'router') for (const { condition } of node.branches) if (condition) condition.field = path(condition.field)
  }
}

const ISSUE_TEXT: Record<string, string> = {
  missing_title: 'Der Titel fehlt.',
  missing_model: 'Wähle ein Modell.',
  unknown_model: 'Das Modell „{}“ gibt es nicht.',
  unavailable_model: 'Das Modell „{}“ ist in dieser Umgebung nicht eingerichtet.',
  unknown_tool: 'Das Werkzeug „{}“ gibt es nicht.',
  missing_description: 'Die Beschreibung fehlt.',
  missing_instructions: 'Die Anweisung fehlt.',
  missing_content: 'Der Inhalt fehlt.',
  missing_question: 'Die Frage fehlt.',
  missing_tool: 'Wähle ein Werkzeug.',
  missing_argument: 'Das Argument „{}“ fehlt.',
  unknown_argument: 'Das Werkzeug kennt das Argument „{}“ nicht.',
  missing_condition: 'Der Zweig „{}“ braucht eine Regel.',
  unknown_middleware: 'Die Middleware „{}“ gibt es nicht.',
  invalid_config: 'Ungültige Einstellung: {}',
  invalid_schema: 'Die strukturierte Ausgabe ist kein gültiges JSON-Schema: {}',
  empty_schema: 'Die strukturierte Ausgabe braucht mindestens ein Feld.',
  structured_without_field: 'Eine strukturierte Ausgabe braucht ein Zustandsfeld für das Ergebnis.',
  unknown_field: 'Das Zustandsfeld „{}“ gibt es nicht.',
  notes_need_tools: 'Für die Notizen braucht der Agent die Dateiwerkzeuge „Schreiben“ und „Bearbeiten“.',
  reserved_field: 'Der Name „{}“ ist reserviert.',
  duplicate_field: 'Das Zustandsfeld „{}“ ist doppelt.',
  duplicate_tool: 'Das Werkzeug „{}“ ist doppelt.',
  duplicate_middleware: 'Die Middleware „{}“ ist doppelt.',
  missing_entry: 'Der Ablauf braucht einen ersten Schritt.',
  missing_branches: 'Lege mindestens einen Zweig an.',
  duplicate_subagent: 'Der Name „{}“ ist doppelt.',
  duplicate_skill: 'Der Name „{}“ ist doppelt.',
  duplicate_node: 'Der Schritt „{}“ ist doppelt.',
  duplicate_branch: 'Der Zweig „{}“ ist doppelt.',
  unknown_target: 'Der Folgeschritt „{}“ fehlt.',
  unknown_subagent: 'Der Subagent „{}“ fehlt.',
  unknown_skill: 'Der Skill „{}“ fehlt.',
  unreachable_node: 'Kein Weg führt zu diesem Schritt.',
  build_failed: 'Der Agent lässt sich nicht erstellen: {}'
}
export const issueText = (issue: DefinitionIssue) => (ISSUE_TEXT[issue.code] ?? issue.code).replace('{}', issue.detail)

/** Key of the editor entry an issue belongs to. */
export const issueKey = (issue: DefinitionIssue, definition: AgentDefinition) => {
  const [section, name] = issue.where.split(':')
  const index = { node: definition.flow.nodes.findIndex((node) => node.id === name), state: definition.flow.state.findIndex((field) => field.name === name), subagent: definition.subagents.findIndex((entry) => entry.name === name), skill: definition.skills.findIndex((entry) => entry.name === name) }[section] ?? -1
  return index < 0 ? 'general' : `${section}:${index}`
}

export interface GraphItem {
  key: string
  title: string
  kind: 'agent' | 'router' | 'input' | 'tool' | 'skill' | 'terminal'
}
export interface GraphLink {
  source: string
  target: string
  label?: string
  /** Taken only when nothing else fits, or after an error. */
  dashed?: boolean
}

const START = 'start'
const END = 'end'

/** Steps of a flow, or what an agent can reach. Keys are selection keys where an entry can be opened. */
export const definitionGraph = (definition: AgentDefinition, toolTitle: (name: string) => string): { items: GraphItem[]; links: GraphLink[] } => {
  if (definition.kind === 'flow') {
    const { nodes, entry } = definition.flow
    const key = (id: string | null) => {
      const index = nodes.findIndex((node) => node.id === id)
      return index < 0 ? END : `node:${index}`
    }
    const links: GraphLink[] = nodes.flatMap((node) =>
      node.type === 'router'
        ? [...node.branches.map((branch) => ({ source: key(node.id), target: key(branch.target), label: branch.name })), { source: key(node.id), target: key(node.fallback), label: 'sonst', dashed: true }]
        : [...(node.next.length ? node.next : [null]).map((target) => ({ source: key(node.id), target: key(target) })), ...(node.type !== 'input' && node.on_error ? [{ source: key(node.id), target: key(node.on_error), label: 'Fehler', dashed: true }] : [])]
    )
    if (entry && nodes.length) links.unshift({ source: START, target: key(entry) })
    return {
      items: [{ key: START, title: 'Start', kind: 'terminal' }, ...nodes.map((node, index) => ({ key: `node:${index}`, title: nodeTitle(node), kind: node.type })), { key: END, title: 'Ende', kind: 'terminal' }],
      links
    }
  }
  const toolItems = (tools: AgentBlock[], owner: string): GraphItem[] => tools.map(({ name }) => ({ key: `${owner}/tool:${name}`, title: toolTitle(name), kind: 'tool' }))
  const own = toolItems(definition.tools, 'general')
  const skills: GraphItem[] = definition.skills.map((skill, index) => ({ key: `skill:${index}`, title: skill.name, kind: 'skill' }))
  const subagents = definition.subagents.map((subagent, index) => ({ item: { key: `subagent:${index}`, title: subagent.name, kind: 'agent' as const }, tools: toolItems(subagent.tools, `subagent:${index}`) }))
  return {
    items: [{ key: 'general', title: definition.title || 'Agent', kind: 'agent' }, ...own, ...skills, ...subagents.flatMap(({ item, tools }) => [item, ...tools])],
    links: [...[...own, ...skills, ...subagents.map(({ item }) => item)].map((item) => ({ source: 'general', target: item.key })), ...subagents.flatMap(({ item, tools }) => tools.map((tool) => ({ source: item.key, target: tool.key })))]
  }
}
