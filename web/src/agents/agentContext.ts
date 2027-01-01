import { modelCells, plainText } from '@/utils/taskGuide'

/** Compact form of a stored model for the agent's `get_diagram` tool: no geometry and no styles. */
export const diagramForAgent = (xml: string) => {
  const cells = modelCells(xml).map((cell) => ({
    id: cell.getAttribute('id') ?? '',
    type: cell.querySelector(':scope > Object[as="diagramAttributes"]')?.getAttribute('label') || cell.getAttribute('diagramElementType') || cell.getAttribute('connectionId') || '',
    label: plainText(cell.getAttribute('value')),
    parent: cell.getAttribute('parent'),
    source: cell.getAttribute('source'),
    target: cell.getAttribute('target'),
    connection: cell.getAttribute('edge') === '1'
  }))
  const ids = new Set(cells.map((cell) => cell.id))
  return {
    elements: cells.filter((cell) => !cell.connection).map(({ id, type, label, parent }) => ({ id, type, label, ...(parent && ids.has(parent) ? { parent } : {}) })),
    connections: cells.filter((cell) => cell.connection).map(({ id, type, label, source, target }) => ({ id, type, label, source, target }))
  }
}
