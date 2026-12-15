import type { Router } from 'vue-router'
import type { Model } from '@/services/api/types/model'
import modelService from '@/services/model/model.service'
import { useModelWorkspaceStore } from '@/stores/modelWorkspace'
import type { Room, Workpiece } from '@/collab/kit/collabKitV1'
import { languagesOf, linkOf, type HostLink } from '@/collab/storage/workpiece'
import { collabSettings } from '@/collab/settings/collabSettings'

/** The own model that shares this workpiece, searched through all own models. */
const findLinkedModel = async (workpieceId: string): Promise<Model | null> => {
  for (let skip = 0; ; skip += collabSettings.sharing.apiPage) {
    // Only the shells; "My Models" does not show them, they open only through their room.
    const page = (await modelService.list(skip, collabSettings.sharing.apiPage, { linked: true })).data
    const found = page.items.find((model) => linkOf(model.preferences)?.workpieceId === workpieceId)
    if (found) return found
    if (skip + collabSettings.sharing.apiPage >= page.total) return null
  }
}

/**
 * Opens the own model of the workpiece, creating and linking it on first use. The editor only
 * loads a model when it mounts, and it writes its canvas into the workspace store meanwhile, so
 * editor and sharing flows keep their intermediate navigation. Gives back the ID of the opened model: the store
 * knows it only once the editor has loaded.
 */
export const openWorkpiece = async (router: Router, room: Room, workpiece: Workpiece, host?: HostLink): Promise<string | null> => {
  const workspace = useModelWorkspaceStore()
  const existing = await findLinkedModel(workpiece._id)
  if (router.currentRoute.value.name !== 'Models') await router.replace('/')
  if (existing) {
    await router.push(`/modeling/${existing.id}`)
    return existing.id
  }
  await workspace.startNew(workpiece.name, languagesOf(workpiece))
  // Linked before the first save, so its version comes from the workpiece and none is stored in the Copilot.
  await workspace.updatePreferences({ ...workspace.preferences, collab: { workpieceId: workpiece._id, roomId: room._id, ...(host ? { host } : {}) } })
  await workspace.save()
  if (!workspace.model) return null
  await router.push(`/modeling/${workspace.model.id}`)
  return workspace.model.id
}
