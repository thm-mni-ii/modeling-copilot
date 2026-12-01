import { shallowRef, watch } from 'vue'
import taskCollectionService from '@/services/task/taskCollection.service'
import { useUserStore } from '@/stores/userStore'
import type { TaskCollection } from '@/services/api/types/task'
import type { TaskOwnerKind } from '@/components/tasks/TaskOwnerIcon.vue'

/** Resolves owner kind and display name of tasks and collections. Name lookup requires administrator access. */
export function useTaskOwners(items: () => { ownerId: string }[]) {
  const userStore = useUserStore()
  // Seeded baseline tasks and collections have an empty owner ID.
  const ownerKind = ({ ownerId }: { ownerId: string }): TaskOwnerKind => !ownerId ? 'system' : ownerId === userStore.userId ? 'mine' : 'others'
  const ownerNames = shallowRef(new Map<string, string>())
  const ownerLabel = (ownerId: string | null | undefined) => {
    if (!ownerId) return 'System'
    return ownerNames.value.get(ownerId) ?? (ownerId === userStore.userId ? userStore.displayName : null) ?? ownerId
  }
  const knownOwnerIds = new Set<string>()
  watch(
    () => items().map(({ ownerId }) => ownerId),
    async (ownerIds) => {
      const pending = [...new Set(ownerIds)].filter((id) => /^\d+$/.test(id) && !knownOwnerIds.has(id))
      for (const id of pending) knownOwnerIds.add(id)
      for (let offset = 0; offset < pending.length; offset += 100) {
        try {
          const { data } = await taskCollectionService.ownerNames(pending.slice(offset, offset + 100))
          const updated = new Map(ownerNames.value)
          for (const [id, name] of Object.entries(data)) {
            if (name && name !== id) updated.set(id, name)
          }
          ownerNames.value = updated
        } catch {
          // The catalog remains usable with the token name or the stable owner ID.
        }
      }
    },
    { immediate: true }
  )
  return { ownerKind, ownerLabel }
}

/** Collections of every task, own collections first. */
export function taskAssignments(collections: TaskCollection[], ownerKind: (item: { ownerId: string }) => TaskOwnerKind) {
  const assignments = new Map<string, TaskCollection[]>()
  const priority: Record<TaskOwnerKind, number> = { mine: 0, others: 1, system: 2 }
  const ordered = [...collections].sort((a, b) => priority[ownerKind(a)] - priority[ownerKind(b)])
  for (const collection of ordered) {
    for (const taskId of collection.taskIds) {
      const current = assignments.get(taskId)
      if (current) current.push(collection)
      else assignments.set(taskId, [collection])
    }
  }
  return assignments
}
