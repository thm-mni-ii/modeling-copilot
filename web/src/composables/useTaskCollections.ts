import { ref } from 'vue'
import { notifyError } from '@/composables/useNotifications'
import taskCollectionService from '@/services/task/taskCollection.service'
import type { TaskCollection, TaskFavorites } from '@/services/api/types/task'

export function useTaskCollections() {
  const collections = ref<TaskCollection[]>([])
  const favorites = ref<TaskFavorites>({ taskIds: [], collectionIds: [] })

  let latestLoad = 0
  const load = async () => {
    const request = ++latestLoad
    try {
      const overview = (await taskCollectionService.overview()).data
      if (request !== latestLoad) return
      collections.value = overview.collections
      favorites.value = overview.favorites
    } catch {
      notifyError('Task collections could not be loaded.')
    }
  }

  // The server is the source of truth: reload after every change, including failed ones.
  const change = async (action: () => Promise<unknown>, message: string) => {
    try {
      await action()
      return true
    } catch {
      notifyError(message)
      return false
    } finally {
      await load()
    }
  }

  const toggleFavorite = (kind: 'tasks' | 'collections', id: string) => {
    const current = kind === 'tasks' ? favorites.value.taskIds : favorites.value.collectionIds
    return change(() => taskCollectionService.setFavorite(kind, id, !current.includes(id)), 'The favorite could not be saved.')
  }
  // A second click before the reload would repeat the same change instead of reverting it.
  const pendingTasks = new Set<string>()
  const toggleTask = async (collection: TaskCollection, taskId: string) => {
    const key = `${collection.id}:${taskId}`
    if (pendingTasks.has(key)) return
    pendingTasks.add(key)
    try {
      await change(() => taskCollectionService.setTask(collection.id, taskId, !collection.taskIds.includes(taskId)), 'The collection could not be changed.')
    } finally {
      pendingTasks.delete(key)
    }
  }
  const create = async (name: string, taskIds: string[] = []) => {
    const created: string[] = []
    await change(async () => {
      created.push((await taskCollectionService.create(name, taskIds)).data.id)
    }, 'The collection could not be created.')
    return created[0] ?? null
  }
  const reorder = (collection: TaskCollection, taskIds: string[]) => {
    // Shown at once, so a dropped row does not jump back while saving.
    collection.taskIds = taskIds
    return change(() => taskCollectionService.reorder(collection.id, taskIds), 'The new order could not be saved.')
  }
  const rename = (id: string, name: string) => change(() => taskCollectionService.rename(id, name), 'The collection could not be renamed.')
  const remove = (id: string) => change(() => taskCollectionService.remove(id), 'The collection could not be deleted.')

  return { collections, favorites, load, toggleFavorite, toggleTask, create, reorder, rename, remove }
}
