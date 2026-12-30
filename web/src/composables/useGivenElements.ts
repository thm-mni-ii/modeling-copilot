import { computed, type Ref } from 'vue'
import { useLocalStorage } from '@vueuse/core'
import type { TaskStartModel } from '@/services/api/types/guide'
import { contentOf, idOf, parse, serialize, typeOf } from '@/utils/taskGuide'
import { cleanModel, contents } from '@/utils/taskVariants'

/**
 * What the learner has done with the start model of a task variant. The marks compare ids and content and are not
 * stored; they say what was given, never whether it is right.
 */
export const useGivenElements = (start: Ref<TaskStartModel | null | undefined>, xml: Ref<string>) => {
  const visible = useLocalStorage('given-elements-visible', true)
  const original = computed(() => (start.value ? contents(start.value.xml) : new Map<string, string>()))
  const drawn = computed(() => (original.value.size && xml.value ? contents(xml.value) : new Map<string, string>()))
  const states = computed(() => Object.fromEntries([...original.value].filter(([id]) => drawn.value.has(id)).map(([id, content]) => [id, drawn.value.get(id) === content ? ('kept' as const) : ('changed' as const)])))
  const marks = computed(() => (visible.value ? states.value : {}))
  const changed = computed(() => Object.values(states.value).filter((state) => state === 'changed').length)
  const missing = computed(() => original.value.size - Object.keys(states.value).length)
  const protectedIds = computed(() => (start.value?.protected ? [...original.value.keys()] : []))

  /** The drawing with every given object as it was; own work and the position of objects still in place stay. */
  const restored = () => {
    if (!start.value) return xml.value
    const document = parse(cleanModel(xml.value))
    const root = document.querySelector('GraphDataModel > root')!
    const current = new Map(contentOf(document).map((cell) => [idOf(cell), cell]))
    const given = contentOf(parse(start.value.xml)).map((cell) => document.importNode(cell, true))
    const givenIds = new Set(given.map(idOf))
    for (const cell of current.values()) if (!typeOf(cell) && givenIds.has(cell.getAttribute('parent') ?? '')) cell.remove()
    // In their original order and before own work, so that parents precede their children.
    const own = contentOf(document).filter((cell) => !givenIds.has(idOf(cell)))
    for (const cell of given) {
      const old = current.get(idOf(cell))
      const place = old?.getAttribute('parent') === cell.getAttribute('parent') && !cell.hasAttribute('connectionId') ? old?.querySelector(':scope > Geometry') : null
      if (place) cell.querySelector(':scope > Geometry')?.replaceWith(place.cloneNode(true))
      old?.remove()
    }
    root.append(...given, ...own)
    return serialize(document)
  }
  return { visible, marks, changed, missing, protectedIds, restored, given: computed(() => original.value.size) }
}
