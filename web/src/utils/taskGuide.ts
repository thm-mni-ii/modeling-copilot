import type { TaskGuide, TaskGuideCell, TaskGuideStep } from '@/services/api/types/guide'

export const EMPTY_REFERENCE = '<GraphDataModel><root><Cell id="0"><Object as="style"/></Cell><Cell id="1" parent="0"><Object as="style"/></Cell><Cell id="2" parent="0"><Object as="style"/></Cell></root></GraphDataModel>'
const MODEL_LAYER = '1'
const STRUCTURE = ['connectionId', 'diagramElementType', 'parent', 'source', 'target']

const parse = (xml: string) => new DOMParser().parseFromString(xml, 'application/xml')
const cellsOf = (document: Document) => [...document.querySelectorAll('GraphDataModel > root > Cell')]
const idOf = (cell: Element) => cell.getAttribute('id') ?? ''
const typeOf = (cell: Element) => cell.getAttribute('connectionId') || cell.getAttribute('diagramElementType')
export const plainText = (html: string | null) => new DOMParser().parseFromString(html ?? '', 'text/html').body.textContent?.trim() ?? ''

/** Model content without layers and feedback marks; every top-level cell sits on the model layer. */
const contentOf = (document: Document) => {
  const cells = cellsOf(document)
  const root = cells.find((cell) => !cell.hasAttribute('parent'))
  const layers = root ? cells.filter((cell) => cell.getAttribute('parent') === idOf(root)).map(idOf) : []
  const ignored = new Set([...(root ? [idOf(root)] : []), ...layers.slice(1)])
  // Parents may follow their children in the file.
  for (let size = -1; size !== ignored.size; ) {
    size = ignored.size
    for (const cell of cells) {
      if (layers.includes(idOf(cell))) continue
      if (cell.getAttribute('cellRole') === 'feedback' || ignored.has(cell.getAttribute('parent') ?? '')) ignored.add(idOf(cell))
    }
  }
  const content = cells.filter((cell) => !layers.includes(idOf(cell)) && !ignored.has(idOf(cell)))
  for (const cell of content) if (cell.getAttribute('parent') === layers[0]) cell.setAttribute('parent', MODEL_LAYER)
  return content
}

/** Untyped cells such as connection labels belong to the cell that contains them. */
const keepOnly = (document: Document, ids: ReadonlySet<string>) => {
  const kept = new Set(ids)
  const content = contentOf(document)
  for (let size = -1; size !== kept.size; ) {
    size = kept.size
    for (const cell of content) if (!typeOf(cell) && kept.has(cell.getAttribute('parent') ?? '')) kept.add(idOf(cell))
  }
  for (const cell of content) if (!kept.has(idOf(cell))) cell.remove()
}

/** Typed elements and connections of a stored model. */
export const modelCells = (xml: string) => contentOf(parse(xml)).filter(typeOf)

const serialize = (document: Document) => new XMLSerializer().serializeToString(document)

/** What the canvas shows for a step: a step with a button expects nothing, so it shows the state before it. */
export const shownCells = (guide: TaskGuide, index: number): TaskGuideCell[] => {
  for (let i = index; i >= 0; i--) if (guide.steps[i]?.trigger === 'auto') return guide.steps[i].cells
  return []
}

export const stepXml = (guide: TaskGuide, index: number) => {
  const document = parse(guide.referenceXml)
  keepOnly(document, new Set(shownCells(guide, index).map((cell) => cell.cellId)))
  return serialize(document)
}

/** Drops expected cells whose container or ends the step does not expect. */
const withoutDangling = (cells: TaskGuideCell[], byId: Map<string, Element>) => {
  let result = cells
  for (let length = -1; length !== result.length; ) {
    length = result.length
    const ids = new Set(result.map((cell) => cell.cellId))
    result = result.filter(({ cellId }) => {
      const cell = byId.get(cellId)
      if (!cell) return false
      const parent = cell.getAttribute('parent')
      const needed = [cell.getAttribute('source'), cell.getAttribute('target'), parent === MODEL_LAYER ? null : parent]
      return needed.every((id) => !id || ids.has(id))
    })
  }
  return result
}

/** Removes what no step expects any more. */
export const pruned = (guide: TaskGuide): TaskGuide => {
  const document = parse(guide.referenceXml)
  keepOnly(document, new Set(guide.steps.flatMap((step) => step.cells.map((cell) => cell.cellId))))
  return { ...guide, referenceXml: serialize(document) }
}

/**
 * Takes over what the author has drawn in one step. New and removed cells also apply to all later steps, positions and
 * labels everywhere. A cell that gets another type, container or end is split off, so that earlier steps keep theirs.
 * `baseline` is the guide when the step was opened: the canvas only knows the cells of that moment.
 */
export const applyCanvas = (baseline: TaskGuide, current: TaskGuide, stepId: string, canvasXml: string): TaskGuide => {
  const index = baseline.steps.findIndex((step) => step.id === stepId)
  const step = baseline.steps[index]
  if (step?.trigger !== 'auto') return current
  const reference = parse(baseline.referenceXml)
  const known = new Map(contentOf(reference).map((cell) => [idOf(cell), cell]))
  const drawn = contentOf(parse(canvasXml))
  const before = new Set(step.cells.map((cell) => cell.cellId))
  const earlier = new Set(baseline.steps.slice(0, index).flatMap((row) => row.cells.map((cell) => cell.cellId)))
  const taken = new Set([...known.keys(), ...drawn.map(idOf)])
  const renamed = new Map<string, string>()
  const rename = (id: string) => {
    let n = 1
    while (taken.has(`${id}~${n}`)) n++
    taken.add(`${id}~${n}`)
    renamed.set(id, `${id}~${n}`)
  }
  const wasRewired = (cell: Element, old: Element) => STRUCTURE.some((name) => cell.getAttribute(name) !== old.getAttribute(name)) || ['parent', 'source', 'target'].some((name) => renamed.has(cell.getAttribute(name) ?? ''))
  // Splitting a cell off can split off its connections and parts as well.
  for (let size = -1; size !== renamed.size; ) {
    size = renamed.size
    for (const cell of drawn) {
      const id = idOf(cell)
      const old = known.get(id)
      if (!old || renamed.has(id)) continue
      if (typeOf(cell) ? !before.has(id) || (earlier.has(id) && wasRewired(cell, old)) : renamed.has(cell.getAttribute('parent') ?? '')) rename(id)
    }
  }
  for (const cell of drawn) {
    for (const name of ['id', 'parent', 'source', 'target']) {
      const value = renamed.get(cell.getAttribute(name) ?? '')
      if (value) cell.setAttribute(name, value)
    }
  }

  const root = reference.querySelector('GraphDataModel > root')!
  const drawnIds = new Set(drawn.map(idOf))
  // The labels of a connection that is on the canvas are replaced, not merged.
  for (const cell of known.values()) if (!typeOf(cell) && drawnIds.has(cell.getAttribute('parent') ?? '') && !drawnIds.has(idOf(cell))) cell.remove()
  for (const cell of drawn) {
    const copy = reference.importNode(cell, true)
    const old = known.get(idOf(cell))
    if (old) old.replaceWith(copy)
    else root.append(copy)
  }

  const byId = new Map(contentOf(reference).map((cell) => [idOf(cell), cell]))
  const expected = drawn.filter(typeOf).map(idOf)
  const expectedIds = new Set(expected)
  const added = expected.filter((id) => !before.has(id))
  const originals = new Map([...renamed].map(([from, to]) => [to, from]))
  const steps = current.steps.map((row): TaskGuideStep => {
    const at = baseline.steps.findIndex((item) => item.id === row.id)
    if (at < index || row.trigger !== 'auto') return row
    const base = baseline.steps[at].cells
    const anyLabel = (id: string) => (row.cells.find((cell) => cell.cellId === id) ?? base.find((cell) => cell.cellId === (originals.get(id) ?? id)))?.anyLabel ?? false
    const ids = [...new Set([...base.map((cell) => cell.cellId).filter((id) => !before.has(id) || expectedIds.has(id)), ...added])]
    return { ...row, cells: withoutDangling(ids.map((cellId) => ({ cellId, anyLabel: anyLabel(cellId) })), byId) }
  })
  return pruned({ referenceXml: serialize(reference), steps })
}

/** "Any name" applies from this step on, as long as the element stays. */
export const withAnyLabel = (guide: TaskGuide, index: number, cellId: string, anyLabel: boolean): TaskGuide => ({
  ...guide,
  steps: guide.steps.map((step, at) => (at < index ? step : { ...step, cells: step.cells.map((cell) => (cell.cellId === cellId ? { cellId, anyLabel } : cell)) }))
})

export const newStep = (cells: TaskGuideCell[]): TaskGuideStep => ({
  id: globalThis.crypto.randomUUID(),
  html: '<p></p>',
  tone: 'normal',
  hint: null,
  success: null,
  validation: { mode: 'free', reportIncomplete: false },
  trigger: 'auto',
  button: 'Weiter',
  cells: cells.map((cell) => ({ ...cell })),
  allowExtras: true
})

export interface GuideElement {
  id: string
  type: string
  label: string
  connection: boolean
  /** A connection that is not attached at both ends, e.g. after deleting an element. */
  loose: boolean
}

export const guideElements = (xml: string) =>
  new Map<string, GuideElement>(
    contentOf(parse(xml))
      .filter(typeOf)
      .map((cell) => [idOf(cell), { id: idOf(cell), type: typeOf(cell)!, label: plainText(cell.getAttribute('value')), connection: cell.hasAttribute('connectionId'), loose: cell.hasAttribute('connectionId') && !(cell.hasAttribute('source') && cell.hasAttribute('target')) }])
  )

/** What a step adds to, and takes away from, the state before it. */
export const stepChanges = (guide: TaskGuide, index: number) => {
  const before = new Set(shownCells(guide, index - 1).map((cell) => cell.cellId))
  const after = new Set(shownCells(guide, index).map((cell) => cell.cellId))
  return { added: [...after].filter((id) => !before.has(id)), removed: [...before].filter((id) => !after.has(id)) }
}

/** `blocking` problems are rejected by the server; `advice` are likely mistakes. */
export const stepProblems = (guide: TaskGuide, index: number, elements?: Map<string, GuideElement>): { blocking: string[]; advice: string[] } => {
  const step = guide.steps[index]
  const advice = plainText(step.html) ? [] : ['The speech bubble has no text.']
  if (step.trigger === 'button') return { blocking: step.button.trim() ? [] : ['The button needs a label.'], advice }
  if (!step.cells.length) return { blocking: ['Draw what this step expects, or let learners continue with a button.'], advice }
  if (step.cells.some((cell) => elements?.get(cell.cellId)?.loose)) advice.push('A connection has a loose end. Attach or delete it, otherwise learners have to draw it that way.')
  const { added, removed } = stepChanges(guide, index)
  const previous = new Map(shownCells(guide, index - 1).map((cell) => [cell.cellId, cell.anyLabel]))
  const namesRequired = step.cells.some((cell) => previous.get(cell.cellId) && !cell.anyLabel)
  if (!added.length && !removed.length && !namesRequired && step.allowExtras) advice.push('Nothing changes compared to the step before, so this step is fulfilled immediately.')
  if (removed.length && step.allowExtras) advice.push('This step removes something, but allows additional elements. Switch that off, otherwise the removal is not checked.')
  return { blocking: [], advice }
}

export const guideBlockers = (guide: TaskGuide | null) => guide?.steps.flatMap((_step, index) => stepProblems(guide, index).blocking.map((problem) => `Guided step ${index + 1}: ${problem}`)) ?? []

/** Comparable regardless of the property order the server returns. */
export const guideContent = (guide: TaskGuide | null | undefined) =>
  guide ? [guide.referenceXml, guide.steps.map((step) => [step.id, step.html, step.tone, step.hint, step.success, step.validation.mode, step.validation.reportIncomplete, step.trigger, step.button, step.cells.map((cell) => [cell.cellId, cell.anyLabel]), step.allowExtras])] : null
