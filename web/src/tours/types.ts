import type { Config, Side } from 'driver.js'

/** driver.js-Optionen einer Tour, ohne die Schritte und die Hooks, die die Engine für Events und Fortschritt besitzt. */
export type TourOptions = Omit<Config, 'steps' | 'onHighlighted' | 'onNextClick' | 'onDestroyStarted' | 'onElementMissing'>

export type TourButton = 'next' | 'previous' | 'close'
export type TourStatus = 'new' | 'seen' | 'completed' | 'skipped'

export interface TourStep {
  /** Muss zur Step-ID im Tour-Register der API (services/tours.py) passen. */
  id: string
  /** CSS-Selektor des hervorgehobenen Elements, bevorzugt [data-tour="..."]. Ohne Angabe erscheint der Schritt mittig, z. B. als Begrüßung.
   *  Eine Funktion liefert das Element selbst, z. B. aus einem Shadow-DOM, das ein Selektor nicht erreicht (driver.js ruft sie beim Anzeigen des Schritts auf). */
  element?: string | (() => Element | null | undefined)
  title: string
  description: string
  side?: Side
  /** Learning by doing: "next" stays disabled until this reactive check is true. */
  done?: () => boolean
  /** Continue by itself as soon as `done` becomes true; leave off while somebody is still typing. */
  auto?: boolean
  /** Offers to fill in an example, so that the step can be finished quickly. */
  preset?: { label: string; apply: () => void | Promise<void> }
  /** Labels several areas at once, for a look around within one step. */
  markers?: { element: string; label: string }[]
  /** Own label of the "next" button for this step. */
  nextLabel?: string
  /** Standard: zurück (ab Schritt 2), weiter, schließen. */
  buttons?: TourButton[]
  /** Weitere Selektoren, die während des Schritts bedienbar bleiben. */
  allowedElements?: string[]
}

export interface TourDefinition {
  /** Muss zur Tour-ID im Register der API (services/tours.py) passen. */
  id: string
  title: string
  description: string
  steps: TourStep[]
  /** Interaktionsmodus und Darstellung; ohne Angabe gelten die Standardwerte von driver.js. */
  options?: TourOptions
  /** `true` oder der Grund, warum die Tour gerade nicht startbar ist. */
  available?: () => true | string
  /** Brings the targets of the steps onto the screen before the tour starts. */
  prepare?: () => void | Promise<void>
  /** Leaving the page then keeps the tour open instead of marking it as skipped. */
  keepPendingOnLeave?: boolean
  /** Position in the recommended order; shown on the hint dot and in the tour list. */
  number?: number
  /** Language of the engine's buttons and messages; German by default. */
  locale?: 'de' | 'en'
  /** Design of the step popovers, the same names as for the tour list; "clean" by default. */
  theme?: 'clean' | 'journey'
}

/** Ereignisse einer Tour; Komponenten leiten sie als Emits weiter. */
export type TourEvent = { type: 'start'; tourId: string } | { type: 'step'; tourId: string; stepId: string; index: number } | { type: 'completed'; tourId: string } | { type: 'skipped'; tourId: string; stepId?: string } | { type: 'unavailable'; tourId: string; stepId?: string }
