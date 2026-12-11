<template>
  <v-container fluid class="pa-3">
    <div v-if="ck" class="collab-frame">
      <!-- A dot for every tour not done, and the list; level with the info button of collab-kit, which sits inside its shadow DOM. -->
      <div class="tour-actions">
        <TourBeacon v-for="id in tabTours.filter((each) => !beaconAtTarget.includes(each))" :key="id" :tour-id="id" />
        <TourList :tour-ids="tabTours" :show-badge="false" locale="en" :title="`${tab} tours`" subtitle="Click a tour to start it." label="Open the tours of this tab" />
      </div>
      <!-- Properties of the element, set as they are named there; a hyphen would name another one. -->
      <!-- eslint-disable-next-line vue/attribute-hyphenation -->
      <ck-management v-if="ck" ref="management" lang="en" theme="light" class="collab-view" .ck="ck" .newWorkpiece="createWorkpiece" .archive="archiveOffered()" .archiveDelete="deleteOffered()" .extraTabs="extraTabs" @ck-open="open">
        <!-- The "Group work" tab shows this slot; the content stays in the light DOM, so with Vuetify. -->
        <!-- The native slot of the web component, not the old slot of Vue 2. -->
        <!-- eslint-disable-next-line vue/no-deprecated-slot-attribute -->
        <GroupWork slot="group-work" @created="reload" />
        <!-- eslint-disable-next-line vue/no-deprecated-slot-attribute -->
        <CollabSettings v-if="manager" slot="collab-settings" :ck="ck" />
      </ck-management>
    </div>
  </v-container>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import TourBeacon from '@/components/tours/TourBeacon.vue'
import TourList from '@/components/tours/TourList.vue'
import { useTours } from '@/composables/useTours'
import { beaconAtTarget, collabArchiveEntryTour, collabArchiveTour, collabGroupsTour, collabGroupTour, collabRoomsTour, collabRoomTour, collabTabTours, collabWorkpiecesTour, collabWorkpieceTour, readCollabState } from '@/tours/collabAdmin'
import { notifyError } from '@/composables/useNotifications'
import { collabErrorMessage, loadCollabKit } from '@/collab/kit/collabKit'
import type { CollabKitApi, ManagementElement, ManagementOpen, ManagementTab, Room } from '@/collab/kit/collabKitV1'
import GroupWork from '@/collab/groups/GroupWork.vue'
import CollabSettings from '@/collab/settings/CollabSettings.vue'
import { mayManageAll } from './access'
import { newWorkpiece, UML_CLASS_DIAGRAM } from '@/collab/storage/workpiece'
import { TASK_FORMAT, taskLinkOf } from '@/collab/converters/task/taskLink'
import { useCollabConnection } from '@/collab/connection/useCollabConnection'
import { archiveOffered, deleteOffered, loadArchiveCapabilities, loadCollabSettings } from '@/collab/settings/collabSettings'

const ck = shallowRef<CollabKitApi>()
const management = shallowRef<ManagementElement>()
const { openFromRoom } = useCollabConnection()

/** Whether the person has manage everywhere; only then does collab-kit let them write the collab settings. */
const manager = ref(false)
/** Tabs of the Copilot after those of collab-kit, each shows the slot of its ID. */
const extraTabs = computed<ManagementTab[]>(() => [{ id: 'group-work', label: 'Group work' }, ...(manager.value ? [{ id: 'collab-settings', label: 'Collab settings' }] : [])])
/** Rooms the backend created are known to the element only after reloading. */
const reload = () => void management.value?.reload()

/** A workpiece created in a room is a class diagram of the Copilot. */
const createWorkpiece = (room: Room, name: string) => newWorkpiece(room._id, name, [UML_CLASS_DIAGRAM])

/** The workpiece of a shared task is no model of its own: it opens the model it belongs to, which shows the task. */
const open = async ({ detail }: CustomEvent<ManagementOpen>) => {
  const { room, workpiece } = detail
  if (workpiece.contract.format !== TASK_FORMAT || !ck.value) return openFromRoom(room, workpiece)
  const api = ck.value
  const found = await Promise.allSettled(room.workpieces.map((id) => api.workpieces.get(id)))
  const model = found.flatMap((result) => (result.status === 'fulfilled' ? [result.value] : [])).find((item) => taskLinkOf(item)?.workpieceId === workpiece._id)
  if (model) return openFromRoom(room, model)
  notifyError('This is the task of a shared model, and the model is no longer in this room.')
}

// The tabs and the room page live in the shadow DOM and report nothing, so a look every half second tells which tab is open and what the tours there may start on.
const tab = ref('Rooms')
const state = ref(readCollabState())
const look = () => {
  const now = readCollabState()
  if (JSON.stringify(now) !== JSON.stringify(state.value)) state.value = now
  if (now.tab) tab.value = now.tab
}
const lookAtTabs = window.setInterval(look, 500)
onBeforeUnmount(() => window.clearInterval(lookAtTabs))
const tabTours = computed(() => collabTabTours[tab.value] ?? [])

const { register } = useTours()
const tableTours = { Rooms: collabRoomsTour, Groups: collabGroupsTour, Workpieces: collabWorkpiecesTour, Archive: collabArchiveTour }
for (const [label, tour] of Object.entries(tableTours)) register({ ...tour, available: () => (state.value.tab !== label ? `Open the ${label} tab.` : state.value.table || 'Go back to the list first.') })
register({ ...collabRoomTour, available: () => state.value.room || 'Open a room you manage first.' })
register({ ...collabGroupTour, available: () => state.value.group || 'Open a group you manage first.' })
register({ ...collabWorkpieceTour, available: () => state.value.workpiece || 'Open a workpiece first.' })
register({ ...collabArchiveEntryTour, available: () => state.value.entry || 'Open an archived entry first.' })

// The element is defined once collab-kit is loaded, and shows nothing before ck; what each one may do there, collab-kit decides.
onMounted(async () => {
  try {
    const api = await loadCollabKit()
    // Asked before the element, so the tab is there from the start; without an answer it stays away.
    manager.value = await mayManageAll()
    // Also before the element, so the "Archive" tab does not show briefly; without an answer the default applies, which is off.
    await Promise.allSettled([loadCollabSettings(api, 'archive'), loadCollabSettings(api, 'hints'), loadArchiveCapabilities(api)])
    ck.value = api
    document.addEventListener('visibilitychange', onVisible)
  } catch (error) {
    notifyError(`collab-kit could not be loaded: ${collabErrorMessage(error)}`)
  }
})
onBeforeUnmount(() => document.removeEventListener('visibilitychange', onVisible))

// Without a session /collab hears no settingsChanged: back in the tab, archive, hints and what the server allows are read anew.
const onVisible = () => {
  if (document.visibilityState === 'visible' && ck.value) void Promise.allSettled([loadCollabSettings(ck.value, 'archive'), loadCollabSettings(ck.value, 'hints'), loadArchiveCapabilities(ck.value)])
}
</script>

<style scoped>
.collab-frame {
  position: relative;
}
.tour-actions {
  position: absolute;
  z-index: 1;
  /* Beside the info button of collab-kit: it is 28px high, 17px below the top and 16px from the right edge. */
  top: 17px;
  right: 52px;
  height: 28px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.collab-view {
  /* Down to the footer: window height without header and footer and without the padding of the container (pa-3). */
  --ck-height: calc(100dvh - var(--v-layout-top) - var(--v-layout-bottom) - 24px);
  --ck-accent: rgb(var(--v-theme-primary));
  --ck-on-accent: rgb(var(--v-theme-on-primary));
}
</style>
