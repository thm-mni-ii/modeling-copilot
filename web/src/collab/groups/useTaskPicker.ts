import { reactive, ref, shallowRef } from 'vue'
import { notifyError } from '@/composables/useNotifications'
import taskService from '@/services/task/task.service'
import type { Task, TaskVersionInfo } from '@/services/api/types/task'

/** Aufgabe und Release wählen, wie im Import: Aufgaben einmal laden, Releases je Aufgabe, das neueste vorbelegt. */
export const useTaskPicker = () => {
  const tasks = shallowRef<Task[]>([])
  const loadingTasks = ref(false)
  const versions = reactive<Record<string, TaskVersionInfo[]>>({})
  const taskId = ref<string | null>(null)
  const versionId = ref<string | null>(null)

  const releaseLabel = (version: TaskVersionInfo) => (version.releaseName ? `${version.releaseName} · v${version.versionNumber}` : `v${version.versionNumber}`)

  const chooseTask = async (id: string | null) => {
    taskId.value = id
    versionId.value = null
    if (!id) return
    try {
      versions[id] ??= (await taskService.listVersions(id, 0, 100)).data.items.filter((version) => version.kind === 'release')
    } catch {
      notifyError('The releases of this task could not be loaded.')
      return
    }
    if (taskId.value === id) versionId.value = tasks.value.find((task) => task.id === id)?.latestReleaseId ?? versions[id][0]?.id ?? null
  }

  /** Leert die Wahl und lädt die Aufgaben beim ersten Mal. */
  const reset = async () => {
    taskId.value = null
    versionId.value = null
    if (tasks.value.length || loadingTasks.value) return
    loadingTasks.value = true
    try {
      tasks.value = (await taskService.list(0, 100, { visibility: 'published' })).data.items
    } catch {
      notifyError('Tasks could not be loaded.')
    } finally {
      loadingTasks.value = false
    }
  }

  return { tasks, loadingTasks, versions, taskId, versionId, releaseLabel, chooseTask, reset }
}
