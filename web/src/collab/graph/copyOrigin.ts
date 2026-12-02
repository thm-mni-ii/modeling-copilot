import type { Cell, Graph } from '@maxgraph/core'

/**
 * A copy remembers the cell it was copied from, so the author marks give it the creator and the last editor of that
 * cell. Only this pointer is kept at the cell; the people still come from the history of the workpiece.
 */
type CopiedCell = Cell & { copiedFrom?: string }

const workpieces = new WeakMap<Graph, string>()

/** Tells which workpiece the graph shows; without one, copies get no mark. */
export const setCopyWorkpiece = (graph: Graph, workpieceId: string | null) => {
  if (workpieceId) workpieces.set(graph, workpieceId)
  else workpieces.delete(graph)
}

/** Marks each copy and its children with its original, both trees alike; a mark taken over from the original goes. */
export const markCopies = (graph: Graph, originals: readonly Cell[], copies: readonly Cell[]) => {
  const workpieceId = workpieces.get(graph)
  copies.forEach((copy: CopiedCell, index) => {
    const original = originals[index]
    if (workpieceId) copy.copiedFrom = `${workpieceId}/${original.getId()}`
    else delete copy.copiedFrom
    markCopies(graph, original.children, copy.children)
  })
}

/** The ID of the cell this stored cell was copied from, if that was in the same workpiece; else null. */
export const originOf = (element: Element, workpieceId: string) => {
  const mark = element.getAttribute('copiedFrom')
  return mark?.startsWith(`${workpieceId}/`) ? mark.slice(workpieceId.length + 1) : null
}
