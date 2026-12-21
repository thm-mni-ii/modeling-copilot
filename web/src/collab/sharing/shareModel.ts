import { computed, reactive, ref, readonly, watch } from 'vue'
import type { AxiosError } from 'axios'
import type { RouteLocationNormalized, Router } from 'vue-router'
import httpClient from '@/services/api/httpClient'
import modelService from '@/services/model/model.service'
import { cloneJson } from '@/model/ModelSnapshot'
import { notifyError, notifySuccess, notifyWarning } from '@/composables/useNotifications'
import type { Model } from '@/services/api/types/model'
import { useModelWorkspaceStore } from '@/stores/modelWorkspace'
import { apiErrorMessage, loadCollabKit } from '@/collab/kit/collabKit'
import type { Right } from '@/collab/kit/collabKitV1'
import { openWorkpiece } from '@/collab/connection/openWorkpiece'
import type { HistoryMode } from '@/collab/converters/model/modelHistory'
import { forgetRoomHistory, keepRoomAsOwnModel, saveRoomAsNewModel, writeRoomToPrivateModel } from '@/collab/historyBuilder/fromRoom'
import { buildRoomHistory, roomHistoryStart } from '@/collab/historyBuilder/toRoom'
import { CELLS_MAP, linkOf, newWorkpiece } from '@/collab/storage/workpiece'
import { languagesIn, xmlOf, type ModelUnit } from '@/collab/converters/model/modelUnits'
import { collabSettings, loadCollabSettings } from '@/collab/settings/collabSettings'
import type { LeaveTarget } from './shareChoices'

/** What the host answers in the dialog before the link; visitors always see. */
export interface ShareOptions {
  anonymous: boolean
  edit: boolean
  comment: boolean
}

/** What the host picks in the dialog before the link, and what the dialog with the link shows afterwards. It lives here and not in a component, as the editor is rebuilt while sharing. */
// Anonymous, edit, task and history come from the collab settings; comments have no switch in the dialog.
const defaultChoice = () => ({ ...collabSettings.shareDefaults, comment: true })
export const shareChoice = reactive(defaultChoice())

// The editor does not use the comments of collab-kit yet; until then the switch is hidden, visitors keep `speak`.
export const COMMENTS_ENABLED = false

/** What this browser shares: room, workpiece and the two models attached. Only one is shared at a time. */
interface Share {
  roomId: string
  workpieceId: string
  /** The ID of the host, so everyone can tell whose cursor is the presenter's; empty for a share stored before this was kept. */
  hostId: string
  /** The short code next to the link that leads to the room; null for visitors and for a share from before codes. */
  code: string | null
  /** The host's private model; it stays unlinked while sharing. Null for visitors. */
  privateModelId: string | null
  /** The model linked to the workpiece, open in the editor; it has no access after closing and is deleted. */
  linkedModelId: string | null
}

const SHARE_KEY = 'collabShare'

/** What the browser kept of the share before a reload; a stored value of another shape counts as none. */
const storedShare = (): Share | null => {
  try {
    const stored = JSON.parse(localStorage.getItem(SHARE_KEY) ?? 'null') as Partial<Share> | null
    return typeof stored?.roomId === 'string' && typeof stored.workpieceId === 'string' ? ({ ...stored, hostId: typeof stored.hostId === 'string' ? stored.hostId : '', code: typeof stored.code === 'string' ? stored.code : null } as Share) : null
  } catch {
    return null
  }
}

const current = ref<Share | null>(storedShare())
export const currentShare = readonly(current)

// Kept across a reload, so the sidebar still knows a share is running; localStorage may be unavailable.
watch(
  current,
  (share) => {
    try {
      if (share) localStorage.setItem(SHARE_KEY, JSON.stringify(share))
      else localStorage.removeItem(SHARE_KEY)
    } catch {
      // The share then just starts over after a reload.
    }
  },
  { deep: true }
)
// All tabs of the browser read the same share; if one tab ends it, the others learn of it through the storage event.
window.addEventListener('storage', (event) => {
  if (event.key === SHARE_KEY) current.value = storedShare()
})

/** Whether the model is the shared one; without a linked model (the visitor is just joining) any counts. */
export const isSharedModel = (modelId: unknown) => Boolean(current.value) && (!current.value?.linkedModelId || current.value.linkedModelId === modelId)

// The tab with the shared model announces itself on the channel, signs off and answers when asked.
const tabs = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel(SHARE_KEY)

/** Whether another tab has the shared model open; null while the answer to the question is pending. */
export const sharedTabOpen = ref<boolean | null>(null)

const inSharedTab = () => Boolean(current.value?.linkedModelId) && useModelWorkspaceStore().model?.id === current.value?.linkedModelId

tabs?.addEventListener('message', (event: MessageEvent<string>) => {
  if (event.data === 'ping' && inSharedTab()) tabs.postMessage('here')
  else if (event.data === 'here') sharedTabOpen.value = answered = true
  else if (event.data === 'gone') sharedTabOpen.value = false
  // In einem anderen Tab wurde „Keep open“ geklickt: die Rückfrage hier hat sich erledigt.
  else if (event.data === 'kept') idleWarning.value = false
})

let answered = false

/** Asks whether the tab with the shared model is open; without an answer shortly it counts as closed. `reset: false` keeps the last answer until then, so nothing flickers. */
export const askSharedTab = (reset = true) => {
  if (reset) sharedTabOpen.value = null
  if (!tabs) return void (sharedTabOpen.value = false)
  answered = false
  tabs.postMessage('ping')
  setTimeout(() => answered || (sharedTabOpen.value = false), collabSettings.sharing.tabCheckMs)
}

/** Announces the tab while it has the shared model in the editor, and signs it off on closing or leaving; for CollabConnector. */
export const announceSharedTab = () => {
  const stop = watch(inSharedTab, (here, was) => (here ? tabs?.postMessage('here') : was && tabs?.postMessage('gone')), { immediate: true })
  const gone = () => inSharedTab() && tabs?.postMessage('gone')
  window.addEventListener('pagehide', gone)
  return () => {
    gone()
    stop()
    window.removeEventListener('pagehide', gone)
  }
}

/** Set for a visitor once the host has closed the room; the dialog to save the local copy listens to it. */
export const hostClosed = ref(false)

/** Set for a visitor together with `hostClosed` when the room is no longer reachable, as `checkShareGone` finds it, and not closed by the host. */
export const roomGone = ref(false)

/** Set for a visitor while the host has been gone from the room for a while, as the presence tells it. */
export const hostAway = ref(false)

/** Fails with the reason the backend names (`{ code, message }`), else with the message of the error. */
const request = async <Value>(run: () => Promise<{ data: Value }>) => {
  try {
    return (await run()).data
  } catch (error) {
    throw new Error(apiErrorMessage(error))
  }
}

/** How far the history is written while sharing, for the dialog; null when nothing is being written. */
export const shareProgress = ref<{ done: number; total: number } | null>(null)

/** Whether the host presents: then everyone sees only the host's cursor and selection. Announced by the host through presence. */
export const presenting = ref(false)

/** Whether the host is presenting, as a visitor learns it from presence; the host reads `presenting`. */
export const hostPresenting = ref(false)

/** What the visitor may do here, as the session and CK tell it; the host may do everything. `locked` is the host leaving. */
export const visitorRights = reactive({ edit: false, comment: false, locked: false, autoLocked: false })

/** Which color each person has: the host hands them out and announces them, the visitors read them from the host's presence. */
export const personColors = ref<Record<string, string>>({})

/** What the host announced through presence for the visitors, which comes at once; CK tells it only after a reconnect, `speak` never. */
export const announcedRights = ref<{ edit: boolean; comment: boolean; anonymous: boolean } | null>(null)

/** What the host set for visitors, shown by the switches in the sidebar and the buttons on the canvas alike. */
export const shareSettings = reactive({ joinable: true, edit: true, comment: true, anonymous: false })
export const settingsLoaded = ref(false)
const settingsSaving = ref(false)
export const shareSettingsBusy = () => !settingsLoaded.value || settingsSaving.value

type SettingKey = keyof typeof shareSettings

/** Reads the settings once per share, so a reload shows what is set and not the defaults. */
export const loadShareSettings = async () => {
  if (settingsLoaded.value || !current.value) return
  try {
    Object.assign(shareSettings, await readShareSettings())
    settingsLoaded.value = true
  } catch (error) {
    notifyError(`The settings could not be read: ${(error as Error).message}`)
  }
}

/** Flips one setting and sends it; the value counts, and is announced, only once it is set. */
export const toggleShareSetting = async (key: SettingKey) => {
  if (shareSettingsBusy()) return
  settingsSaving.value = true
  const next = !shareSettings[key]
  try {
    if (key === 'joinable') await setJoinable(next)
    else await setVisitorRights({ edit: shareSettings.edit, comment: shareSettings.comment, anonymous: shareSettings.anonymous, [key]: next })
    shareSettings[key] = next
  } catch (error) {
    notifyError(`The setting was not changed: ${(error as Error).message}`)
  } finally {
    settingsSaving.value = false
  }
}

/** A switch of the host, the same in the sidebar and in the bar at the canvas; `sidebarOnly` is missing in the bar. `label` is the short, fixed name of the tile in the sidebar, `title` the tooltip. */
export interface HostToggle {
  key: string
  label: string
  on: boolean
  icon: string
  title: string
  toggle: () => void
  sidebarOnly?: boolean
}

// One source for sidebar and ModeBar, so icons and texts stay the same in both places.
export const hostToggles = computed<HostToggle[]>(() => {
  const { joinable, edit, comment, anonymous } = shareSettings
  return [
    { key: 'joinable', label: 'New visitors', sidebarOnly: true, on: joinable, icon: joinable ? 'mdi-account-plus-outline' : 'mdi-account-off-outline', title: joinable ? 'New visitors may join' : 'No new visitors', toggle: () => void toggleShareSetting('joinable') },
    { key: 'edit', label: 'Editing', on: edit, icon: edit ? 'mdi-pencil' : 'mdi-pencil-off', title: edit ? 'Visitors may edit' : 'Visitors may not edit', toggle: () => void toggleShareSetting('edit') },
    ...(COMMENTS_ENABLED ? [{ key: 'comment', label: 'Comments', on: comment, icon: comment ? 'mdi-comment-outline' : 'mdi-comment-off-outline', title: comment ? 'Visitors may comment' : 'Visitors may not comment', toggle: () => void toggleShareSetting('comment') }] : []),
    { key: 'anonymous', label: 'Anonymous', on: anonymous, icon: anonymous ? 'mdi-incognito' : 'mdi-account-outline', title: anonymous ? 'Visitors are anonymous' : 'Visitors are named', toggle: () => void toggleShareSetting('anonymous') },
    { key: 'present', label: 'Presenting', on: presenting.value, icon: 'mdi-cursor-default-outline', title: presenting.value ? 'Stop presenting' : 'Presentation mode: others only see your cursor', toggle: () => (presenting.value = !presenting.value) }
  ]
})

/** Which dialog is open; it lives here and not in a component, as the editor and its sidebar are rebuilt while sharing and leaving. */
export const shareDialog = ref<'ask' | 'link' | 'quit' | 'leave' | null>(null)

// Every share starts with the choice from the collab settings; whoever was not connected yet reads them here for the first time.
watch(shareDialog, async (dialog) => {
  if (dialog !== 'ask') return
  await loadCollabKit()
    .then((ck) => loadCollabSettings(ck, 'shareDefaults'))
    .catch(() => undefined)
  if (shareDialog.value === 'ask') Object.assign(shareChoice, defaultChoice())
})

/** The link of a room; the router builds it, as the app keeps its routes behind a hash. */
export const shareLink = (router: Router, roomId: string) => new URL(router.resolve({ name: 'Join', params: { roomId } }).href, window.location.origin).href

/** Shares the open model: creates room and workpiece at the backend, writes the state, opens the room model. Gives back the link. */
/** With `task`, the task of the model comes along; the backend reads it from the model. `history` tells how much of the private versions goes into the workpiece. */
export const shareModel = async (router: Router, { history = 'none', ...options }: ShareOptions & { task: boolean; history?: HistoryMode }) => {
  // Another model is shared already: ending it needs its editor, so it is closed there first.
  if (current.value && !isSharedModel(useModelWorkspaceStore().model?.id)) throw new Error('Another model is already shared. Quit that sharing first.')
  // A second share saves and closes the first one beforehand, as on leaving.
  if (current.value) await leaveShare(router, 'version')

  const workspace = useModelWorkspaceStore()
  // The private model holds the state the host saves a version onto later; with nothing open, it does already.
  if (!workspace.model || workspace.dirty || workspace.taskEditDirty) await workspace.save()
  const privateModel = workspace.model
  if (!privateModel) throw new Error('The model could not be saved before sharing.')
  const xml = workspace.data.xml
  const languages = cloneJson(workspace.languages)

  const { name, contract, units } = newWorkpiece('', privateModel.name, languages, history)
  const task = options.task && Boolean(workspace.taskReference)
  const shared = await request(() => httpClient.post<{ roomId: string; workpieceId: string; hostId: string; created: boolean; code: string | null }>('/v1/share', { name, contract, units, ...options, task, modelId: privateModel.id }))
  const ck = await loadCollabKit()
  const [room, workpiece] = await Promise.all([ck.rooms.get(shared.roomId), ck.workpieces.get(shared.workpieceId)])
  // The host already shares: the workpiece holds the live state, which must not be overwritten.
  if (shared.created) {
    // The plain task is in the CK task already; what was marked or added privately goes along.
    const edit = workspace.taskEdit?.document
    const contentHtml = workspace.taskVersion?.data.contentHtml
    try {
      await buildRoomHistory(ck, workpiece, { model: privateModel, mode: history, xml, languages, task: task && edit && contentHtml ? { document: edit, contentHtml } : null }, (done, total) => (shareProgress.value = { done, total }))
    } catch (error) {
      // The room is open with a half written workpiece, and another try would take it as shared already: end the share.
      await httpClient.post('/v1/share/close').catch(() => undefined)
      throw error
    } finally {
      shareProgress.value = null
    }
  }

  const linkedModelId = await openWorkpiece(router, room, workpiece, { modelId: privateModel.id, ...(await roomHistoryStart(ck, workpiece)) })
  current.value = { roomId: shared.roomId, workpieceId: shared.workpieceId, hostId: shared.hostId, code: shared.code, privateModelId: privateModel.id, linkedModelId }
  return shareLink(router, shared.roomId)
}

/** Joins with the code of a share, in any case; the backend finds the room, then it goes on as through the link. */
export const joinByCode = async (router: Router, code: string) => {
  let roomId: string
  try {
    roomId = (await httpClient.post<{ roomId: string }>('/v1/share/join-code', { code })).data.roomId
  } catch (error) {
    if ((error as AxiosError).response?.status === 404) throw new Error('No shared model has this code.')
    throw new Error(apiErrorMessage(error))
  }
  return joinShare(router, roomId)
}

/** Joins through the link and opens the workpiece; the host of the room passes as host. */
export const joinShare = async (router: Router, roomId: string) => {
  const joined = await request(() => httpClient.post<{ roomId: string; workpieceId: string; role: 'host' | 'visitor'; hostId: string }>('/v1/share/join', { roomId }))
  const ck = await loadCollabKit()
  const [room, workpiece] = await Promise.all([ck.rooms.get(joined.roomId), ck.workpieces.get(joined.workpieceId)])
  if (joined.role === 'host') return openWorkpiece(router, room, workpiece)
  // Set before the editor mounts, so the connection of the visitor finds the share.
  current.value = { roomId, workpieceId: joined.workpieceId, hostId: joined.hostId, code: null, privateModelId: null, linkedModelId: null }
  // The ID from openWorkpiece, not from the store: on switching to an existing model the store still holds the one before.
  try {
    current.value = { ...current.value, linkedModelId: await openWorkpiece(router, room, workpiece) }
  } catch (error) {
    // Without a room model the share would count for every model and stay in the browser.
    current.value = null
    throw error
  }
}

/** Room and the visitors' group of the own share, as the rights and the settings need them. */
const visitorGroup = async () => {
  if (!current.value) throw new Error('Nothing is shared.')
  const ck = await loadCollabKit()
  const room = await ck.rooms.get(current.value.roomId)
  const share = room.settings.share as { groups: { visitors: string }; joinable?: boolean; before?: { rights: Right[]; anonymous: boolean } }
  return { ck, share, groupId: share.groups.visitors, scope: { kind: 'room', id: room._id } }
}

/** What the switches in the sidebar show; while locked for leaving, the rights from before the lock. */
export const readShareSettings = async (): Promise<ShareOptions & { joinable: boolean }> => {
  const { ck, share, groupId, scope } = await visitorGroup()
  // CK answers either for a group or for a place, not both, so the group is picked here.
  const grant = (await ck.grants.list({ scope })).find((item) => item.groupId === groupId)
  const { rights, anonymous } = share.before ?? { rights: grant?.rights ?? [], anonymous: grant?.anonymous === true }
  return { joinable: share.joinable !== false, anonymous, edit: rights.includes('edit'), comment: rights.includes('speak') }
}

/** The rights of the visitors at the room, anonymity included; they always have `see`. */
export const setVisitorRights = async ({ edit, comment, anonymous }: ShareOptions) => {
  const { ck, groupId, scope } = await visitorGroup()
  const rights: Right[] = ['see', ...(comment ? (['speak'] as const) : []), ...(edit ? (['edit'] as const) : [])]
  await ck.grants.set({ groupId, scope, rights, anonymous })
}

/** Closes the link for new visitors or opens it again; those already in stay, rights stay. */
export const setJoinable = (joinable: boolean) => request(() => httpClient.put('/v1/share/joinable', { joinable }))

/** Locks the room while the host decides: no one else joins, visitors may no longer edit. */
export const lockShare = () => request(() => httpClient.put('/v1/share/open', { open: false }))

/** Locks the room right on "Quit sharing", so everyone keeps the state the host is about to save, and opens the dialog. */
export const openQuitDialog = async () => {
  await lockShare()
  shareDialog.value = 'quit'
}

/** Opens the room again after a cancel and gives the visitors their rights back. */
export const reopenShare = () => request(() => httpClient.put('/v1/share/open', { open: true }))

/**
 * Writes what the room added into the host's private model, as an evaluation needs a saved submission;
 * gives back that model. What is open becomes a version of the room first, so the room goes on after it.
 */
export const saveRoomCheckpoint = async () => {
  const share = current.value
  if (!share?.privateModelId) throw new Error('Only the host can evaluate the model.')
  const workspace = useModelWorkspaceStore()
  if (workspace.dirty) await workspace.save()
  await writeRoomToPrivateModel(share.privateModelId, share.workpieceId, { xml: workspace.data.xml, languages: cloneJson(workspace.languages) })
  return share.privateModelId
}

/** Where the guard stopped someone on their way out; once they have decided, they go there. */
export const pendingTarget = ref<RouteLocationNormalized | null>(null)

/** Leaves the room model and opens `model`, or the place the guard stopped; the backend deletes the linked model on `leave` or `close`. */
const leaveLinked = async (router: Router, model: Model | null) => {
  const target = pendingTarget.value
  pendingTarget.value = null
  current.value = null
  idleWarning.value = false
  settingsLoaded.value = false
  presenting.value = false
  personColors.value = {}
  hostClosed.value = false
  roomGone.value = false
  hostAway.value = false
  visitorRights.locked = false
  visitorRights.autoLocked = false
  Object.assign(shareChoice, defaultChoice())
  forgetRoomHistory()
  await router.replace('/')
  if (target) await router.push(target.fullPath)
  else if (model) await router.push(`/modeling/${model.id}`)
}

/**
 * Keeps host and visitors from walking out of the shared model unnoticed: logo, home, the menu and the
 * back button of the browser are stopped and the dialog to leave opens instead (vue-router stops
 * the navigation in `beforeEach`; the tab closing only gets the standard warning of the browser through
 * `beforeunload`, a dialog of the page is not possible there). The sharing's own way out clears `current` first.
 */
export const guardShareLeave = (router: Router) => {
  const removeGuard = router.beforeEach((to, from) => {
    const share = current.value
    if (!share?.linkedModelId || from.name !== 'Modeling' || from.params.modelId !== share.linkedModelId) return true
    if (to.name === 'Modeling' && to.params.modelId === share.linkedModelId) return true
    // A dialog is open already; it asks, and the target of the first attempt stays.
    if (shareDialog.value === 'quit' || shareDialog.value === 'leave' || hostClosed.value) return false
    pendingTarget.value = to
    if (share.privateModelId) {
      openQuitDialog().catch((error) => {
        pendingTarget.value = null
        notifyError(`Sharing could not be quit: ${(error as Error).message}`)
      })
    } else {
      shareDialog.value = 'leave'
    }
    return false
  })
  const warn = (event: BeforeUnloadEvent) => {
    if (current.value) event.preventDefault()
  }
  window.addEventListener('beforeunload', warn)
  return () => {
    removeGuard()
    window.removeEventListener('beforeunload', warn)
  }
}

/**
 * The host leaves the room: lock, save, only then close. If saving fails, the room stays locked
 * and open for another try; `reopenShare` cancels. `name` is the name of the new model.
 */
export const leaveShare = async (router: Router, target: LeaveTarget, name?: string) => {
  const share = current.value
  if (!share?.privateModelId) throw new Error('Only the host can close the room.')
  const workspace = useModelWorkspaceStore()
  await lockShare()
  const state = { xml: workspace.data.xml, languages: cloneJson(workspace.languages) }
  // Discarding writes nothing: the private model holds what it had when sharing began, and that is what opens.
  const saved = target === 'discard' ? (await modelService.get(share.privateModelId)).data : target === 'version' ? await writeRoomToPrivateModel(share.privateModelId, share.workpieceId, state) : await saveRoomAsNewModel(share.privateModelId, share.workpieceId, name ?? workspace.data.name, state)
  await request(() => httpClient.post('/v1/share/close'))
  await leaveLinked(router, saved)
}

/**
 * A visitor keeps the state held locally as an own model or drops it. Going always works: the
 * backend takes the visitor out of the room as far as it still can, and a refusal does not hold them.
 */
export const leaveAsVisitor = async (router: Router, keep: boolean, name?: string) => {
  const workspace = useModelWorkspaceStore()
  const saved = keep ? await keepRoomAsOwnModel(name ?? workspace.data.name, { xml: workspace.data.xml, languages: cloneJson(workspace.languages) }) : null
  const roomId = current.value?.roomId
  if (roomId) await httpClient.post('/v1/share/leave', { roomId }).catch(() => undefined)
  await leaveLinked(router, saved)
}

/** Whether the share of the host ends soon for lack of changes; the dialog then asks. */
export const idleWarning = ref(false)

/** Gefragt wird im Tab mit dem geteilten Modell; in den anderen Editor-Tabs nur, wenn es keinen gibt, sonst endet der Share unbemerkt. */
export const showIdleWarning = computed(() => idleWarning.value && (inSharedTab() || sharedTabOpen.value === false))

/** Keeps the room open: the time without changes starts again. */
export const keepShare = async () => {
  await reopenShare()
  idleWarning.value = false
  tabs?.postMessage('kept')
}

/**
 * Saves what an ended share left in its workpiece as a version of the private model, then closes the share;
 * the state comes from collab-kit, so this works whether the room model is open or not.
 */
const finishEndedShare = async (router: Router, workpieceId: string, privateModelId: string) => {
  const ck = await loadCollabKit()
  const [workpiece, { units }] = await Promise.all([ck.workpieces.get(workpieceId), ck.workpieces.unitsAt<ModelUnit>(workpieceId, { map: CELLS_MAP })])
  const workspace = useModelWorkspaceStore()
  const linked = current.value?.workpieceId === workpieceId ? current.value.linkedModelId : null
  // Auch ein Tab, der den Share nicht selbst gestartet hat, zeigt das Raummodell: erkennbar am Link im Modell.
  const inRoom = (Boolean(linked) && workspace.model?.id === linked) || linkOf(workspace.preferences)?.workpieceId === workpieceId
  let saved: Model | null = null
  try {
    // A workpiece that was never written has nothing to save.
    const xml = xmlOf(units)
    if (xml) saved = await writeRoomToPrivateModel(privateModelId, workpieceId, { xml, languages: languagesIn(new Map(units), workpiece) })
  } catch (error) {
    // A deleted model has nothing to save into; anything else is tried again with the next check.
    if ((error as AxiosError).response?.status !== 404) throw error
  }
  await request(() => httpClient.post('/v1/share/close'))
  idleWarning.value = false
  // „Quit sharing“ kann noch offen sein: es gibt nichts mehr zu entscheiden. Wohin der Host wollte, merkt sich `pendingTarget`.
  shareDialog.value = null
  if (saved) notifySuccess(`Sharing ended after a while without changes. The state was saved as a version of "${saved.name}".`)
  // Ohne eigenes Ziel geht es zur Startseite, nicht zurück in den Editor.
  if (inRoom) await leaveLinked(router, null)
  else {
    pendingTarget.value = null
    current.value = null
  }
}

let checking = false

/** Der Tab zeigt noch das Raummodell eines Shares, den ein anderer Tab geschlossen hat; das Backend hat es gelöscht, der Host geht zur Startseite. */
const leaveGoneRoom = async (router: Router) => {
  const host = linkOf(useModelWorkspaceStore().preferences)?.host
  // Mit `current` und offenem Dialog verlässt dieser Tab den Raum gerade selbst; ohne `current` ist der Dialog verwaist.
  if (!host || (shareDialog.value && current.value)) return
  shareDialog.value = null
  notifySuccess('Sharing ended.')
  await leaveLinked(router, null)
}

/** Asks the backend about the own share: warns before it ends for lack of changes, and saves and closes an ended one. */
export const checkIdleShare = async (router: Router) => {
  // A visitor has no share of their own to look after.
  if (checking || (current.value && !current.value.privateModelId)) return
  checking = true
  try {
    const { data } = await httpClient.get<{ roomId: string; workpieceId: string | null; ended: boolean; endingSoon: boolean; modelId: string | null }>('/v1/share')
    idleWarning.value = data.endingSoon
    // Bei jeder Prüfung neu fragen: ein abgestürzter oder verworfener Tab meldet sich nicht ab.
    if (data.endingSoon && !inSharedTab()) askSharedTab(false)
    // Der Raum des Hosts bleibt nach dem Schließen bestehen, nur ohne Werkstück: dann ist der Share weg.
    if (!data.workpieceId) {
      await leaveGoneRoom(router)
      return
    }
    // A share from before the backend kept the model is known only to the browser that started it.
    const modelId = data.modelId ?? (current.value?.roomId === data.roomId ? current.value.privateModelId : null)
    if (data.ended && data.workpieceId && modelId) {
      const { workpieceId } = data
      const finish = () => finishEndedShare(router, workpieceId, modelId)
      // Mehrere Tabs desselben Hosts: nur einer speichert, die anderen prüfen später wieder (dann gibt es den Share nicht mehr).
      if (navigator.locks) await navigator.locks.request('share-finish', { ifAvailable: true }, (lock) => (lock ? finish() : undefined))
      else await finish()
    }
  } catch (error) {
    // No share, or no answer: the next check asks again.
    if ((error as AxiosError).response?.status === 404) {
      idleWarning.value = false
      await leaveGoneRoom(router)
    } else console.warn('The share could not be checked.', error)
  } finally {
    checking = false
  }
}

/**
 * A host who comes back asks for the share they left: that wakes the sweep of the backend, which opens
 * a room it locked because the host was gone, and tells what happened meanwhile. Visitors skip it, and
 * a host with no share just gets nothing back.
 */
export const resumeShare = async () => {
  const share = current.value
  if (share && !share.privateModelId) return
  try {
    const { data } = await httpClient.get<{ workpieceId: string | null; autoLocked: boolean }>('/v1/share')
    if (data.autoLocked) notifyWarning('Your share was paused while you were away and the visitors were removed. It continues now; they can rejoin through the link.')
  } catch {
    // Nothing is shared, or the backend is not reachable; the connection goes on either way.
  }
}

/**
 * The browser keeps the share of a host across sign-ins, so it may belong to another account or have
 * ended meanwhile. What the backend no longer gives this user as their share is forgotten here, or the
 * sidebar stays stuck on it. No answer at all (network) changes nothing.
 */
export const dropStaleShare = async () => {
  const share = current.value
  if (!share?.privateModelId) return
  try {
    const { data } = await httpClient.get<{ roomId: string; workpieceId: string | null }>('/v1/share')
    if (data.roomId === share.roomId && data.workpieceId === share.workpieceId) return
  } catch (error) {
    if ((error as AxiosError).response?.status !== 404) return
  }
  current.value = null
  settingsLoaded.value = false
}

/**
 * Asks the backend whether the room of a visitor is still the one they sit in. If it is closed, gone
 * or shows another workpiece, the dialog to save the local copy opens, whatever the host did before.
 * No answer at all (network) changes nothing, so a dropped connection is not taken for a closed room.
 */
export const checkShareGone = async () => {
  const markGone = () => {
    roomGone.value = true
    hostClosed.value = true
  }
  const share = current.value
  if (!share || share.privateModelId || hostClosed.value) return
  try {
    const { data } = await httpClient.post<{ workpieceId: string }>('/v1/share/join', { roomId: share.roomId })
    if (data.workpieceId !== share.workpieceId) markGone()
  } catch (error) {
    const status = (error as AxiosError).response?.status
    if (status === 403 || status === 404) markGone()
  }
}
