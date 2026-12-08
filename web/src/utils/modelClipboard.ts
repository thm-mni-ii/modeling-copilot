import { cellArrayUtils, GraphDataModel, type Cell, type Graph } from '@maxgraph/core'
import { markCopies } from '@/collab/graph/copyOrigin'
import { notifyError } from '@/composables/useNotifications'
import { elementTypeOf } from './connectionPoints'
import { decodePackageModel } from './modelPackage'
import { createModelSerializer } from './modelPersistence'

/**
 * Kopieren und Einfügen über die Zwischenablage des Betriebssystems, damit es auch zwischen Fenstern geht.
 * Das native Clipboard von maxGraph hält die Zellen nur im Speicher der Seite und verliert beim Einfügen die
 * Kanten: moveCells verwirft Zellen mit relativer Geometrie ohne Parent (CellsMixin.js:847).
 */
const FORMAT = 'modeling-copilot-clipboard'
const PASTE_STEP = 10
const TEXT_INPUTS = 'input, textarea, select, [contenteditable]:not([contenteditable="false"])'
// Nur Verschleierung, kein Schutz: Der Inhalt soll in der Zwischenablage nicht direkt lesbar sein.
// Synchron, weil das copy-Event setData sofort braucht (crypto.subtle und CompressionStream sind asynchron).
const PREFIX = 'mcc2:'
const KEY = new TextEncoder().encode('modeling-copilot')
const CHUNK = 0x8000

const xor = (bytes: Uint8Array) => bytes.map((byte, i) => byte ^ KEY[i % KEY.length])

const obscure = (text: string) => {
  const bytes = xor(new TextEncoder().encode(text))
  let binary = ''
  // In Blöcken, damit große Auswahlen den Stack von fromCharCode nicht sprengen
  for (let i = 0; i < bytes.length; i += CHUNK) binary += String.fromCharCode(...bytes.subarray(i, i + CHUNK))
  return PREFIX + btoa(binary)
}

const reveal = (text: string): string | null => {
  if (!text.startsWith(PREFIX)) return null
  const binary = atob(text.slice(PREFIX.length))
  return new TextDecoder().decode(xor(Uint8Array.from(binary, (char) => char.charCodeAt(0))))
}

export interface ClipboardTypes {
  elements: Set<string>
  connections: Set<string>
}

const exportSelectedCells = (graph: Graph): string | null => {
  // Beschriftungen und andere relativ liegende Knoten haben ohne ihren Parent keine Position
  const selected = cellArrayUtils.getTopmostCells(graph.getExportableCells(graph.getSelectionCells())).filter((cell) => !(cell.isVertex() && cell.geometry?.relative))
  if (selected.length === 0) return null

  const model = new GraphDataModel()
  // Kanten behalten ihren Platz, auch wenn beide Enden im selben Container liegen
  model.maintainEdgeParent = false
  const layer = model.getRoot()!.getChildAt(0)
  // Wie Clipboard.copy (Clipboard.js:126): cloneCells macht offene Kantenenden zu Punkten und Positionen aus Containern absolut
  const clones = graph.cloneCells(selected)
  markCopies(graph, selected, clones)
  model.batchUpdate(() => clones.forEach((cell) => model.add(layer, cell)))
  const xml = createModelSerializer({ getDataModel: () => model } as Graph).export({ pretty: false })
  return obscure(JSON.stringify({ format: FORMAT, version: 2, xml }))
}

/** Die Zellen aus der Zwischenablage, oder null für fremden oder kaputten Inhalt. */
const readCells = (text: string): Cell[] | null => {
  try {
    const plain = reveal(text)
    if (!plain) return null
    const payload = JSON.parse(plain)
    if (payload?.format !== FORMAT || payload.version !== 2) return null
    return [...decodePackageModel(payload.xml).getRoot()!.getChildAt(0).getChildren()]
  } catch {
    return null
  }
}

const unknownTypes = (cells: Cell[], known: ClipboardTypes): string[] => {
  const missing = new Set<string>()
  const visit = (cell: Cell) => {
    // Feedback-Zellen gehören zu keiner Sprache (wie checkCell in modelPackage.ts)
    if ((cell as Cell & { cellRole?: string }).cellRole === 'feedback') return
    const type = cell.isEdge() ? (cell as Cell & { connectionId?: string }).connectionId : elementTypeOf(cell)
    if (type && !String(type).startsWith('__feedback') && !(cell.isEdge() ? known.connections : known.elements).has(String(type))) missing.add(String(type))
    cell.getChildren().forEach(visit)
  }
  cells.forEach(visit)
  return [...missing]
}

/** Bindet Kopieren und Einfügen an die Browser-Events, solange der Fokus im Canvas liegt. Gibt das Abmelden zurück. */
export const setupModelClipboard = (graph: Graph, container: HTMLElement, knownTypes: () => ClipboardTypes) => {
  // Jedes weitere Einfügen desselben Inhalts wird etwas weiter versetzt
  let lastText = ''
  let pasteCount = 0

  // Am Dokument statt am Container: ohne Textauswahl schickt der Browser die Events nicht an das fokussierte div
  const isForCanvas = () => {
    const active = document.activeElement
    return graph.isEnabled() && !graph.isEditing() && !!active && container.contains(active) && !active.closest(TEXT_INPUTS)
  }

  const copy = (evt: ClipboardEvent) => {
    if (!evt.clipboardData || !isForCanvas()) return
    const text = exportSelectedCells(graph)
    if (!text) return
    evt.clipboardData.setData('text/plain', text)
    evt.preventDefault()
    lastText = ''
  }

  const paste = (evt: ClipboardEvent) => {
    // isCellsCloneable ist bei Nur-Lesen aus (readOnly.ts)
    if (!evt.clipboardData || !isForCanvas() || !graph.isCellsCloneable()) return
    const text = evt.clipboardData.getData('text/plain')
    const cells = readCells(text)
    if (!cells) return
    evt.preventDefault()

    const missing = unknownTypes(cells, knownTypes())
    if (missing.length > 0) {
      notifyError(`Nothing was pasted. The languages of this model do not contain: ${missing.join(', ')}`)
      return
    }

    pasteCount = text === lastText ? pasteCount + 1 : 1
    lastText = text
    const delta = pasteCount * PASTE_STEP
    const pasted = graph.importCells(graph.getImportableCells(cells), delta, delta, graph.getDefaultParent())
    graph.setSelectionCells(pasted)
  }

  document.addEventListener('copy', copy)
  document.addEventListener('paste', paste)
  return () => {
    document.removeEventListener('copy', copy)
    document.removeEventListener('paste', paste)
  }
}
