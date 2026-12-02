import { computed } from 'vue'
import { useCollabConnection } from '@/collab/connection/useCollabConnection'

/** In a room the shared state comes back at once, so the timeline cannot restore there; branching works. */
export const useRestoreBlock = () => {
  const { linkedWorkpieceId } = useCollabConnection()
  const restoreBlocked = computed(() => Boolean(linkedWorkpieceId.value))
  const restoreBlockedReason = 'In rooms, restoring is currently disabled. Use "Branch from here" instead.'
  return { restoreBlocked, restoreBlockedReason }
}
