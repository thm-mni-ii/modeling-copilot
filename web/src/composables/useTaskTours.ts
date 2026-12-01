import { nextTick, watch, type Ref } from 'vue'
import { useTours } from '@/composables/useTours'
import { taskTourDefinitions } from '@/tours/tasks'
import type { TaskTourContext } from '@/tours/taskTourContext'

/**
 * Registers the tours of the tasks page. The overview opens by itself until it was closed or finished.
 * `ready` is set once the page data is shown; `showPlan` opens the tour plan after any of these tours ended.
 */
export function useTaskTours(context: TaskTourContext, ready: Ref<boolean>, showPlan: () => void) {
  const { tours, register, start, on } = useTours()
  const definitions = taskTourDefinitions(context)
  const tourIds = definitions.map((definition) => definition.id)
  definitions.forEach(register)

  const overviewId = tourIds[0]
  const overview = () => tours.value.find((tour) => tour.id === overviewId)
  let decided = false
  watch(
    () => ready.value && Boolean(overview()?.loaded),
    async (loaded) => {
      if (!loaded || decided) return
      decided = true
      if (!overview()?.pending) return
      await nextTick()
      void start(overviewId)
    }
  )
  on((event) => {
    if ((event.type === 'completed' || event.type === 'skipped') && tourIds.includes(event.tourId)) showPlan()
  })

  return { tourIds }
}
