<template>
  <!-- Die Auswahl gilt für alle Kurse zugleich; ihre Leiste steht ganz oben, die für Aufgabe oder Person darunter. -->
  <template v-if="imported && selecting">
    <div class="selection d-flex align-center ga-2 px-4 py-2">
      <v-icon icon="mdi-checkbox-multiple-marked-outline" size="18" />
      <span class="text-body-2 font-weight-medium">{{ selectionLabel }}</span>
      <v-spacer />
      <template v-if="chosenRooms.length">
        <v-btn size="small" variant="text" color="primary" prepend-icon="mdi-clipboard-plus-outline" @click="openChosen('task')">Add task</v-btn>
        <v-btn size="small" variant="text" color="primary" prepend-icon="mdi-account-plus-outline" @click="openChosen('member')">Add member</v-btn>
        <v-btn size="small" variant="text" @click="chosen = []">Clear</v-btn>
      </template>
    </div>
    <GroupWorkAdd v-if="adding && addingAt === ''" :target="adding" @close="adding = null" @added="added" />
  </template>
  <!-- Oben die Leiste für einen neuen Kurs und die Entwürfe: ein Kurs ohne Gruppe gibt es nur hier im Frontend, angelegt wird er mit seiner ersten Gruppe. -->
  <div v-if="imported && (drafting || draftCourses.length)" class="course-draft">
    <section v-if="drafting" class="course"><GroupBar :course="null" :rooms="courseRooms" @close="closeBar" @named="courseNamed" /></section>
    <section v-for="draft in draftCourses" :key="draft" class="course">
      <div class="course__head">
        <v-icon icon="mdi-school-outline" size="20" />
        <span class="course__name">{{ draft }}</span>
        <v-chip size="x-small" label>Draft</v-chip>
        <span class="course__date">Not saved until it has a group</span>
        <v-spacer />
        <v-btn size="small" variant="outlined" prepend-icon="mdi-account-multiple-plus-outline" @click="addingGroup = addingGroup === draft ? null : draft">Add group</v-btn>
        <v-btn size="small" variant="text" @click="discard(draft)">Discard</v-btn>
      </div>
      <GroupBar v-if="addingGroup === draft" :course="draft" :rooms="courseRooms" @close="closeBar" @added="groupAdded" />
    </section>
  </div>
  <div v-if="loading" class="d-flex justify-center py-8" :class="{ 'mx-4': imported }"><v-progress-circular indeterminate color="primary" /></div>
  <p v-else-if="!groupRooms.length" class="text-medium-emphasis text-center py-8 mb-0" :class="{ 'mx-4': imported }">{{ imported ? 'No group work yet. Import a CSV or create a new course.' : 'No group models yet.' }}</p>
  <p v-else-if="!shown.length" class="text-medium-emphasis text-center py-8 mb-0" :class="{ 'mx-4': imported }">No room matches the search.</p>
  <!-- In the management only the overview: one table per course, one row per room with tasks and members. -->
  <template v-else-if="imported">
    <!-- One box per course, the one imported last on top and open; the others are folded to their head. -->
    <div class="course-list">
      <section v-for="{ key, mark, rooms } in byCourse" :key="key ?? ''" class="course">
        <div class="course__head" :data-tour="key === tourCourse ? 'group-work-course-box' : undefined">
          <v-checkbox-btn v-if="selecting && mark.course" :model-value="chosenIn(rooms).length === rooms.length" :indeterminate="!!chosenIn(rooms).length && chosenIn(rooms).length < rooms.length" density="compact" class="course__choose" :aria-label="`All groups of ${mark.course}`" @update:model-value="chooseAll(rooms, $event)" />
          <RenameField v-if="renaming === `course:${key}`" :name="mark.course" label="Course name" :busy="renameBusy" @save="renameCourse(key, mark.course, $event)" @close="renaming = null" />
          <button v-else type="button" class="course__toggle" :aria-expanded="isOpen(key)" @click="toggle(key)">
            <v-icon :icon="isOpen(key) ? 'mdi-chevron-down' : 'mdi-chevron-right'" size="20" />
            <span class="course__name" :data-tour="key === tourCourse ? 'group-work-rename' : undefined">{{ mark.course || 'Without course' }}</span>
            <v-icon v-if="mark.course" icon="mdi-pencil-outline" size="14" class="pencil" role="button" tabindex="0" aria-label="Rename the course" @click.stop="renaming = `course:${key}`" @keydown.enter.stop="renaming = `course:${key}`" />
            <v-chip size="x-small" label>{{ rooms.length }} {{ rooms.length === 1 ? 'group' : 'groups' }}</v-chip>
            <v-chip v-if="selecting && chosenIn(rooms).length" size="x-small" label color="info" variant="tonal">{{ chosenIn(rooms).length }} selected</v-chip>
            <span class="course__date">last import {{ formattedDate(lastImport.get(key) ?? mark.importedAt) }}</span>
          </button>
          <TourBeacon v-if="key === tourCourse" :tour-id="groupWorkGroupsTour.id" />
          <v-spacer />
          <v-btn v-if="mark.course" size="small" variant="outlined" prepend-icon="mdi-account-multiple-plus-outline" :data-tour="key === tourCourse ? 'group-work-add-group' : undefined" @click="addGroup(key, mark.course)">Add group</v-btn>
          <v-btn v-if="archiveOffered() && mark.course" size="small" variant="text" prepend-icon="mdi-archive-arrow-down-outline" @click="askArchive(key, mark.course)">Archive course</v-btn>
        </div>
        <GroupBar v-if="addingGroup === mark.course" :course="mark.course" :rooms="courseRooms" @close="closeBar" @added="groupAdded" />
        <div v-if="isOpen(key)" class="course__body">
          <v-table density="compact">
            <thead>
              <tr>
                <th v-if="mark.course && selecting" class="choose"></th>
                <th>Group</th>
                <th>Tasks</th>
                <th>Members</th>
              </tr>
            </thead>
            <tbody>
              <!-- The tour "Groups after the import" shows the first row of the first course with a name. -->
              <template v-for="({ room, models, members }, row) in rooms" :key="room._id">
                <tr :data-tour="key === tourCourse && row === 0 ? 'group-work-row' : undefined">
                  <td v-if="mark.course && selecting" class="choose"><v-checkbox-btn v-model="chosen" :value="room._id" density="compact" :aria-label="room.name" /></td>
                  <td>
                    <RenameField v-if="renaming === `room:${room._id}`" :name="room.name" label="Group name" :busy="renameBusy" @save="renameGroup(room._id, $event)" @close="renaming = null" />
                    <template v-else>{{ room.name }} <v-icon v-if="mark.course" icon="mdi-pencil-outline" size="14" class="pencil" role="button" tabindex="0" aria-label="Rename the group" @click="renaming = `room:${room._id}`" @keydown.enter="renaming = `room:${room._id}`" /></template>
                  </td>
                  <td>
                    <v-chip v-for="model in models" :key="model.workpiece._id" size="small" variant="outlined" prepend-icon="mdi-clipboard-text-outline" class="mr-1 my-1 removable"
                      >{{ model.task ?? model.workpiece.name }}
                      <v-icon
                        v-if="mark.course && archiveOffered()"
                        icon="mdi-archive-arrow-down-outline"
                        size="16"
                        class="chip-action ml-1"
                        role="button"
                        tabindex="0"
                        aria-label="Archive this model"
                        @click.stop="askRemove({ kind: 'model', room: room.name, roomId: room._id, id: model.workpiece._id, label: model.task ?? model.workpiece.name })"
                        @keydown.enter.stop="askRemove({ kind: 'model', room: room.name, roomId: room._id, id: model.workpiece._id, label: model.task ?? model.workpiece.name })"
                    /></v-chip>
                    <v-chip v-if="mark.course" size="small" variant="outlined" color="primary" prepend-icon="mdi-plus" class="add my-1" :data-tour="key === tourCourse && row === 0 ? 'group-work-add-task' : undefined" @click="open('task', mark.course, [{ room }], room._id)">Task</v-chip>
                    <span v-else-if="!models.length" class="text-medium-emphasis">—</span>
                  </td>
                  <td>
                    <!-- Whoever has never been there shows with the name from the list, faded and dashed. -->
                    <v-chip
                      v-for="member in members"
                      :key="member.id"
                      size="small"
                      class="mr-1 my-1 removable"
                      :class="{ 'member--new': !member.visited }"
                      :variant="member.visited ? 'tonal' : 'outlined'"
                      :prepend-icon="member.visited ? undefined : 'mdi-account-clock-outline'"
                      :title="member.visited ? undefined : 'Hasn\'t opened the Modeling Copilot yet – the name is the one from the participant list'"
                      >{{ member.name }}
                      <v-icon
                        v-if="mark.course"
                        icon="mdi-close-circle"
                        size="16"
                        class="chip-action ml-1"
                        role="button"
                        tabindex="0"
                        aria-label="Remove from the group"
                        @click.stop="askRemove({ kind: 'member', room: room.name, roomId: room._id, id: member.id, label: member.name })"
                        @keydown.enter.stop="askRemove({ kind: 'member', room: room.name, roomId: room._id, id: member.id, label: member.name })"
                    /></v-chip>
                    <v-chip v-if="mark.course" size="small" variant="outlined" color="primary" class="add my-1" title="Add member" aria-label="Add member" :data-tour="key === tourCourse && row === 0 ? 'group-work-add-member' : undefined" @click="open('member', mark.course, [{ room }], room._id)"><v-icon icon="mdi-account-plus-outline" size="16" /></v-chip>
                    <span v-else-if="!members?.length" class="text-medium-emphasis">—</span>
                  </td>
                </tr>
                <!-- The bar for a task or people of this one group, right below its row. -->
                <tr v-if="adding && addingAt === room._id">
                  <td colspan="4" class="bar-cell"><GroupWorkAdd :target="adding" @close="adding = null" @added="added" /></td>
                </tr>
              </template>
            </tbody>
          </v-table>
        </div>
      </section>
    </div>
  </template>
  <template v-else>
    <template v-for="({ room, models, imported: mark, members }, index) in shown" :key="room._id">
      <!-- Imported rooms go by course, the one imported last on top; each course gets a line above it. -->
      <p v-if="mark && courseKey(mark) !== courseKey(shown[index - 1]?.imported)" class="text-subtitle-2 mt-4 mb-2">
        {{ mark.course || 'Without course' }} <span class="text-medium-emphasis font-weight-regular">· {{ roomsPerCourse.get(courseKey(mark)) }} {{ roomsPerCourse.get(courseKey(mark)) === 1 ? 'room' : 'rooms' }} · last import {{ formattedDate(lastImport.get(courseKey(mark)) ?? mark.importedAt) }}</span>
      </p>
      <!-- Die Tour zeigt die erste Karte. -->
      <v-card variant="outlined" class="mb-4" :data-tour="index === 0 ? 'group-models-room' : undefined">
        <v-card-title class="d-flex align-center flex-wrap ga-2">
          <span>{{ room.name }}</span>
          <v-spacer />
          <v-chip v-for="member in members" :key="member.name" size="small" prepend-icon="mdi-account-outline">{{ member.name }}</v-chip>
        </v-card-title>
        <v-data-table :data-tour="index === 0 ? 'group-models-table' : undefined" :headers="headers" :items="models" :items-per-page="-1" item-value="workpiece._id" no-data-text="No models in this room yet.">
          <!-- The model is named like its task; without a task, such as when created by hand, its name shows. -->
          <template #[`item.task`]="{ item }">{{ item.task ?? item.workpiece.name }}</template>
          <template #[`item.people`]="{ item }"
            ><v-chip v-for="name in item.people" :key="name" size="small" class="mr-1">{{ name }}</v-chip
            ><span v-if="!item.people.length" class="text-medium-emphasis">—</span></template
          >
          <template #[`item.actions`]="{ item, index: row }"><v-btn size="small" color="primary" :data-tour="index === 0 && row === 0 ? 'group-models-open' : undefined" @click="openFromRoom(room, item.workpiece)">Open</v-btn></template>
          <!-- Vuetify 3.5 does not know hide-default-footer yet; an empty slot replaces the footer. -->
          <template #bottom />
        </v-data-table>
      </v-card>
    </template>
  </template>
  <!-- One person or one model at a time, always asked first; a model goes to the archive, not away. -->
  <v-dialog :model-value="removing !== null" width="440" persistent>
    <v-card v-if="removing" :title="removing.kind === 'member' ? `Remove ${removing.label} from ${removing.room}?` : `Archive ${removing.label} in ${removing.room}?`">
      <v-card-text class="pt-0">{{ removing.kind === 'member' ? 'They lose access to the room. What they did there stays, and you can add them again any time.' : "The group can't open the model anymore; its task goes along. You restore both in the Archive, or add the task again." }}</v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn variant="text" :disabled="removingBusy" @click="removing = null">Cancel</v-btn>
        <v-btn color="error" variant="text" :loading="removingBusy" @click="remove">{{ removing.kind === 'member' ? 'Remove' : 'Archive' }}</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
  <v-dialog :model-value="asked !== null" width="440" persistent>
    <v-card v-if="asked" :title="`Archive ${asked.course}?`">
      <v-card-text class="pt-0">{{ asked.rooms }} {{ asked.rooms === 1 ? 'room with its group' : 'rooms with their groups' }} and {{ asked.models }} {{ asked.models === 1 ? 'model' : 'models' }} go to the archive, the tasks along with them. Nobody can open them meanwhile. In the Archive you restore the whole course or single entries.</v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn variant="text" :disabled="archiving" @click="asked = null">Cancel</v-btn>
        <v-btn color="error" variant="text" :loading="archiving" @click="archiveCourse">Archive</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { notifyError, notifySuccess } from '@/composables/useNotifications'
import httpClient from '@/services/api/httpClient'
import { apiErrorMessage, collabErrorMessage, loadCollabKit } from '@/collab/kit/collabKit'
import { useCollabConnection } from '@/collab/connection/useCollabConnection'
import { archiveOffered } from '@/collab/settings/collabSettings'
import { loadGroupRooms, type GroupRoom, type GroupWorkMark } from '@/collab/groups/groupRooms'
import TourBeacon from '@/components/tours/TourBeacon.vue'
import { useTours } from '@/composables/useTours'
import { groupWorkGroupsTour } from '@/tours/collabAdmin'
import { groupModelsTour } from '@/tours/groups'
import GroupWorkAdd, { type AddTarget } from './GroupWorkAdd.vue'
import GroupBar from './GroupBar.vue'
import RenameField from './RenameField.vue'
import { sameName } from './groupWork'

/** `imported`: only the rooms from a participant list, with import and members, as the "Group work" tab shows them. */
const props = withDefaults(defineProps<{ imported?: boolean; search?: string; selecting?: boolean }>(), { imported: false, search: '', selecting: false })
/** Reports that a course went to the archive or rooms got models, so <ck-management> reloads too. */
const emit = defineEmits<{ archived: []; changed: []; loaded: []; 'update:selecting': [boolean] }>()

/** The rooms ticked, by ID, across all courses; what the bar adds where, while it is open. */
const chosen = ref<string[]>([])
const adding = ref<AddTarget | null>(null)
/** The bar for the name of a new course, the courses named but without a group yet, and the course whose bar for a new group is open. */
const drafting = ref(false)
const draftCourses = ref<string[]>([])
const addingGroup = ref<string | null>(null)
const closeBar = () => {
  drafting.value = false
  addingGroup.value = null
}
/** `at`: the ID of the room whose row gets the bar; without it the bar goes above the table, for the groups ticked. */
const addingAt = ref('')
const open = (kind: AddTarget['kind'], course: string, rooms: Pick<GroupRoom, 'room'>[], at = '') => {
  addingAt.value = at
  adding.value = { kind, targets: [{ course, rooms: rooms.map((group) => group.room.name) }] }
}
/** The groups ticked in all courses, also those the search hides, and what the bar says about them. */
const chosenRooms = computed(() => groupRooms.value.filter((group) => group.imported?.course && chosen.value.includes(group.room._id)))
const selectionLabel = computed(() => {
  if (!chosenRooms.value.length) return 'Tick the groups to add to'
  const courses = new Set(chosenRooms.value.map((group) => courseKey(group.imported))).size
  const hidden = chosenRooms.value.filter((group) => !shown.value.includes(group)).length
  return `${chosenRooms.value.length} ${chosenRooms.value.length === 1 ? 'group' : 'groups'} in ${courses} ${courses === 1 ? 'course' : 'courses'} selected${hidden ? `, ${hidden} hidden by the search` : ''}`
})
/** Opens the bar for all groups ticked, one target per course. */
const openChosen = (kind: AddTarget['kind']) => {
  addingAt.value = ''
  const perCourse = new Map<string, string[]>()
  for (const group of chosenRooms.value) perCourse.set(group.imported!.course, [...(perCourse.get(group.imported!.course) ?? []), group.room.name])
  adding.value = { kind, targets: [...perCourse].map(([course, rooms]) => ({ course, rooms })) }
}
// Switching the selection off drops the ticks and the bar that belongs to them.
watch(
  () => props.selecting,
  (on) => {
    if (on) return
    chosen.value = []
    if (adding.value && addingAt.value === '') adding.value = null
  }
)
const chosenIn = (rooms: GroupRoom[]) => rooms.filter((group) => chosen.value.includes(group.room._id))
/** The box in the header: all rooms of the course shown, or none of them. */
const chooseAll = (rooms: GroupRoom[], all: boolean) => {
  const ids = rooms.map((group) => group.room._id)
  chosen.value = all ? [...new Set([...chosen.value, ...ids])] : chosen.value.filter((id) => !ids.includes(id))
}

const headers = [
  { title: 'Task', key: 'task', sortable: false },
  { title: 'Working now', key: 'people', sortable: false },
  // Right-aligned: the button never changes its width.
  { title: 'Actions', key: 'actions', sortable: false, align: 'end' as const }
]

const { openFromRoom } = useCollabConnection()
const groupRooms = shallowRef<GroupRoom[]>([])
const loading = ref(true)

const formattedDate = (value: string) => new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))

/** How the backend compares courses: case and spaces do not count. */
const courseKey = (mark: GroupWorkMark | undefined) => (mark ? sameName(mark.course) : null)

/** The latest import per course; the courses go by it, the one imported last on top. */
const lastImport = computed(() => {
  const last = new Map<string | null, string>()
  for (const { imported } of groupRooms.value) if (imported && (last.get(courseKey(imported)) ?? '') < imported.importedAt) last.set(courseKey(imported), imported.importedAt)
  return last
})

// The search covers room, course, members and models; imported rooms by course, within it by name.
const shown = computed(() => {
  const text = props.search.trim().toLowerCase()
  const matches = (group: GroupRoom) => !text || [group.room.name, group.imported?.course ?? '', ...(group.members ?? []).map((member) => member.name), ...group.models.flatMap((model) => [model.workpiece.name, model.task ?? ''])].some((value) => value.toLowerCase().includes(text))
  const recency = (group: GroupRoom) => lastImport.value.get(courseKey(group.imported)) ?? ''
  const byCourse = (a: GroupRoom, b: GroupRoom) => recency(b).localeCompare(recency(a)) || (courseKey(a.imported) ?? '').localeCompare(courseKey(b.imported) ?? '') || a.room.name.localeCompare(b.room.name, undefined, { numeric: true })
  return groupRooms.value.filter(matches).sort(byCourse)
})
// Für Studierende in My Models: die Tour startet nicht von selbst; der blaue Punkt an der Liste (ViewModels) zeigt sie an, sobald es ein Modell in einem Raum gibt.
if (!props.imported) {
  useTours().register({ ...groupModelsTour, available: () => (shown.value[0]?.models.length ? true : 'Available once you are in a group room with a model.') })
}

/** The imported rooms shown, per course, in the order of `shown`. */
const byCourse = computed(() => {
  const blocks: { key: string | null; mark: GroupWorkMark; rooms: GroupRoom[] }[] = []
  for (const group of shown.value) {
    if (!group.imported) continue
    const key = courseKey(group.imported)
    const last = blocks[blocks.length - 1]
    if (last && last.key === key) last.rooms.push(group)
    else blocks.push({ key, mark: group.imported, rooms: [group] })
  }
  return blocks
})
/** The courses opened or folded by hand; until then only the first one is open. During a search every course with a hit is open. */
const openCourses = ref<Set<string>>()
const isOpen = (key: string | null) => !!props.search.trim() || (openCourses.value ? openCourses.value.has(key ?? '') : key === byCourse.value[0]?.key)
const openSet = () => new Set(openCourses.value ?? [byCourse.value[0]?.key ?? ''])
const toggle = (key: string | null) => {
  const next = openSet()
  if (!next.delete(key ?? '')) next.add(key ?? '')
  openCourses.value = next
}
/** Every group room with its course, also those the search hides. */
const courseRooms = computed(() => groupRooms.value.map((group) => ({ course: group.imported?.course ?? '', name: group.room.name })))
/** Opens the course of the new group, so it shows. */
const groupAdded = async (course: string) => {
  draftCourses.value = draftCourses.value.filter((draft) => courseKey({ course: draft } as GroupWorkMark) !== courseKey({ course } as GroupWorkMark))
  await added()
  openCourses.value = openSet().add(courseKey({ course } as GroupWorkMark) ?? '')
}
/** Opens the bar for a new course; a second click closes it again. */
const newCourse = () => {
  addingGroup.value = null
  drafting.value = !drafting.value
}
/** A new course is a draft until its first group; one that exists already just gets the bar for a group. */
const courseNamed = (course: string) => {
  drafting.value = false
  const key = courseKey({ course } as GroupWorkMark)
  const existing = byCourse.value.find((block) => block.key === key)
  if (existing) return addGroup(existing.key, existing.mark.course, false)
  if (!draftCourses.value.some((draft) => courseKey({ course: draft } as GroupWorkMark) === key)) draftCourses.value.push(course)
  addingGroup.value = course
}
const discard = (course: string) => {
  draftCourses.value = draftCourses.value.filter((draft) => draft !== course)
  if (addingGroup.value === course) addingGroup.value = null
}
/** Opens the bar for a group below the head of the course, and the course itself; `toggle`: a second click closes the bar. */
const addGroup = (key: string | null, course: string, toggle = true) => {
  drafting.value = false
  addingGroup.value = toggle && addingGroup.value === course ? null : course
  openCourses.value = openSet().add(key ?? '')
}
/** The first open course with a name, otherwise the first with one; only such courses can get tasks and people, the tour shows its table. */
const tourCourse = computed(() => {
  const named = byCourse.value.filter((block) => block.mark.course)
  return (named.find((block) => isOpen(block.key)) ?? named[0])?.key
})
const roomsPerCourse = computed(() => {
  const counts = new Map<string | null, number>()
  for (const { imported } of shown.value) if (imported) counts.set(courseKey(imported), (counts.get(courseKey(imported)) ?? 0) + 1)
  return counts
})
/** The courses of earlier imports as first written, the one imported last first; the import offers them. */
const courses = computed(() => {
  const labels = new Map<string | null, string>()
  for (const { imported } of [...groupRooms.value].sort((a, b) => (a.imported?.importedAt ?? '').localeCompare(b.imported?.importedAt ?? ''))) if (imported?.course && !labels.has(courseKey(imported))) labels.set(courseKey(imported), imported.course)
  return [...labels.entries()].sort(([a], [b]) => (lastImport.value.get(b) ?? '').localeCompare(lastImport.value.get(a) ?? '')).map(([, label]) => label)
})

/** Reloads the rooms, such as after an import created some. */
const reload = async () => {
  try {
    groupRooms.value = await loadGroupRooms(await loadCollabKit(), { imported: props.imported })
  } catch (error) {
    notifyError(`The group models could not be loaded: ${collabErrorMessage(error)}`)
  } finally {
    loading.value = false
    emit('loaded')
  }
}

/** The course asked to be archived, counted with all its rooms, also those the search hides. */
const asked = ref<{ course: string; rooms: number; models: number } | null>(null)
const archiving = ref(false)

const askArchive = (key: string | null, course: string) => {
  const all = groupRooms.value.filter((group) => courseKey(group.imported) === key)
  asked.value = { course, rooms: all.length, models: all.reduce((sum, group) => sum + group.models.length, 0) }
}

/** Sends the course to the archive; a room collab-kit refused is done by another try. */
const archiveCourse = async () => {
  if (!asked.value) return
  archiving.value = true
  try {
    const { data } = await httpClient.post<{ rooms: number; failed: string[] }>('/v1/group-work/archive', { course: asked.value.course })
    if (data.failed.length) notifyError(`Not archived: ${data.failed.join(', ')}. Archive the course again to finish.`)
    else notifySuccess(`${asked.value.course} archived with ${data.rooms} ${data.rooms === 1 ? 'room' : 'rooms'}.`)
    asked.value = null
    await reload()
    emit('archived')
  } catch (error) {
    notifyError(`The course could not be archived: ${apiErrorMessage(error)}`)
  } finally {
    archiving.value = false
  }
}

/** The name being changed, as `course:<key>` or `room:<id>`; only one at a time. */
const renaming = ref<string | null>(null)
const renameBusy = ref(false)
/** Sends the new name; on success the overview loads anew, and a course keeps its open or folded state under the new name. */
const rename = async (path: string, body: object, done: string, wasOpen = false, newKey = '') => {
  renameBusy.value = true
  try {
    await httpClient.post(`/v1/group-work/${path}`, body)
    renaming.value = null
    notifySuccess(done)
    await added()
    if (wasOpen) openCourses.value = openSet().add(newKey)
  } catch (error) {
    notifyError(`It could not be renamed: ${apiErrorMessage(error)}`)
  } finally {
    renameBusy.value = false
  }
}
const renameCourse = (key: string | null, course: string, name: string) => rename('rename-course', { course, newName: name }, `Renamed to ${name}.`, isOpen(key), courseKey({ course: name } as GroupWorkMark) ?? '')
const renameGroup = (roomId: string, name: string) => rename('rename-group', { roomId, newName: name }, `Renamed to ${name}.`)

/** After adding: the choice is done, the new models and people show. */
const added = async () => {
  chosen.value = []
  emit('update:selecting', false)
  await reload()
  emit('changed')
}

/** The person or model asked to be removed; a model goes to the archive. */
const removing = ref<{ kind: 'member' | 'model'; room: string; roomId: string; id: string; label: string } | null>(null)
const removingBusy = ref(false)
const askRemove = (target: NonNullable<typeof removing.value>) => (removing.value = target)

const remove = async () => {
  const target = removing.value
  if (!target) return
  removingBusy.value = true
  try {
    if (target.kind === 'member') await httpClient.post('/v1/group-work/remove-member', { roomId: target.roomId, memberId: target.id })
    else await httpClient.post('/v1/group-work/archive-model', { roomId: target.roomId, workpieceId: target.id })
    notifySuccess(target.kind === 'member' ? `${target.label} removed from ${target.room}.` : `${target.label} in ${target.room} archived.`)
    removing.value = null
    await reload()
    emit('changed')
  } catch (error) {
    notifyError(`${target.kind === 'member' ? 'The person could not be removed' : 'The model could not be archived'}: ${apiErrorMessage(error)}`)
  } finally {
    removingBusy.value = false
  }
}

/** For the tour "Groups after the import": its targets lie in an open course. */
const showTourCourse = () => {
  if (tourCourse.value !== undefined && !isOpen(tourCourse.value)) toggle(tourCourse.value)
}

defineExpose({ reload, courses, newCourse, showTourCourse, tourCourse })

// The tab reloads on every opening; who works on what holds for that moment.
onMounted(reload)
</script>

<style scoped>
/* The courses as boxes below each other, as the cards of the collab settings. */
.course-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.12);
}

.course {
  overflow: hidden;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  border-radius: 8px;
}

.course__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
}

.course__toggle {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  text-align: left;
}

.course__toggle:focus:not(:focus-visible) {
  outline: none;
}

.course__choose {
  flex: none;
}

.course__name {
  font-size: 15px;
  font-weight: 600;
}

.course__date {
  font-size: 13px;
  color: rgba(var(--v-theme-on-surface), 0.6);
}

.course-draft {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.12);
}

/* With courses below, their list has the line and the space already. */
.course-draft + .course-list {
  padding-top: 0;
  border-top: 0;
}

.course > .group-bar:first-child {
  border-top: 0;
}

.course__body {
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.12);
}

.selection {
  background: rgba(var(--v-theme-primary), 0.1);
  color: rgb(var(--v-theme-primary));
}

/* Dashed like the people still missing: here something can still be added. */
.add {
  border-style: dashed;
}

/* The × or archive icon only on hover, so the table stays calm; without hover, as on touch, always.
   Own icons instead of closable: Vuetify would hide the chip on its own before anyone confirmed. */
.removable .chip-action {
  opacity: 0;
  cursor: pointer;
  transition: opacity 0.15s;
}

.removable:hover .chip-action,
.removable:focus-within .chip-action {
  opacity: 0.7;
}

.removable .chip-action:hover {
  opacity: 1;
}

@media (hover: none) {
  .removable .chip-action {
    opacity: 0.7;
  }
}

/* While a tour step highlights the row, the icons show without hovering; scoped CSS marks only the last part, so the class of driver.js above still counts. */
.driver-active-element .removable .chip-action {
  opacity: 0.7;
}

/* The pencil only on hover, like the × of a chip; on touch always. */
.pencil {
  opacity: 0;
  cursor: pointer;
  transition: opacity 0.15s;
}

.course__toggle:hover .pencil,
tr:hover .pencil,
.pencil:focus {
  opacity: 0.6;
}

.pencil:hover {
  opacity: 1 !important;
}

@media (hover: none) {
  .pencil {
    opacity: 0.6;
  }
}

.bar-cell {
  padding: 0 !important;
}

.choose {
  width: 40px;
  padding-right: 0 !important;
}

.member--new {
  border-style: dashed;
  opacity: 0.6;
}
</style>
