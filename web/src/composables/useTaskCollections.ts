import { ref } from 'vue'
import { notifyError } from '@/composables/useNotifications'
import taskCollectionService from '@/services/task/taskCollection.service'
import type { TaskCollection, TaskFavorites } from '@/services/api/types/task'

export interface TaskMembershipChange {
  collectionId: string
  taskId: string
  included: boolean
}

export function useTaskCollections() {
  const collections = ref<TaskCollection[]>([])
  const favorites = ref<TaskFavorites>({ taskIds: [], collectionIds: [] })
  const loadError = ref(false)

  let latestLoad = 0
  const load = async () => {
    const request = ++latestLoad
    try {
      const overview = (await taskCollectionService.overview()).data
      if (request !== latestLoad) return
      collections.value = overview.collections
      favorites.value = overview.favorites
      loadError.value = false
    } catch {
      if (request === latestLoad) loadError.value = true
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
  const setMemberships = async (changes: TaskMembershipChange[]) => {
    const failed: TaskMembershipChange[] = []
    // Consecutive additions append in selection order.
    for (const change of changes) {
      const { collectionId, taskId, included } = change
      try {
        await taskCollectionService.setTask(collectionId, taskId, included)
        const collection = collections.value.find(({ id }) => id === collectionId)
        if (collection) {
          collection.taskIds = included ? [...new Set([...collection.taskIds, taskId])] : collection.taskIds.filter((id) => id !== taskId)
        }
      } catch {
        failed.push(change)
      }
    }
    await load()
    return failed
  }
  const create = async (name: string, taskIds: string[] = []) => {
    let created: TaskCollection | undefined
    await change(async () => {
      created = (await taskCollectionService.create(name, taskIds)).data
      collections.value = [...collections.value, created].sort((a, b) => a.name.localeCompare(b.name))
    }, 'The collection could not be created.')
    return created?.id ?? null
  }
  const reorder = (collection: TaskCollection, taskIds: string[]) => change(async () => {
    const previous = collection.taskIds
    collection.taskIds = taskIds
    const optimistic = collection.taskIds
    try {
      await taskCollectionService.reorder(collection.id, taskIds)
    } catch (error) {
      if (collection.taskIds === optimistic) collection.taskIds = previous
      throw error
    }
  }, 'The new order could not be saved. Try moving the task again.')
  const rename = (id: string, name: string) => change(async () => {
    await taskCollectionService.rename(id, name)
    const collection = collections.value.find((item) => item.id === id)
    if (collection) collection.name = name
  }, 'The collection could not be renamed.')
  const remove = (id: string) => change(async () => {
    await taskCollectionService.remove(id)
    collections.value = collections.value.filter((collection) => collection.id !== id)
    favorites.value.collectionIds = favorites.value.collectionIds.filter((favoriteId) => favoriteId !== id)
  }, 'The collection could not be deleted.')

  return { collections, favorites, loadError, load, toggleFavorite, setMemberships, create, reorder, rename, remove }
}
