import { nextTick, ref, watch, type Ref } from 'vue'
import { useLocalStorage } from '@vueuse/core'
import { FitPlugin, InternalEvent, type Graph } from '@maxgraph/core'

/** Zoom per click, key press or wheel tick in percent of the current scale. */
export const DEFAULT_ZOOM_STEP = 7
export const MIN_ZOOM_STEP = 1
export const MAX_ZOOM_STEP = 50
// The limits of maxGraph's FitPlugin.
const MIN_SCALE = 0.1
const MAX_SCALE = 8

type ZoomAnchor = { x: number; y: number }

/**
 * Composable für Zoom- und Fit-Operationen
 *
 * Alle Funktionen validieren und aktualisieren die View nach der Operation
 *
 * @param graph - Ref auf die Graph-Instanz
 */
export function useZoomOperations(graph: Ref<Graph | undefined>) {
  const zoomStep = useLocalStorage('canvas-zoom-step', DEFAULT_ZOOM_STEP)
  const scale = ref(1)

  watch(graph, (current, _previous, onCleanup) => {
    if (!current) return
    const { view } = current
    const update = () => { scale.value = view.scale }
    update()
    view.addListener(InternalEvent.SCALE, update)
    view.addListener(InternalEvent.SCALE_AND_TRANSLATE, update)
    onCleanup(() => view.removeListener(update))
  }, { immediate: true })

  const refreshView = () => nextTick(() => {
    graph.value?.view.validate()
    graph.value?.refresh()
  })

  /** Keeps the anchor (container pixels, default: the center) at its place on screen. */
  const zoomTo = (target: number, anchor?: ZoomAnchor) => {
    if (!graph.value) return
    const { view, container } = graph.value
    const { x, y } = anchor ?? { x: container.clientWidth / 2, y: container.clientHeight / 2 }
    const next = Math.round(Math.min(MAX_SCALE, Math.max(MIN_SCALE, target)) * 100) / 100
    const shift = 1 / next - 1 / view.scale
    view.scaleAndTranslate(next, view.translate.x + x * shift, view.translate.y + y * shift)
    refreshView()
  }

  const zoomBy = (direction: 1 | -1, anchor?: ZoomAnchor) => {
    if (!graph.value) return
    const current = graph.value.view.scale
    const target = current * (1 + zoomStep.value / 100) ** direction
    // The scale is rounded to whole percent: small steps must still change it.
    zoomTo(Math.abs(target - current) < 0.01 ? current + direction * 0.01 : target, anchor)
  }

  const zoomIn = (anchor?: ZoomAnchor) => zoomBy(1, anchor)
  const zoomOut = (anchor?: ZoomAnchor) => zoomBy(-1, anchor)

  /** Passt den Graph an die Fenstergröße an */
  const fitToWindow = () => {
    if (!graph.value) return
    graph.value.getPlugin<FitPlugin>(FitPlugin.pluginId)?.fit()
    refreshView()
  }

  return { scale, zoomStep, zoomIn, zoomOut, zoomTo, fitToWindow }
}
