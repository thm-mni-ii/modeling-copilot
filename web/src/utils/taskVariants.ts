import type { TaskVariant } from '@/services/api/types/guide'
import { contentOf, EMPTY_REFERENCE, guideElements, idOf, newStep, parse, plainText, pruned, serialize, shownCells, stepXml, typeOf, withoutDangling, type GuideElement } from './taskGuide'

/**
 * Mirrors services/task_variants.py: the complete solution, the start model and the steps name the same element with
 * the same cell id. What is given, to change, to add or to remove always follows from that and is never stored.
 */

/** Everything learners can change about an object except its layout, by cell id. */
export const contents = (xml: string) => {
  const cells = contentOf(parse(xml))
  const label = (cell: Element) => plainText(cell.getAttribute('value')).replace(/\s+/g, ' ')
  const parts = new Map<string, string[]>()
  for (const cell of cells) {
    const parent = cell.getAttribute('parent') ?? ''
    if (!typeOf(cell) && label(cell)) parts.set(parent, [...(parts.get(parent) ?? []), label(cell)])
  }
  return new Map(cells.filter(typeOf).map((cell) => [idOf(cell), JSON.stringify([typeOf(cell), label(cell), cell.getAttribute('parent'), cell.getAttribute('source'), cell.getAttribute('target'), (parts.get(idOf(cell)) ?? []).sort()])]))
}

export interface ModelChanges {
  added: string[]
  changed: string[]
  removed: string[]
}
export const changeCount = (changes: ModelChanges) => changes.added.length + changes.changed.length + changes.removed.length
export const modelChanges = (before: Map<string, string>, after: Map<string, string>): ModelChanges => ({
  added: [...after.keys()].filter((id) => !before.has(id)),
  changed: [...after].filter(([id, content]) => before.has(id) && before.get(id) !== content).map(([id]) => id),
  removed: [...before.keys()].filter((id) => !after.has(id))
})

const lastChecked = (variant: TaskVariant, index: number) => {
  for (let at = Math.min(index, variant.steps.length - 1); at >= 0; at--) if (variant.steps[at].trigger === 'auto') return at
  return -1
}

/** Given objects that only a later step changes; until then they stay as they are. */
const waitingObjects = (variant: TaskVariant, at: number) => {
  if (!variant.startModel) return new Set<string>()
  const now = new Set(variant.steps[at].cells.map((cell) => cell.cellId))
  const later = new Set(variant.steps.slice(at + 1).flatMap((step) => step.cells.map((cell) => cell.cellId)))
  return new Set([...contents(variant.startModel.xml).keys()].filter((id) => !now.has(id) && later.has(id)))
}

/** The model after a step; -1 is what learners start with. */
const stateAfter = (variant: TaskVariant, index: number) => {
  const start = variant.startModel ? contents(variant.startModel.xml) : new Map<string, string>()
  const at = lastChecked(variant, index)
  if (at < 0) return start
  const goal = contents(variant.referenceXml)
  const waiting = waitingObjects(variant, at)
  return new Map([...variant.steps[at].cells.map(({ cellId }) => [cellId, goal.get(cellId) ?? ''] as const), ...[...start].filter(([id]) => waiting.has(id))])
}

/** The same as a drawing. */
export const stateXml = (variant: TaskVariant, index: number) => {
  const at = lastChecked(variant, index)
  if (at < 0) return variant.startModel?.xml ?? EMPTY_REFERENCE
  if (!variant.startModel) return stepXml(variant, at)
  const document = parse(stepXml(variant, at))
  const start = contentOf(parse(variant.startModel.xml))
  const waiting = waitingObjects(variant, at)
  const byId = new Map([...contentOf(document), ...start.filter((cell) => waiting.has(idOf(cell)))].map((cell) => [idOf(cell), cell]))
  const kept = new Set(withoutDangling([...byId.keys()].map((cellId) => ({ cellId, anyLabel: false })), byId).map((cell) => cell.cellId))
  const root = document.querySelector('GraphDataModel > root')!
  for (const cell of start) {
    const owner = typeOf(cell) ? idOf(cell) : cell.getAttribute('parent') ?? ''
    if (waiting.has(owner) && kept.has(owner)) root.append(document.importNode(cell, true))
  }
  return serialize(document)
}

/** What learners have to do in a step, compared to the state before it. */
export const stepChanges = (variant: TaskVariant, index: number) => modelChanges(stateAfter(variant, index - 1), stateAfter(variant, index))

/** `blocking` problems are rejected by the server; `advice` are likely mistakes. */
export const stepProblems = (variant: TaskVariant, index: number, elements?: Map<string, GuideElement>): { blocking: string[]; advice: string[] } => {
  const step = variant.steps[index]
  const advice = plainText(step.html) ? [] : ['The speech bubble has no text.']
  if (step.trigger === 'button') return { blocking: step.button.trim() ? [] : ['The button needs a label.'], advice }
  if (!step.cells.length) return { blocking: ['Draw what this step expects, or let learners continue with a button.'], advice }
  if (step.cells.some((cell) => elements?.get(cell.cellId)?.loose)) advice.push('A connection has a loose end. Attach or delete it, otherwise learners have to draw it that way.')
  const changes = stepChanges(variant, index)
  const previous = new Map(shownCells(variant, index - 1).map((cell) => [cell.cellId, cell.anyLabel]))
  const namesRequired = step.cells.some((cell) => previous.get(cell.cellId) && !cell.anyLabel)
  if (!changeCount(changes) && !namesRequired && step.allowExtras) advice.push(`Nothing changes compared to the ${lastChecked(variant, index - 1) < 0 ? 'start model' : 'step before'}, so this step is fulfilled immediately.`)
  const given = variant.startModel ? guideElements(variant.startModel.xml) : new Map()
  if (changes.removed.some((id) => !given.has(id)) && step.allowExtras) advice.push('This step removes something, but allows additional elements. Switch that off, otherwise the removal is not checked.')
  return { blocking: [], advice }
}

/** Problems that keep a variant from being saved at all. */
export const variantBlockers = (variant: TaskVariant) => [
  ...(variant.name.trim() ? [] : ['The variant needs a name.']),
  ...variant.steps.flatMap((_step, index) => stepProblems(variant, index).blocking.map((problem) => `Step ${index + 1}: ${problem}`))
]

const goalContents = (variant: TaskVariant, solutionXml: string | null) => {
  const at = lastChecked(variant, variant.steps.length - 1)
  if (at < 0) return solutionXml ? contents(solutionXml) : null
  const goal = contents(variant.referenceXml)
  return new Map(variant.steps[at].cells.map(({ cellId }) => [cellId, goal.get(cellId) ?? '']))
}

/** The work a variant leaves to learners: from the start model to its last checked step or the complete solution. */
export const variantWork = (variant: TaskVariant, solutionXml: string | null) => {
  const start = variant.startModel ? contents(variant.startModel.xml) : new Map<string, string>()
  const goal = goalContents(variant, solutionXml)
  return { given: start.size, changes: goal ? modelChanges(start, goal) : null }
}

/** Problems that keep a variant from being released; the server applies the same rules. */
export const releaseBlockers = (variant: TaskVariant, solutionXml: string | null) => {
  const blockers = variantBlockers(variant)
  const first = variant.steps.findIndex((step) => step.trigger === 'auto')
  if (!variant.steps.length && !solutionXml) blockers.push('Without steps, the task needs a sample solution.')
  if (variant.contentHtml !== null && !plainText(variant.contentHtml)) blockers.push('Its own text is empty.')
  if (!variant.startModel) return blockers
  const { given, changes } = variantWork(variant, solutionXml)
  if (!given) return [...blockers, 'The start model is empty.']
  if (first >= 0 ? variant.steps[first].cells.length > 0 && !changeCount(stepChanges(variant, first)) : changes && !changeCount(changes)) blockers.push(first >= 0 ? `The start model already fulfils step ${first + 1}. Change the start model or the step.` : 'The start model already is the sample solution. Change it so that there is something to do.')
  if (variant.startModel.protected && changes && changes.changed.length + changes.removed.length) blockers.push('Given elements are protected, but learners would have to change or delete some of them.')
  return blockers
}

/** Where the last checked step ends compared to the complete solution. */
export const solutionGap = (variant: TaskVariant, solutionXml: string | null) => {
  const goal = goalContents(variant, null)
  return goal && solutionXml ? modelChanges(goal, contents(solutionXml)) : null
}

/** How the variant is used; follows from its content. */
export const variantKind = (variant: TaskVariant, solutionXml: string | null) => {
  if (!variant.startModel) return 'Create'
  if (variant.steps.some((step) => step.trigger === 'auto' && step.feedback === 'hidden')) return 'Find errors'
  const changes = variantWork(variant, solutionXml).changes
  return changes && changes.changed.length + changes.removed.length ? 'Change' : 'Extend'
}

/** A drawing without what only the canvas knows, e.g. feedback marks. */
export const cleanModel = (canvasXml: string) => {
  const document = parse(EMPTY_REFERENCE)
  const root = document.querySelector('GraphDataModel > root')!
  for (const cell of contentOf(parse(canvasXml))) root.append(document.importNode(cell, true))
  return serialize(document)
}

/** Takes over what the author has drawn as the start model; the steps keep their goals. */
export const withStart = (variant: TaskVariant, canvasXml: string): TaskVariant => ({ ...variant, startModel: { protected: variant.startModel?.protected ?? false, xml: cleanModel(canvasXml) } })

/**
 * Decides which parts of the complete solution a step expects. Parts that are new here also belong to all later steps;
 * parts that are taken out only disappear from this step and the ones before it, so the solution can be split up.
 */
export const withSolutionCells = (variant: TaskVariant, index: number, solutionXml: string, wanted: ReadonlySet<string>): TaskVariant => {
  const reference = parse(variant.referenceXml)
  const root = reference.querySelector('GraphDataModel > root')!
  const known = new Set(contentOf(reference).map(idOf))
  const solution = contentOf(parse(solutionXml))
  const solutionIds = new Set(solution.filter(typeOf).map(idOf))
  for (const cell of solution) {
    const owner = typeOf(cell) ? idOf(cell) : cell.getAttribute('parent') ?? ''
    if (wanted.has(owner) && !known.has(owner)) root.append(reference.importNode(cell, true))
  }
  const byId = new Map(contentOf(reference).map((cell) => [idOf(cell), cell]))
  const steps = variant.steps.map((step, at) => {
    if (step.trigger !== 'auto') return step
    const kept = at > index ? step.cells : step.cells.filter(({ cellId }) => !solutionIds.has(cellId) || wanted.has(cellId))
    const present = new Set(kept.map((cell) => cell.cellId))
    const added = at < index ? [] : [...wanted].filter((id) => !present.has(id)).map((cellId) => ({ cellId, anyLabel: false }))
    return { ...step, cells: withoutDangling([...kept, ...added], byId) }
  })
  return pruned({ ...variant, referenceXml: serialize(reference), steps })
}

export type VariantTemplate = 'create' | 'complete' | 'continue' | 'change' | 'review'
export const VARIANT_TEMPLATES: { value: VariantTemplate; title: string; icon: string; description: string }[] = [
  { value: 'create', title: 'Create', icon: 'mdi-pencil-outline', description: 'Learners start with an empty canvas and build the model step by step.' },
  { value: 'complete', title: 'Fill gaps', icon: 'mdi-puzzle-outline', description: 'Most of the model is given. Learners add what is missing.' },
  { value: 'continue', title: 'Continue', icon: 'mdi-arrow-expand-right', description: 'The beginning is given and protected. Learners carry on from there.' },
  { value: 'change', title: 'Change', icon: 'mdi-swap-horizontal', description: 'An older version is given. Learners adapt it to the task.' },
  { value: 'review', title: 'Find errors', icon: 'mdi-magnify', description: 'A model with errors is given. Learners find and correct them without being told where.' }
]
// The pirate speaks German to learners.
const TEMPLATE_TEXTS: Record<Exclude<VariantTemplate, 'create'>, string> = {
  complete: '<p>In diesem Modell fehlt noch etwas. Vergleiche es mit dem Text und ergänze die fehlenden Teile.</p>',
  continue: '<p>Der Anfang ist schon da. Führe das Modell anhand des Textes fort.</p>',
  change: '<p>Dieses Modell ist nicht mehr aktuell. Passe es an den Text an und lass stehen, was gleich bleibt.</p>',
  review: '<p>In diesem Modell stecken Fehler. Vergleiche es mit dem Text und korrigiere es. Drück danach auf <strong>Prüfen</strong>.</p>'
}

/** Starting from the complete solution, so that authors only have to take something away or change it. */
export const newVariant = (template: VariantTemplate, solutionXml: string | null): TaskVariant => {
  const variant: TaskVariant = { id: globalThis.crypto.randomUUID(), name: VARIANT_TEMPLATES.find((row) => row.value === template)!.title, learningGoal: '', contentHtml: null, startModel: null, referenceXml: EMPTY_REFERENCE, steps: [] }
  if (template === 'create' || !solutionXml) return variant
  const review = template === 'review'
  const step = { ...newStep([]), html: TEMPLATE_TEXTS[template], allowExtras: !review, feedback: review ? ('hidden' as const) : ('full' as const) }
  const filled = withSolutionCells({ ...variant, steps: [step] }, 0, solutionXml, new Set(contents(solutionXml).keys()))
  return { ...filled, startModel: { xml: cleanModel(solutionXml), protected: template === 'continue' } }
}

/** Comparable regardless of the property order the server returns. */
export const variantContent = (variant: TaskVariant) => [
  variant.id, variant.name, variant.learningGoal, variant.contentHtml, variant.startModel && [variant.startModel.xml, variant.startModel.protected], variant.referenceXml,
  variant.steps.map((step) => [step.id, step.html, step.tone, step.hint, step.success, step.validation.mode, step.validation.reportIncomplete, step.trigger, step.button, step.cells.map((cell) => [cell.cellId, cell.anyLabel]), step.allowExtras, step.feedback])
]
