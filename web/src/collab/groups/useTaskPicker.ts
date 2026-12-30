import { computed, ref, shallowRef } from 'vue'
import { notifyError } from '@/composables/useNotifications'
import taskService from '@/services/task/task.service'
import type { Task } from '@/services/api/types/task'

/** Aufgabe wählen, wie im Import: Aufgaben einmal laden; es gilt immer der veröffentlichte Stand. */
export const useTaskPicker = () => {
  const tasks = shallowRef<Task[]>([])
  const loadingTasks = ref(false)
  const taskId = ref<string | null>(null)
  const versionId = computed(() => tasks.value.find((task) => task.id === taskId.value)?.latestReleaseId ?? null)

  /** Leert die Wahl und lädt die Aufgaben beim ersten Mal. */
  const reset = async () => {
    taskId.value = null
    if (tasks.value.length || loadingTasks.value) return
    loadingTasks.value = true
    try {
      tasks.value = (await taskService.list(0, 100, { visibility: 'published' })).data.items.filter((task) => task.latestReleaseId)
    } catch {
      notifyError('Tasks could not be loaded.')
    } finally {
      loadingTasks.value = false
    }
  }

  return { tasks, loadingTasks, taskId, versionId, reset }
}
