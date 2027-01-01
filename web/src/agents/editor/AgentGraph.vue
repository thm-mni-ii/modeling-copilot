<template>
  <!-- The outline next to the graph offers the same selection by keyboard. -->
  <div ref="container" class="agent-graph" role="img" :aria-label="`Aufbau: ${items.map((item) => item.title).join(', ')}`" />
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { HierarchicalLayout, InternalEvent, type Cell, type CellStyle, type EventObject, type Graph } from '@maxgraph/core'
import { createPreviewGraph, destroyPreviewGraph, fitPreviewGraph } from '@/utils/previewGraph'
import type { GraphItem, GraphLink } from './agentDefinition'

const props = defineProps<{ items: GraphItem[]; links: GraphLink[]; selected: string; active: string[]; invalid: string[] }>()
const emit = defineEmits<{ select: [key: string] }>()

const container = ref<HTMLDivElement | null>(null)
let graph: Graph | null = null

const STYLES: Record<GraphItem['kind'], CellStyle> = {
  agent: { fillColor: '#eef7e0' },
  router: { fillColor: '#fff4e0' },
  input: { fillColor: '#e6f3fd' },
  skill: { fillColor: '#f1eefb' },
  tool: { fillColor: '#f5f5f5' },
  terminal: { fillColor: '#ffffff', arcSize: 50, dashed: true }
}

const itemStyle = (item: GraphItem): CellStyle => {
  const invalid = props.invalid.includes(item.key)
  const marked = item.key === props.selected || props.active.includes(item.key)
  return {
    shape: 'rectangle',
    rounded: true,
    whiteSpace: 'wrap',
    fontSize: 12,
    fontColor: '#1F242E',
    strokeColor: invalid ? '#e60000' : marked ? '#4F8A00' : '#9aa1ab',
    strokeWidth: marked ? 3 : invalid ? 2 : 1,
    ...STYLES[item.kind],
    ...(props.active.includes(item.key) ? { fillColor: '#B4ED59' } : {})
  }
}

const render = () => {
  const current = graph
  if (!current) return
  const parent = current.getDefaultParent()
  current.batchUpdate(() => {
    current.removeCells(current.getChildCells(parent, true, true))
    const cells = new Map<string, Cell>()
    for (const item of props.items) {
      const small = item.kind === 'terminal'
      cells.set(item.key, current.insertVertex({ parent, id: item.key, value: item.title, x: 0, y: 0, width: small ? 70 : 150, height: small ? 30 : 46, style: itemStyle(item) }))
    }
    for (const link of props.links) {
      current.insertEdge({
        parent,
        value: link.label ?? '',
        source: cells.get(link.source)!,
        target: cells.get(link.target)!,
        style: { strokeColor: '#737b87', fontSize: 11, fontColor: '#414958', labelBackgroundColor: '#ffffff', rounded: true, dashed: link.dashed }
      })
    }
    const layout = new HierarchicalLayout(current, 'west')
    layout.interRankCellSpacing = 70
    layout.intraCellSpacing = 24
    layout.execute(parent)
  })
  fitPreviewGraph(current, 16)
}

onMounted(() => {
  graph = createPreviewGraph(container.value!)
  graph.getCursorForCell = (cell) => (cell.isVertex() && !['start', 'end'].includes(cell.getId() ?? '') ? 'pointer' : 'default')
  graph.addListener(InternalEvent.CLICK, (_: unknown, event: EventObject) => {
    const cell = event.getProperty('cell') as Cell | null
    const item = props.items.find((entry) => entry.key === cell?.getId())
    // A tool belongs to the agent that uses it.
    if (item && item.kind !== 'terminal') emit('select', item.key.split('/')[0])
  })
  render()
})
watch(() => JSON.stringify([props.items, props.links, props.selected, props.active, props.invalid]), render)
onBeforeUnmount(() => (graph = destroyPreviewGraph(graph)))
</script>

<style scoped>
.agent-graph {
  width: 100%;
  height: 260px;
  overflow: hidden;
}
</style>
