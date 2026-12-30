import { computed, ref, watch, type Ref } from 'vue'
import { useTimeoutFn } from '@vueuse/core'
import { changeCount, contents, modelChanges } from '@/utils/taskVariants'
import paths, { type GuideCheck, type GuideMessage, type GuideStep, type PathModelContext } from '@/services/learningPaths'

const DEBOUNCE_MS = 900
const POLL_MS = 300
const RETRY_MS = 10_000
const PRAISE_MS = 1200
const PRAISE = ['Sehr gut!', 'Genau so!', 'Prima!', 'Stark!']

/** Elements and connections only: moving or resizing them is no reason for another check. */
const readCanvas = (xml: string) => {
  const counts: Record<string, number> = {}
  const cells: (string | null)[][] = []
  for (const cell of new DOMParser().parseFromString(xml, 'text/xml').querySelectorAll('Cell')) {
    const type = cell.getAttribute('connectionId') || cell.getAttribute('diagramElementType')
    if (!type) continue
    counts[type] = (counts[type] ?? 0) + 1
    cells.push([type, ...['id', 'value', 'source', 'target'].map((name) => cell.getAttribute(name))])
  }
  return { counts, signature: JSON.stringify(cells) }
}

export interface GuideBackend {
  start: (guideStepId: string, xml: string, previousIssues: string[]) => Promise<{ state: GuideCheck; poll: () => Promise<GuideCheck> }>
  act: (guideStepId: string, action: 'acknowledge' | 'hint') => Promise<void>
  /** Loads the progress after a fulfilled check. */
  refresh: () => Promise<void>
}

const pathBackend = (context: Ref<PathModelContext | null>): GuideBackend => {
  const path = () => [context.value!.runId, context.value!.stepId] as const
  const replace = (modelId: string, next: PathModelContext | null) => {
    if (context.value?.modelId === modelId) context.value = next
  }
  return {
    start: async (guideStepId, xml, previousIssues) => {
      const [runId, stepId] = path()
      const state = (await paths.startGuideCheck(runId, stepId, guideStepId, xml, previousIssues)).data
      return { state, poll: async () => (await paths.guideCheck(runId, stepId, state.id)).data }
    },
    act: async (guideStepId, action) => {
      const modelId = context.value!.modelId
      replace(modelId, (await paths.guideStep(...path(), guideStepId, action)).data)
    },
    refresh: async () => {
      const modelId = context.value!.modelId
      replace(modelId, (await paths.modelContext(modelId)).data)
    }
  }
}

/**
 * Leads through the guided steps: starts checks when the canvas has what the step needs, shows the pirate's
 * answer and moves on. The backend owns the progress; this only holds what is shown right now.
 */
export const usePirateGuide = (context: Ref<Pick<PathModelContext, 'guide'> | null>, active: Ref<boolean>, xml: Ref<string>, startXml: Ref<string | null>, backend: GuideBackend = pathBackend(context as Ref<PathModelContext | null>)) => {
  const steps = computed<GuideStep[]>(() => context.value?.guide?.steps ?? [])
  const openStep = computed(() => steps.value.find((step) => !step.done) ?? null)
  // A finished step stays in view until its praise was read.
  const praisedId = ref<string | null>(null)
  const praise = ref('')
  const step = computed(() => steps.value.find((row) => row.id === praisedId.value) ?? openStep.value ?? steps.value[steps.value.length - 1] ?? null)
  const message = ref<GuideMessage | null>(null)
  const offerHint = ref(false)
  const checking = ref(false)
  const busy = ref(false)
  const offline = ref(false)
  const error = ref('')
  const canvas = computed(() => readCanvas(xml.value))
  const start = computed(() => (startXml.value ? contents(startXml.value) : null))
  // Hidden feedback is only given on request; otherwise trying things out would reveal the mistakes.
  const ready = computed(() => {
    const current = openStep.value
    if (!current || current.feedback === 'hidden') return false
    if (!Object.entries(current.required).every(([type, count]) => (canvas.value.counts[type] ?? 0) >= count)) return false
    // A given model already has the counts; it is worth a check once enough of it was worked on.
    return !start.value || !current.minChanges || changeCount(modelChanges(start.value, contents(xml.value))) >= current.minChanges
  })
  let previousIssues: string[] = []
  let checkedSignature = ''
  let generation = 0
  let praiseCount = 0

  const codeOf = (cause: unknown) => (cause as { response?: { status?: number; data?: { code?: string } } }).response
  /** True if the pirate should simply wait and try again. */
  const unavailable = async (cause: unknown) => {
    const response = codeOf(cause)
    if (response?.data?.code === 'GUIDE_STEP_CHANGED') {
      await backend.refresh().catch(() => undefined)
      return false
    }
    if (response?.status && response.status < 500) {
      error.value = 'Das hat nicht geklappt. Lade die Seite bitte neu.'
      return false
    }
    return true
  }

  const advance = () => {
    praisedId.value = null
    praise.value = ''
  }
  const praiseTimer = useTimeoutFn(advance, PRAISE_MS, { immediate: false })
  /** `waits`: the praise stays until the learner goes on. */
  const celebrate = async (done: GuideStep, text: string, waits: boolean) => {
    praisedId.value = done.id
    praise.value = text
    message.value = null
    offerHint.value = false
    await backend.refresh()
    if (!waits) praiseTimer.start()
  }

  // Dagu or the API may be away for a while; the guide waits instead of letting the learner skip.
  const retry = useTimeoutFn(() => void check(retrySilent), RETRY_MS, { immediate: false })
  let retrySilent = false
  const waitForService = (silent: boolean) => {
    offline.value = true
    retrySilent = silent
    retry.start()
  }

  const check = async (silent = false) => {
    const current = openStep.value
    if (!active.value || !current || current.trigger !== 'auto' || praisedId.value || checking.value) return
    const signature = canvas.value.signature
    const mine = ++generation
    const stale = () => mine !== generation || openStep.value?.id !== current.id
    checkedSignature = signature
    checking.value = true
    error.value = ''
    retry.stop()
    try {
      const started = await backend.start(current.id, xml.value, previousIssues)
      let state = started.state
      while (state.state === 'running' && !stale()) {
        await new Promise((resolve) => setTimeout(resolve, POLL_MS))
        state = await started.poll()
      }
      if (stale()) return
      if (state.state !== 'succeeded' || !state.result) return waitForService(silent)
      offline.value = false
      const result = state.result
      if (result.verdict === 'done') {
        if (silent) await celebrate(current, 'Das hast du ja schon!', true)
        else await celebrate(current, current.success ?? PRAISE[praiseCount++ % PRAISE.length], Boolean(current.success))
      } else if (!silent && signature === canvas.value.signature) {
        message.value = result.message
        offerHint.value = result.offerHint && !current.hintShown
        if (result.message) previousIssues = [...previousIssues, result.message.issueKey].slice(-50)
      }
    } catch (cause) {
      if (!stale() && await unavailable(cause)) waitForService(silent)
    } finally {
      if (mine === generation) checking.value = false
    }
  }
  const autoCheck = () => {
    if (ready.value && canvas.value.signature !== checkedSignature) void check()
  }
  const debounce = useTimeoutFn(autoCheck, DEBOUNCE_MS, { immediate: false })
  watch(() => canvas.value.signature, (signature) => {
    if (!active.value || signature === checkedSignature) return
    message.value = null
    debounce.start()
  })
  // Catches changes that arrived while another check was still running.
  watch(checking, (running) => { if (!running && !offline.value && canvas.value.signature !== checkedSignature) debounce.start() })

  watch([active, () => step.value?.id, praisedId], ([isActive, id, praised], [wasActive, previousId, wasPraised]) => {
    if (id !== previousId || isActive !== wasActive) {
      generation++
      checking.value = false
      message.value = null
      offerHint.value = false
      offline.value = false
      error.value = ''
      previousIssues = []
      retry.stop()
      debounce.stop()
    }
    if (!isActive) {
      praiseTimer.stop()
      advance()
    }
    // The canvas may already show what the new step asks for.
    if (isActive && !praised && (id !== previousId || wasPraised || !wasActive)) {
      checkedSignature = canvas.value.signature
      if (ready.value) void check(true)
    }
  }, { immediate: true })

  const act = async (action: 'acknowledge' | 'hint') => {
    const current = openStep.value
    if (!current || busy.value) return false
    busy.value = true
    error.value = ''
    try {
      await backend.act(current.id, action)
      offerHint.value = false
      return true
    } catch (cause) {
      if (await unavailable(cause)) error.value = 'Ich erreiche den Server gerade nicht. Versuche es gleich noch einmal.'
      return false
    } finally {
      busy.value = false
    }
  }
  // The learner sees that the pirate is still working once a check takes noticeably long.
  const slow = ref(false)
  const slowTimer = useTimeoutFn(() => { slow.value = true }, 4000, { immediate: false })
  watch(checking, (running) => {
    slow.value = false
    if (running) slowTimer.start()
    else slowTimer.stop()
  })

  return {
    steps, step, praise, message, offerHint, checking, slow, busy, offline, error,
    praising: computed(() => Boolean(praisedId.value)),
    waitsForLearner: computed(() => Boolean(praisedId.value) && !praiseTimer.isPending.value),
    check: () => check(), advance, act
  }
}

export type PirateGuide = ReturnType<typeof usePirateGuide>
