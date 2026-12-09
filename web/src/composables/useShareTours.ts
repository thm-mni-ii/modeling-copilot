import { nextTick, onBeforeUnmount, onMounted, onScopeDispose, ref, watch, type Ref } from 'vue'
import { useTours } from '@/composables/useTours'
import { useCollabConnection } from '@/collab/connection/useCollabConnection'
import { useRoute } from 'vue-router'
import { currentShare, isSharedModel, presenting, shareDialog } from '@/collab/sharing/shareModel'
import { openSidebarTab } from '@/components/modeling/sidebars/SidebarRightContainer.vue'
import { roomRole } from '@/collab/rooms/roomRole'
import { shareHostTour, shareOverviewTour, sharePresentTour, shareStartTour, shareVisitTour } from '@/tours/sharing'
import { groupRoomTour } from '@/tours/groups'
import { useModelWorkspaceStore } from '@/stores/modelWorkspace'

/** Alle Share-Touren, z. B. für die Tour-Liste. */
export const shareTourIds = [shareOverviewTour.id, shareStartTour.id, shareHostTour.id, sharePresentTour.id, shareVisitTour.id]

/** Meldet die Share-Touren und die Tour im Gruppenraum an. Im Editor aufrufen, damit sie auch für Besucher und ohne offenen Collab-Tab bestehen. */
export function useShareTours() {
  const { tours, register, start, finish, moveTo, on } = useTours()
  const { linkedWorkpieceId } = useCollabConnection()
  const route = useRoute()
  const workspace = useModelWorkspaceStore()
  // Der Editor lädt sein Modell erst nach dem Einbinden; bis dahin ist offen, ob es geteilt ist oder in einem Raum liegt.
  const loaded = (check: () => true | string) => () => (workspace.model?.id === route.params.modelId ? check() : 'Available once the model has loaded.')
  // Der Share-Button ist nur zu sehen, solange weder geteilt wird noch das Modell in einem Raum liegt.
  const notShared = loaded(() => (currentShare.value || linkedWorkpieceId.value ? 'Available while this model is not shared.' : true))
  // Wie in der ModeBar: Host ist, wer dieses Modell teilt.
  const hosting = loaded(() => (isSharedModel(route.params.modelId) && currentShare.value?.privateModelId ? true : 'Available while you share this model.'))
  const hostId = shareHostTour.id
  // Besucher: dieses Modell ist geteilt, aber nicht von hier aus.
  const visiting = loaded(() => (isSharedModel(route.params.modelId) && currentShare.value && !currentShare.value.privateModelId ? true : 'Available while you visit a shared model.'))
  const presentId = sharePresentTour.id

  const startId = shareStartTour.id
  let startStep = ''
  on((event) => (startStep = event.type === 'step' ? event.stepId : ''), { tourId: startId })
  const startActive = () => Boolean(tours.value.find((tour) => tour.id === startId)?.active)
  // Abgebrochen: zurück zum Schritt, der den Dialog wieder öffnet.
  watch(shareDialog, (dialog, before) => {
    if (!dialog && startActive() && startStep !== 'open') moveTo(startId, 'open')
    // Link-Dialog nach dem Teilen geschlossen: einmal den Rundgang für den Host anbieten.
    const host = tours.value.find((tour) => tour.id === hostId)
    if (!dialog && before === 'link' && host?.pending && host.available) void start(hostId)
  })
  // Vor der Abmeldung: „Share“ navigiert zum Raum-Modell und baut den Editor neu auf. Steht die Tour dabei
  // auf dem letzten Schritt bei offenem Dialog, wurde geteilt, und sie ist abgeschlossen.
  onScopeDispose(() => {
    if (startActive() && startStep === 'share' && shareDialog.value === 'ask') finish(startId, 'completed')
  })

  register({ ...shareOverviewTour, available: notShared })
  register({ ...shareStartTour, available: notShared })
  // Die Schritte nach der ModeBar liegen im Tab „Collab“.
  register({ ...shareHostTour, available: hosting, prepare: () => openSidebarTab('sync') })
  register({ ...sharePresentTour, available: () => (hosting() !== true ? hosting() : presenting.value || 'Available while you present.') })
  register({ ...shareVisitTour, available: visiting, prepare: () => openSidebarTab('sync') })

  // Beim ersten Präsentieren erklären, was sich für alle ändert.
  watch(presenting, (now) => {
    const tour = tours.value.find((entry) => entry.id === presentId)
    if (now && tour?.pending && tour.available) void start(presentId)
  })

  // Besucher kommen über den Link und nicht über den Tab „Collab“: der Rundgang startet einmal nach dem Beitreten.
  autoStartTour(shareVisitTour.id)

  // Im Gruppenraum, wie in der ModeBar: das Modell liegt in einem Raum einer Gruppe. Startet beim ersten Öffnen eines Gruppenmodells.
  const inGroup = () => (linkedWorkpieceId.value && roomRole.value?.kind === 'group' ? true : 'Available in a group model.')
  register({ ...groupRoomTour, available: inGroup, prepare: () => openSidebarTab('sync') })
  autoStartTour(groupRoomTour.id)
}

/**
 * Startet eine Tour einmal von selbst, solange sie weder beendet noch übersprungen wurde.
 * Ist sie noch nicht verfügbar (z. B. bis die Räume geladen sind), wartet sie darauf.
 */
export function autoStartTour(id: string) {
  const { tours, start } = useTours()
  let decided = false
  watch(
    () => tours.value.find((tour) => tour.id === id),
    async (tour) => {
      if (!tour?.loaded || decided) return
      if (tour.pending && !tour.available) return
      decided = true
      if (!tour.pending) return
      await nextTick()
      void start(id)
    },
    { immediate: true }
  )
}

/** Ob ein Reiter des Copilots in <ck-management> offen ist: das Element zeigt nur den Slot des offenen Reiters und meldet keinen Wechsel, sichtbar ist er also, sobald er eine Breite hat. */
export function useShownInCk(root: Ref<HTMLElement | undefined>) {
  const shown = ref(false)
  const observer = new ResizeObserver(([entry]) => (shown.value = entry.contentRect.width > 0))
  onMounted(() => root.value && observer.observe(root.value))
  onBeforeUnmount(() => observer.disconnect())
  return shown
}
