import { computed, nextTick, ref, watch, type WatchStopHandle } from 'vue'
import { driver, type Driver, type DriveStep } from 'driver.js'
import 'driver.js/dist/driver.css'
import '@/components/tours/tourThemes.css'
import '@/components/tours/tourPopover.css'
import tours, { type TourEventName, type TourProgress } from '@/services/tours'
import { notifyError } from '@/composables/useNotifications'
import type { TourDefinition, TourEvent, TourStatus, TourStep } from '@/tours/types'

const toDriveStep = (step: TourStep, index: number): DriveStep => ({
  // Eine Funktion ohne Treffer gilt für driver.js als fehlendes Element.
  element: typeof step.element === 'function' ? (step.element as () => Element) : step.element,
  allowedElements: step.allowedElements,
  popover: {
    title: step.title,
    description: step.description,
    side: step.side,
    showButtons: step.buttons ?? (index === 0 ? ['next', 'close'] : ['previous', 'next', 'close']),
    ...(step.nextLabel ? { nextBtnText: step.nextLabel } : {})
  }
})

/** Adds one progress segment per step above the buttons; a welcome step without a target is not counted. */
const renderSteps = (footer: HTMLElement, steps: TourStep[], index: number) => {
  footer.parentElement?.querySelector('.tour-popover-steps')?.remove()
  const uncounted = steps[0].element ? 0 : 1
  const total = steps.length - uncounted
  const position = index - uncounted + 1
  if (position < 1 || total < 2) return
  const bar = document.createElement('div')
  bar.className = 'tour-popover-steps'
  bar.setAttribute('role', 'img')
  bar.setAttribute('aria-label', `${position} / ${total}`)
  for (let segment = 1; segment <= total; segment++) {
    const part = document.createElement('span')
    if (segment <= position) part.className = 'tour-popover-step--done'
    bar.append(part)
  }
  footer.before(bar)
}

const TEXTS = {
  de: {
    close: 'Tour schließen', next: 'Weiter →', previous: 'Zurück', done: 'Fertig ✓',
    loadError: 'Der Tour-Fortschritt konnte nicht geladen werden.',
    presetError: 'Das Beispiel konnte nicht eingefügt werden.',
    saveError: 'Der Tour-Fortschritt konnte nicht gespeichert werden. Bitte versuche es erneut.',
    missingStep: 'Der nächste Tour-Schritt ist nicht verfügbar. Du kannst die Tour später erneut starten.'
  },
  en: {
    close: 'Close tour', next: 'Next →', previous: 'Back', done: 'Finish ✓',
    loadError: 'The tour progress could not be loaded.',
    presetError: 'The example could not be filled in.',
    saveError: 'The tour progress could not be saved. Please try again.',
    missingStep: 'The next tour step is not available. You can restart the tour later.'
  }
}

/** The "fill example" button of a step; rebuilt on every render of the popover. */
const renderPreset = (footer: HTMLElement, step: TourStep | undefined, failed: () => void) => {
  footer.parentElement?.querySelector('.tour-popover-preset')?.remove()
  const preset = step?.preset
  if (!preset) return
  const button = document.createElement('button')
  button.type = 'button'
  button.className = 'tour-popover-preset'
  button.textContent = preset.label
  button.addEventListener('click', async () => {
    button.disabled = true
    try {
      await preset.apply()
    } catch {
      failed()
    } finally {
      button.disabled = false
    }
  })
  footer.before(button)
}

const clearMarkers = () => document.querySelectorAll('.tour-marker').forEach((marker) => marker.remove())
const showMarkers = (step: TourStep, theme: string) => {
  const host = document.querySelector('.driver-layer') ?? document.body
  for (const { element, label } of step.markers ?? []) {
    const area = document.querySelector(element)?.getBoundingClientRect()
    if (!area?.width) continue
    const marker = document.createElement('div')
    marker.className = `tour-marker tour-theme--${theme}`
    Object.assign(marker.style, { left: `${area.left}px`, top: `${area.top}px`, width: `${area.width}px`, height: `${area.height}px` })
    const name = document.createElement('span')
    name.textContent = label
    marker.append(name)
    host.append(marker)
  }
}

/** Führt genau eine Tour aus: Driver, Fortschritt und Events der API. Kennt keine Seite und keine Anzeige. */
export function useTour(definition: TourDefinition, emit: (event: TourEvent) => void = () => undefined) {
  const stepIds = definition.steps.map((step) => step.id)
  const texts = TEXTS[definition.locale ?? 'de']
  const progress = ref<TourProgress>({ completed: false, skipped: false })
  const loaded = ref(false)
  const starting = ref(false)
  const active = ref(false)
  const error = ref('')
  const seen = ref(false)
  let current: Driver | null = null
  let stopStep: WatchStopHandle | null = null
  let finishing = false
  let disposed = false
  let loadPromise: Promise<void> | null = null

  const done = computed(() => progress.value.completed || progress.value.skipped)
  const status = computed<TourStatus>(() => {
    if (progress.value.completed) return 'completed'
    if (progress.value.skipped) return 'skipped'
    return seen.value ? 'seen' : 'new'
  })
  const stepId = () => stepIds[current?.getActiveIndex() ?? -1]

  const merge = (value: TourProgress) => {
    progress.value = { completed: progress.value.completed || value.completed, skipped: progress.value.skipped || value.skipped }
    loaded.value = true
    error.value = ''
  }
  const load = () => {
    if (loadPromise) return loadPromise
    loadPromise = (async () => {
      try {
        const result = await tours.progress(definition.id)
        if (!disposed) merge(result.data)
      } catch {
        if (!disposed) error.value = texts.loadError
      } finally {
        loadPromise = null
      }
    })()
    return loadPromise
  }
  const record = async (event: TourEventName, step?: string) => {
    try {
      const result = await tours.recordEvent(definition.id, event, step)
      if (!disposed) merge(result.data)
    } catch {
      if (!disposed) {
        error.value = texts.saveError
        notifyError(error.value)
      }
    }
  }

  /** Removes what belongs to the shown step only. */
  const leaveStep = () => {
    stopStep?.()
    stopStep = null
    clearMarkers()
  }
  const advance = (instance: Driver, index: number) => {
    if (current !== instance || instance.getActiveIndex() !== index) return
    // The action of the last step completes the tour.
    if (instance.hasNextStep()) instance.moveNext()
    else end('completed')
  }
  /** Ties "next" to the step's `done` check. Only a change advances by itself, never a step that is already done. */
  const followStep = (instance: Driver, index: number) => {
    leaveStep()
    const step = definition.steps[index]
    if (!step) return
    showMarkers(step, definition.theme ?? 'clean')
    const check = step.done
    if (!check) return
    let first = true
    stopStep = watch(
      () => check(),
      (isDone) => {
        instance.updatePopover({ disableButtons: isDone ? [] : ['next'] })
        if (isDone && !first && step.auto) setTimeout(() => advance(instance, index), 350)
        first = false
      },
      { immediate: true }
    )
  }

  const end = (event: 'completed' | 'skipped', step?: string) => {
    if (finishing) return
    finishing = true
    const last = step ?? stepId()
    const instance = current
    current = null
    active.value = false
    leaveStep()
    instance?.destroy()
    void record(event, event === 'skipped' ? last : undefined)
    emit(event === 'completed' ? { type: 'completed', tourId: definition.id } : { type: 'skipped', tourId: definition.id, stepId: last })
  }
  /** Beendet die laufende Tour; ohne Tour passiert nichts. */
  const finish = (event: 'completed' | 'skipped') => {
    if (current) end(event)
  }
  const moveTo = (id: string) => {
    const index = stepIds.indexOf(id)
    if (current && !finishing && index >= 0 && current.getActiveIndex() !== index) current.moveTo(index)
  }
  /** Vom Menü beim Öffnen der Liste aufrufen; zählt die Tour als gesehen. */
  const opened = async () => {
    seen.value = true
    if (!loaded.value) await load()
    await record('opened')
  }

  const start = async () => {
    if (starting.value || current || (definition.available && definition.available() !== true)) return
    starting.value = true
    await record('started')
    if (disposed) return
    try {
      await definition.prepare?.()
      await nextTick()
    } catch {
      starting.value = false
      notifyError(texts.missingStep)
      return
    }
    if (disposed) return
    finishing = false
    current = driver({
      waitForElement: 10000,
      closeBtnLabel: texts.close,
      nextBtnText: texts.next,
      prevBtnText: texts.previous,
      doneBtnText: texts.done,
      popoverClass: `tour-popover tour-theme--${definition.theme ?? 'clean'}`,
      stageRadius: 10,
      stagePadding: 6,
      popoverOffset: 12,
      onPopoverRender: (popover, { index }) => {
        renderPreset(popover.footer, definition.steps[index ?? 0], () => notifyError(texts.presetError))
        if (definition.options?.showProgress) renderSteps(popover.footer, definition.steps, index ?? 0)
      },
      ...definition.options,
      steps: definition.steps.map(toDriveStep),
      onHighlighted: (_element, _step, { driver: instance }) => {
        const index = instance.getActiveIndex() ?? -1
        const id = stepIds[index]
        if (!id) return
        // Step-Events dienen nur der Auswertung; ein Fehler darf die Tour nicht stören.
        void tours.recordEvent(definition.id, 'step', id).catch(() => undefined)
        emit({ type: 'step', tourId: definition.id, stepId: id, index })
        followStep(instance, index)
      },
      onElementMissing: (_element, _step, { driver: instance }) => {
        if (finishing) return false
        const index = instance.getActiveIndex() ?? -1
        const check = definition.steps[index]?.done
        if (check) {
          // The action itself may remove the target. If it was cancelled instead, go back to the step that opens it again.
          if (check()) setTimeout(() => advance(instance, index), 0)
          else if (index > 0) setTimeout(() => instance.movePrevious(), 0)
          if (check() || index > 0) return false
        }
        const missing = stepId()
        error.value = texts.missingStep
        notifyError(error.value)
        emit({ type: 'unavailable', tourId: definition.id, stepId: missing })
        end('skipped', missing)
        return false
      },
      // driver.js nennt den Grund: "done" = Fertig auf dem letzten Schritt, sonst wurde die Tour geschlossen (Kreuz, Escape, Overlay).
      onDestroyStarted: (_element, _step, { driver: instance, reason }) => {
        end(reason === 'done' ? 'completed' : 'skipped')
        instance.destroy()
      }
    })
    active.value = true
    starting.value = false
    current.drive()
    emit({ type: 'start', tourId: definition.id })
  }

  /** Beim Verlassen der Seite aufrufen. */
  const dispose = () => {
    if (current && !finishing) {
      if (definition.keepPendingOnLeave) {
        finishing = true
        leaveStep()
        current.destroy()
        current = null
        active.value = false
      } else end('skipped')
    }
    disposed = true
  }

  return { progress, status, done, loaded, active, starting, error, load, opened, start, finish, moveTo, dispose }
}
