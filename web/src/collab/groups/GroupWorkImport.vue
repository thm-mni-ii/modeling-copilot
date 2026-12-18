<template>
  <div class="group-work-import">
    <!-- The same course and group name are the same room; another course, such as another semester, gives new rooms. -->
    <!-- With a file but no course the field turns orange: without it nothing can be applied. -->
    <v-text-field
      ref="courseField"
      v-model="course"
      data-tour="group-work-course"
      label="Course"
      :placeholder="`Course name ${currentSemester()}`"
      prepend-icon="mdi-school-outline"
      density="compact"
      :variant="needsCourse ? 'outlined' : undefined"
      :base-color="needsCourse ? 'warning' : undefined"
      :color="needsCourse ? 'warning' : undefined"
      :hint="needsCourse ? 'Needed before applying.' : 'Same course and group name is the same room; another course, such as another semester, gets rooms of its own.'"
      persistent-hint
      class="mb-2"
      :class="{ 'course--missing': needsCourse }"
    />
    <!-- The courses of earlier imports to click instead of typing, so the same course is written the same way. -->
    <div v-if="courses.length" class="d-flex align-center flex-wrap ga-2 mb-4 ml-10">
      <span class="text-caption text-medium-emphasis">Already used:</span>
      <v-chip v-for="known in courses" :key="known" size="small" :color="known === course?.trim() ? 'primary' : undefined" :variant="known === course?.trim() ? 'flat' : 'tonal'" @click="course = known">{{ known }}</v-chip>
    </div>
    <!-- Without a file an area to drop or click; with a file the field with name, size and remove. -->
    <label v-if="!file.length" data-tour="group-work-file" class="drop-zone mb-4" :class="{ 'drop-zone--over': dragging }" @dragover.prevent="dragging = true" @dragleave="dragging = false" @drop.prevent="drop">
      <v-icon icon="mdi-file-upload-outline" size="28" class="mb-1" />
      <span>{{ dragging ? 'Release to load the CSV' : 'Drop the participant list from Moodle (CSV) here or' }} <u v-if="!dragging">choose a file</u></span>
      <input type="file" accept=".csv,.txt,text/csv" hidden @change="file = [...(($event.target as HTMLInputElement).files ?? [])]" />
    </label>
    <v-file-input v-else v-model="file" data-tour="group-work-file" label="Participant list from Moodle (CSV)" accept=".csv,.txt,text/csv" prepend-icon="mdi-file-delimited-outline" density="compact" show-size :loading="reading" />
    <GroupWorkCsvHelp v-if="!csv" />
    <v-alert v-if="failure" type="error" variant="tonal" density="compact" class="mb-4">{{ failure }}</v-alert>
    <!-- Outside the CSV: after applying, the file is gone, the result stays until the next file. -->
    <v-alert v-if="appliedRooms.length" type="success" variant="tonal" density="compact" class="mb-4" :title="appliedTitle">
      <template v-if="missingPeople.length">
        Not in the Feedbacksystem, so not in their room:
        <ul class="ml-4">
          <li v-for="room in missingPeople" :key="room.roomId">{{ room.name }}: {{ room.missing.join(', ') }}</li>
        </ul>
      </template>
    </v-alert>

    <template v-if="csv">
      <p class="text-medium-emphasis mb-4">
        {{ csv.people }} people · {{ csv.groups.length }} groups<template v-if="csv.caseStudies.length"> · {{ csv.caseStudies.length }} case studies</template>
      </p>
      <!-- What the import would do and what needs a look, at a glance; a problem chip jumps to its box below. -->
      <div v-if="summary.length" class="d-flex flex-wrap align-center ga-2 mb-4">
        <v-chip v-for="item in summary" :key="item.label" size="small" variant="tonal" :color="item.color" :prepend-icon="item.icon" @click="item.target && jumpTo(item.target)">{{ item.label }}</v-chip>
        <button v-if="changeCount" type="button" class="reset text-caption text-primary" @click="resetEdits">Reset changes</button>
      </div>

      <!-- Without case studies there is nothing to match; the rooms get only their members. -->
      <h3 v-if="csv.caseStudies.length" class="text-subtitle-1 font-weight-medium mb-2">Case study → task</h3>
      <div v-for="caseStudy in csv.caseStudies" :key="caseStudy" class="d-flex align-center ga-3 mb-2">
        <span class="case-study">F{{ caseStudy }}</span>
        <v-select :model-value="choices[caseStudy].taskId" :items="tasks" item-title="name" item-value="id" label="Task" density="compact" hide-details :loading="loadingTasks" @update:model-value="chooseTask(caseStudy, $event)" />
        <v-select v-model="choices[caseStudy].versionId" :items="versions[choices[caseStudy].taskId ?? ''] ?? []" :item-title="releaseLabel" item-value="id" label="Release" density="compact" hide-details :disabled="!choices[caseStudy].taskId" class="release" />
      </div>

      <!-- Each problem once, with what to do; the table below shows only what applying does. -->
      <template v-if="blocked.length || csv.skipped.length || missingPeopleInFile.length || nameless.length">
        <h3 class="text-subtitle-1 font-weight-medium mb-2" :class="{ 'mt-6': csv.caseStudies.length }">To clarify</h3>
        <v-alert v-if="blocked.length" id="group-work-blocked" type="error" variant="tonal" density="compact" class="mb-2" :title="`${blocked.length} ${blocked.length === 1 ? 'group can\'t' : 'groups can\'t'} be created`" text='Choose a task for the case study under "Case study → task".'>
          <ul class="ml-4 mt-1">
            <li v-for="group in blocked" :key="group.name">{{ group.name }}: {{ problemOf(group) }}</li>
          </ul>
        </v-alert>
        <v-alert v-if="csv.skipped.length" id="group-work-skipped" type="warning" variant="tonal" density="compact" class="mb-2" :title="`${csv.skipped.length} ${csv.skipped.length === 1 ? 'row was' : 'rows were'} skipped and get no room`" text="Fix them in the CSV and load it again.">
          <v-btn size="small" variant="text" class="mt-1 px-1" :append-icon="showSkipped ? 'mdi-chevron-up' : 'mdi-chevron-down'" @click="showSkipped = !showSkipped">{{ showSkipped ? 'Hide rows' : `Show rows ${csv.skipped.map((entry) => entry.row).join(', ')}` }}</v-btn>
          <v-table v-if="showSkipped" density="compact" class="skipped mt-1">
            <thead>
              <tr>
                <th>Row</th>
                <th>Person</th>
                <th>Login name / email</th>
                <th>Group</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="entry in csv.skipped" :key="entry.row">
                <td>{{ entry.row }}</td>
                <td>{{ entry.name || '—' }}</td>
                <td class="login">{{ entry.username || '—' }}</td>
                <td>{{ entry.group || '—' }}</td>
                <td>{{ entry.reason }}</td>
              </tr>
            </tbody>
          </v-table>
        </v-alert>
        <v-alert v-if="missingPeopleInFile.length" id="group-work-missing" type="warning" icon="mdi-account-off-outline" variant="tonal" density="compact" class="mb-2" :title="`${missingPeopleInFile.length} ${missingPeopleInFile.length === 1 ? 'person is' : 'people are'} not in the Feedbacksystem yet`" text="They get access once they've signed in and the CSV is applied again.">
          <p class="mt-1 mb-0">{{ missingPeopleInFile.map((entry) => `${entry.name} (${entry.group})`).join(', ') }}</p>
        </v-alert>
        <v-alert v-if="nameless.length" id="group-work-nameless" color="grey" icon="mdi-card-account-details-outline" variant="tonal" density="compact" class="mb-2" :title="`${nameless.length} ${nameless.length === 1 ? 'person has' : 'people have'} no name in the CSV`" text='Without "Vorname" and "Nachname" the preview shows the login name or email.'>
          <p class="mt-1 mb-0">{{ nameless.map((entry) => `${entry.username} (${entry.group})`).join(', ') }}</p>
        </v-alert>
      </template>

      <h3 class="text-subtitle-1 font-weight-medium mb-2 mt-6">Groups</h3>
      <p v-if="!rows.length" class="text-medium-emphasis">No group can be created yet.</p>
      <!-- Editable before applying, with the same chips as the overview; what differs from the file gets a blue dot. -->
      <v-table v-else density="compact">
        <thead>
          <tr>
            <th>Room</th>
            <th>Tasks</th>
            <th>Members</th>
            <th>Check</th>
            <th class="exclude"></th>
          </tr>
        </thead>
        <tbody>
          <template v-for="group in rows" :key="group.name">
            <tr :class="{ 'row--excluded': group.excluded }">
              <td>{{ group.name }}</td>
              <td>
                <v-chip v-for="caseStudy in group.source.caseStudies" :key="caseStudy" size="small" variant="outlined" prepend-icon="mdi-clipboard-text-outline" class="mr-1 my-1 removable" :class="{ 'edit--gone edit--changed': caseStudyRemoved(group, caseStudy) }"
                  >{{ taskLabel(caseStudy) }} <v-icon :icon="caseStudyRemoved(group, caseStudy) ? 'mdi-undo' : 'mdi-close-circle'" size="16" class="chip-action ml-1" role="button" tabindex="0" :aria-label="caseStudyRemoved(group, caseStudy) ? 'Keep this task' : 'Leave this task out'" @click.stop="toggleCaseStudy(group, caseStudy)" @keydown.enter.stop="toggleCaseStudy(group, caseStudy)"
                /></v-chip>
                <v-chip v-for="task in group.extraTasks" :key="task.taskId" size="small" variant="outlined" color="primary" prepend-icon="mdi-clipboard-text-outline" class="mr-1 my-1 removable edit--changed"
                  >{{ task.label }} <v-icon icon="mdi-close-circle" size="16" class="chip-action ml-1" role="button" tabindex="0" aria-label="Leave this task out" @click.stop="dropTask(group, task.taskId)" @keydown.enter.stop="dropTask(group, task.taskId)"
                /></v-chip>
                <v-chip size="small" variant="outlined" color="primary" prepend-icon="mdi-plus" class="add my-1" @click="openAdd('task', group)">Task</v-chip>
              </td>
              <td>
                <!-- Whoever has no FBS account yet does not get into the room: faded and dashed, with an explanation. A click on a person moves them to another group. -->
                <v-menu v-for="member in group.shownMembers" :key="member.username">
                  <template #activator="{ props: menu }">
                    <v-chip
                      v-bind="menu"
                      size="small"
                      class="mr-1 my-1 removable"
                      :class="{ 'member--missing': isMissing(group, member.username), 'member--nameless': member.name === member.username, 'edit--gone': member.gone, 'edit--changed': member.gone || member.added }"
                      :color="member.added ? 'primary' : undefined"
                      :variant="isMissing(group, member.username) ? 'outlined' : 'tonal'"
                      :prepend-icon="isMissing(group, member.username) ? 'mdi-account-off-outline' : undefined"
                      :title="member.from ? `Moved here from ${member.from}` : isMissing(group, member.username) ? `${member.username}: not in the Feedbacksystem yet – they need to sign in once` : member.username"
                      >{{ member.name }} <v-icon :icon="member.gone ? 'mdi-undo' : 'mdi-close-circle'" size="16" class="chip-action ml-1" role="button" tabindex="0" :aria-label="member.gone ? 'Keep this person' : 'Leave this person out'" @click.stop="toggleMember(group, member)" @keydown.enter.stop="toggleMember(group, member)"
                    /></v-chip>
                  </template>
                  <v-list v-if="!member.gone" density="compact">
                    <v-list-subheader>{{ member.name }}</v-list-subheader>
                    <v-list-item v-for="other in moveTargets(group)" :key="other" prepend-icon="mdi-swap-horizontal" :title="`Move to ${other}`" @click="move(group, member, other)" />
                  </v-list>
                </v-menu>
                <v-chip size="small" variant="outlined" color="primary" class="add my-1" title="Add member" aria-label="Add member" @click="openAdd('member', group)"><v-icon icon="mdi-account-plus-outline" size="16" /></v-chip>
              </td>
              <td class="keep">
                <div :class="statusOf(group).tone">{{ statusOf(group).text }}</div>
              </td>
              <td class="keep exclude">
                <v-btn size="x-small" variant="text" :icon="group.excluded ? 'mdi-undo' : 'mdi-cancel'" :title="group.excluded ? 'Include the group again' : 'Leave the group out of this import'" :aria-label="group.excluded ? 'Include the group again' : 'Leave the group out of this import'" @click="toggleExcluded(group)" />
              </td>
            </tr>
            <!-- The bar for a task or people of this group, right below its row. -->
            <tr v-if="adding && addingTo === group.name">
              <td colspan="5" class="bar-cell"><GroupWorkAdd :target="adding" local @close="adding = null" @chosen="addChosen" /></td>
            </tr>
          </template>
        </tbody>
      </v-table>

      <v-alert v-if="planFailure" type="error" variant="tonal" density="compact" class="mt-4">The check against the existing rooms failed: {{ planFailure }}</v-alert>
      <v-alert v-if="createFailure" type="error" variant="tonal" density="compact" class="mt-4">{{ createFailure }} What was applied before stays; applying again sends only what is still missing.</v-alert>

      <div class="d-flex align-center justify-end ga-3 mt-4">
        <span v-if="creating" class="text-caption text-medium-emphasis">{{ progress }} of {{ progressTotal }} groups done</span>
        <button v-else-if="needsCourse" type="button" class="course-hint text-caption text-warning font-weight-medium" @click="focusCourse"><v-icon icon="mdi-arrow-up" size="14" /> Enter the course name first</button>
        <span v-else-if="blocked.length" class="text-caption text-error">{{ blocked.length }} {{ blocked.length === 1 ? 'group' : 'groups' }} blocked, not applied</span>
        <v-btn v-if="changeCount" variant="outlined" prepend-icon="mdi-download" @click="downloadCsv">Download corrected CSV</v-btn>
        <v-btn color="primary" variant="flat" :disabled="!changes.length || planning || !course?.trim()" :loading="creating" @click="create">{{ changes.length ? `Apply ${changes.length} ${changes.length === 1 ? 'change' : 'changes'}` : 'Nothing to apply' }}</v-btn>
      </div>
      <!-- Changes live only here; the corrected file keeps them for the next import. -->
      <p class="text-caption text-medium-emphasis text-right mt-2 mb-0">
        <v-icon icon="mdi-information-outline" size="14" />
        {{ changeCount ? 'Changes here are not in your file. Download the corrected CSV if you import it again.' : 'Afterwards you can add or remove tasks and people per group in the overview below.' }}
      </p>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { notifyError } from '@/composables/useNotifications'
import { apiErrorMessage } from '@/collab/kit/collabKit'
import httpClient from '@/services/api/httpClient'
import taskService from '@/services/task/task.service'
import type { Task, TaskVersionInfo } from '@/services/api/types/task'
import { collabSettings } from '@/collab/settings/collabSettings'
import { saveTextFile } from '@/utils/modelPersistence'
import { sendGroups, type AppliedRoom } from './groupWork'
import GroupWorkAdd, { type AddChoice, type AddTarget } from './GroupWorkAdd.vue'
import GroupWorkCsvHelp from './GroupWorkCsvHelp.vue'
import { currentSemester, decodeCsv, numberOf, parseGroupWorkCsv, toGroupWorkCsv, type CsvGroup, type CsvPerson, type GroupWorkCsv } from './groupWorkCsv'

/** `courses`: the courses of earlier imports to pick from, so the same course is written the same way. */
withDefaults(defineProps<{ courses?: string[] }>(), { courses: () => [] })

/** Reports that rooms were created or completed, so <ck-management> and the overview reload. */
const emit = defineEmits<{ created: [] }>()

/** How many groups one request creates at most; the same limit as MAX_GROUPS in api/…/schemas/group_work.py. */
const BATCH = 10

interface Choice {
  taskId: string | null
  versionId: string | null
}

const csv = shallowRef<GroupWorkCsv | null>(null)
const failure = ref('')
const reading = ref(false)
const tasks = shallowRef<Task[]>([])
const loadingTasks = ref(false)
// Per case study the task and its release; the releases of each task are loaded once.
const choices = reactive<Record<string, Choice>>({})
const versions = reactive<Record<string, TaskVersionInfo[]>>({})

const releaseLabel = (version: TaskVersionInfo) => (version.releaseName ? `${version.releaseName} · v${version.versionNumber}` : `v${version.versionNumber}`)

const load = async (files: File | File[] | null | undefined) => {
  const file = Array.isArray(files) ? files[0] : files
  csv.value = null
  failure.value = ''
  createFailure.value = ''
  if (!file) return
  appliedRooms.value = []
  reading.value = true
  try {
    const parsed = parseGroupWorkCsv(decodeCsv(await file.arrayBuffer()))
    // A choice stays if the same case study comes up again in the next file.
    for (const caseStudy of parsed.caseStudies) choices[caseStudy] ??= { taskId: null, versionId: null }
    csv.value = parsed
    assignByNumber()
  } catch (error) {
    failure.value = (error as Error).message
  } finally {
    reading.value = false
  }
}

// The chosen file, dropped or picked; changing it loads it, clearing it resets the import.
const file = shallowRef<File[]>([])
const dragging = ref(false)
// Another file throws the changes of the preview away; asked first, and on no the old file stays.
let keepFile = false
watch(file, (files, previous) => {
  if (keepFile) return void (keepFile = false)
  if (changeCount.value && !window.confirm('Discard the changes made in the preview?')) {
    keepFile = true
    file.value = previous
    return
  }
  resetEdits()
  void load(files)
})

/** Takes the first dropped file; the import knows no several files. */
const drop = (event: DragEvent) => {
  dragging.value = false
  const dropped = event.dataTransfer?.files[0]
  if (dropped) file.value = [dropped]
}

const chooseTask = async (caseStudy: string, taskId: string | null) => {
  const choice = choices[caseStudy]
  choice.taskId = taskId
  choice.versionId = null
  if (!taskId) return
  try {
    versions[taskId] ??= (await taskService.listVersions(taskId, 0, 100)).data.items.filter((version) => version.kind === 'release')
  } catch {
    notifyError('The releases of this task could not be loaded.')
    return
  }
  // As in "From task": the latest release, unless another task was chosen meanwhile.
  if (choice.taskId === taskId) choice.versionId = tasks.value.find((task) => task.id === taskId)?.latestReleaseId ?? versions[taskId][0]?.id ?? null
}

/** Gives each case study without a choice the task with its number; a choice made by hand stays. */
const assignByNumber = () => {
  for (const caseStudy of csv.value?.caseStudies ?? []) {
    const task = tasks.value.find((item) => numberOf(item) === caseStudy)
    if (task && !choices[caseStudy].taskId) void chooseTask(caseStudy, task.id)
  }
}

const taskLabel = (caseStudy: string) => tasks.value.find((task) => task.id === choices[caseStudy]?.taskId)?.name ?? `F${caseStudy}`

/** What still keeps a group from being created; null when it is ready. Any number of case studies is fine, none too. */
const problemOf = (group: CsvGroup) => {
  const missing = group.caseStudies.filter((caseStudy) => !choices[caseStudy]?.versionId)
  return missing.length ? `no task for ${missing.map((caseStudy) => `F${caseStudy}`).join(', ')}` : null
}
/** What the backend plans for a group: a new room, or what the existing room of this course lacks. */
interface PlannedRoom {
  name: string
  roomId: string | null
  newMembers: string[]
  newTasks: { taskId: string; versionId: string }[]
  missing: string[]
}

const course = ref<string | null>('')
const courseField = ref<{ $el: HTMLElement; focus: () => void }>()
/** A file is loaded but the course is missing; field and button then say so. */
const needsCourse = computed(() => !!csv.value && !course.value?.trim())
const focusCourse = () => {
  courseField.value?.$el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  courseField.value?.focus()
}
const plans = ref<Record<string, PlannedRoom>>({})
const planning = ref(false)
const planFailure = ref('')
const appliedRooms = ref<AppliedRoom[]>([])
const missingPeople = computed(() => appliedRooms.value.filter((room) => room.missing.length))
const appliedTitle = computed(() => {
  const created = appliedRooms.value.filter((room) => room.created).length
  const completed = appliedRooms.value.length - created
  return [created && `${created} ${created === 1 ? 'room' : 'rooms'} created`, completed && `${completed} ${completed === 1 ? 'room' : 'rooms'} completed`].filter(Boolean).join(', ')
})
const creating = ref(false)
const createFailure = ref('')
const progress = ref(0)
const progressTotal = ref(0)

/** A task added in the preview; with an F number it also goes into the corrected CSV. */
interface AddedTask {
  taskId: string
  versionId: string
  label: string
}
/** What the preview changed on a group of the file; nothing of it is in the file. `from`: moved here from that group. */
interface GroupEdit {
  addedTasks: AddedTask[]
  removedCaseStudies: string[]
  addedMembers: (CsvPerson & { from?: string })[]
  removedMembers: string[]
  excluded: boolean
}
/** A group as the preview shows and sends it: the file with the changes on top. */
interface PreviewGroup extends CsvGroup {
  source: CsvGroup
  extraTasks: AddedTask[]
  excluded: boolean
  /** For the table: the people of the file, the removed ones struck through, then the added ones. */
  shownMembers: (CsvPerson & { gone?: boolean; added?: boolean; from?: string })[]
}

const edits = reactive<Record<string, GroupEdit>>({})
const NO_EDIT: GroupEdit = Object.freeze({ addedTasks: [], removedCaseStudies: [], addedMembers: [], removedMembers: [], excluded: false })
const editOf = (name: string) => edits[name] ?? NO_EDIT
const edit = (name: string) => (edits[name] ??= { addedTasks: [], removedCaseStudies: [], addedMembers: [], removedMembers: [], excluded: false })
const resetEdits = () => Object.keys(edits).forEach((name) => delete edits[name])
const changeCount = computed(() => Object.values(edits).reduce((sum, e) => sum + e.addedTasks.length + e.removedCaseStudies.length + e.addedMembers.length + e.removedMembers.length + (e.excluded ? 1 : 0), 0))

const groups = computed<PreviewGroup[]>(() =>
  (csv.value?.groups ?? []).map((source) => {
    const e = editOf(source.name)
    const kept = source.members.filter((member) => !e.removedMembers.includes(member.username))
    const added = e.addedMembers.filter((member) => !kept.some((other) => other.username === member.username))
    return {
      name: source.name,
      source,
      caseStudies: source.caseStudies.filter((caseStudy) => !e.removedCaseStudies.includes(caseStudy)),
      members: [...kept, ...added],
      extraTasks: e.addedTasks,
      excluded: e.excluded,
      shownMembers: [...source.members.map((member) => ({ ...member, gone: e.removedMembers.includes(member.username) })), ...added.map((member) => ({ ...member, added: true }))]
    }
  })
)

const caseStudyRemoved = (group: PreviewGroup, caseStudy: string) => editOf(group.name).removedCaseStudies.includes(caseStudy)
const toggleCaseStudy = (group: PreviewGroup, caseStudy: string) => {
  const list = edit(group.name).removedCaseStudies
  list.includes(caseStudy) ? list.splice(list.indexOf(caseStudy), 1) : list.push(caseStudy)
}
const dropTask = (group: PreviewGroup, taskId: string) => {
  const list = edit(group.name).addedTasks
  list.splice(
    list.findIndex((task) => task.taskId === taskId),
    1
  )
}
/** Out of the file: struck through, and back again; whoever was moved away from here also leaves the other group. Added: gone. */
const toggleMember = (group: PreviewGroup, member: PreviewGroup['shownMembers'][number]) => {
  const e = edit(group.name)
  if (member.added)
    return void e.addedMembers.splice(
      e.addedMembers.findIndex((other) => other.username === member.username),
      1
    )
  if (!e.removedMembers.includes(member.username)) return void e.removedMembers.push(member.username)
  e.removedMembers.splice(e.removedMembers.indexOf(member.username), 1)
  for (const other of Object.values(edits)) {
    const moved = other.addedMembers.findIndex((person) => person.username === member.username && person.from === group.name)
    if (moved >= 0) other.addedMembers.splice(moved, 1)
  }
}
const moveTargets = (group: PreviewGroup) => groups.value.filter((other) => other.name !== group.name && !problemOf(other)).map((other) => other.name)
const move = (group: PreviewGroup, member: CsvPerson, to: string) => {
  if (member.row) edit(group.name).removedMembers.push(member.username)
  else
    edit(group.name).addedMembers.splice(
      edit(group.name).addedMembers.findIndex((other) => other.username === member.username),
      1
    )
  const target = edit(to)
  if (!target.addedMembers.some((other) => other.username === member.username)) target.addedMembers.push({ ...member, row: 0, from: group.name })
}
const toggleExcluded = (group: PreviewGroup) => (edit(group.name).excluded = !group.excluded)

/** The bar of the overview, here without sending: it only hands back what was chosen. */
const adding = ref<AddTarget | null>(null)
const addingTo = ref('')
const openAdd = (kind: AddTarget['kind'], group: PreviewGroup) => {
  addingTo.value = group.name
  adding.value = { kind, targets: [{ course: course.value?.trim() ?? '', rooms: [group.name] }] }
}
const addChosen = (choice: AddChoice) => {
  const e = edit(addingTo.value)
  const group = groups.value.find((item) => item.name === addingTo.value)
  if (choice.kind === 'task') {
    if (!e.addedTasks.some((task) => task.taskId === choice.taskId)) e.addedTasks.push({ taskId: choice.taskId, versionId: choice.versionId, label: choice.label })
    return
  }
  for (const username of choice.usernames) if (!group?.members.some((member) => member.username === username)) e.addedMembers.push({ row: 0, username, name: username, firstName: '', lastName: '' })
}

/** The file as the preview shows it now, for the next import; excluded groups stay out. */
const downloadCsv = () => {
  const numbered = (group: PreviewGroup) => [...new Set([...group.caseStudies, ...group.extraTasks.map((task) => numberOf(tasks.value.find((item) => item.id === task.taskId) ?? ({ name: '' } as Task))).filter((number): number is string => !!number)])]
  saveTextFile(toGroupWorkCsv(groups.value.filter((group) => !group.excluded && group.members.length).map((group) => ({ name: group.name, caseStudies: numbered(group), members: group.members }))), 'participants-corrected.csv', 'text/csv')
}

/** The groups without a problem, as rows of the table; excluded ones stay visible, grey. */
const rows = computed(() => groups.value.filter((group) => !problemOf(group)))
/** What is checked and sent: the rows that are not excluded. */
const valid = computed(() => rows.value.filter((group) => !group.excluded))
const additionsOf = (plan: PlannedRoom) => plan.newMembers.length + plan.newTasks.length
/** What "Apply" sends: new rooms and existing ones that lack something. */
/** Who has no FBS account according to the check; nobody without a check. */
const missingOf = (group: CsvGroup) => plans.value[group.name]?.missing ?? []
const isMissing = (group: CsvGroup, username: string) => missingOf(group).includes(username)
/** The groups the file keeps from being created, such as a case study without a task. */
const blocked = computed(() => groups.value.filter((group) => !group.excluded && problemOf(group)))
/** Who the check found no FBS account for, with their group. */
const missingPeopleInFile = computed(() => valid.value.flatMap((group) => group.members.filter((member) => isMissing(group, member.username)).map((member) => ({ name: member.name, group: group.name }))))
/** Who has neither "Vorname" nor "Nachname": the parser then uses the login name or email as the name. */
const nameless = computed(() => valid.value.flatMap((group) => group.members.filter((member) => member.row && member.name === member.username).map((member) => ({ username: member.username, group: group.name }))))
const showSkipped = ref(false)

/** The chips above: what applying does (once the check knows) and what needs a look, only what occurs. */
const summary = computed(() => {
  const planned = valid.value.map((group) => plans.value[group.name]).filter(Boolean)
  const items: { label: string; color: string; icon: string; target?: string }[] = []
  const add = (n: number, label: string, color: string, icon: string, target?: string) => n && items.push({ label: `${n} ${label}`, color, icon, target })
  add(planned.filter((plan) => !plan.roomId).length, 'new', 'success', 'mdi-plus')
  add(planned.filter((plan) => plan.roomId && additionsOf(plan)).length, 'to complete', 'warning', 'mdi-arrow-up')
  add(planned.filter((plan) => plan.roomId && !additionsOf(plan)).length, 'up to date', 'grey', 'mdi-check')
  add(blocked.value.length, 'blocked', 'error', 'mdi-cancel', 'group-work-blocked')
  add(csv.value?.skipped.length ?? 0, csv.value?.skipped.length === 1 ? 'row skipped' : 'rows skipped', 'warning', 'mdi-table-row-remove', 'group-work-skipped')
  add(missingPeopleInFile.value.length, 'not in FBS', 'warning', 'mdi-account-off-outline', 'group-work-missing')
  add(nameless.value.length, 'without name', 'grey', 'mdi-card-account-details-outline', 'group-work-nameless')
  add(rows.value.length - valid.value.length, 'excluded', 'grey', 'mdi-cancel')
  add(changeCount.value, changeCount.value === 1 ? 'change in the preview' : 'changes in the preview', 'primary', 'mdi-pencil')
  return items
})
const jumpTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
const changes = computed(() => valid.value.filter((group) => plans.value[group.name] && (!plans.value[group.name].roomId || additionsOf(plans.value[group.name]))))

const count = (n: number, one: string, many: string) => `+${n} ${n === 1 ? one : many}`
/** The check column: first errors of the file, then what the import would do with the group. */
const statusOf = (group: PreviewGroup) => {
  if (group.excluded) return { text: 'excluded', tone: 'text-medium-emphasis' }
  const problem = problemOf(group)
  if (problem) return { text: problem, tone: 'text-error' }
  if (!course.value?.trim()) return { text: 'enter the course name', tone: 'text-medium-emphasis' }
  const plan = plans.value[group.name]
  if (!plan) return { text: planning.value ? 'checking…' : '—', tone: 'text-medium-emphasis' }
  if (!plan.roomId) return { text: 'new room', tone: 'text-success' }
  if (!additionsOf(plan)) return { text: 'exists · up to date', tone: 'text-medium-emphasis' }
  const parts = [plan.newMembers.length && count(plan.newMembers.length, 'person', 'people'), plan.newTasks.length && count(plan.newTasks.length, 'model', 'models')].filter(Boolean)
  return { text: `exists · ${parts.join(' · ')}`, tone: 'text-warning' }
}

/** The group as the backend takes it: login names, per case study the chosen task, and the tasks added in the preview. */
const requestOf = (group: PreviewGroup) => {
  const fromFile = group.caseStudies.map((caseStudy) => ({ taskId: choices[caseStudy].taskId, versionId: choices[caseStudy].versionId }))
  const extra = group.extraTasks.filter((task) => !fromFile.some((other) => other.taskId === task.taskId)).map(({ taskId, versionId }) => ({ taskId, versionId }))
  return { name: group.name, usernames: group.members.map((member) => member.username), tasks: [...fromFile, ...extra] }
}

// Only the answer to the last check counts; an older one may arrive later.
let planRun = 0
/** Asks the backend what would happen to the groups, in the same batches as when applying; nothing is written. */
const preview = async () => {
  const run = ++planRun
  const groups = valid.value
  const name = course.value?.trim()
  planFailure.value = ''
  if (!name || !groups.length) {
    plans.value = {}
    return
  }
  planning.value = true
  try {
    const next: Record<string, PlannedRoom> = {}
    for (let start = 0; start < groups.length; start += BATCH) {
      const { data } = await httpClient.post<{ rooms: PlannedRoom[] }>('/v1/group-work/preview', { course: name, groups: groups.slice(start, start + BATCH).map(requestOf) })
      for (const room of data.rooms) next[room.name] = room
    }
    if (run === planRun) plans.value = next
  } catch (error) {
    if (run === planRun) planFailure.value = apiErrorMessage(error)
  } finally {
    if (run === planRun) planning.value = false
  }
}

// Course, file and tasks often change in quick succession; the check runs only once it has been quiet for a while.
let planTimer: ReturnType<typeof setTimeout> | undefined
watch(
  () => JSON.stringify([course.value?.trim(), valid.value.map(requestOf)]),
  () => {
    clearTimeout(planTimer)
    plans.value = {}
    planTimer = setTimeout(() => void preview(), collabSettings.hints.importDelayMs)
  }
)

/** Applies the plan in batches; if one fails, what came before stays, and another try sends only what is still missing. */
const create = async () => {
  const groups = changes.value
  const name = course.value?.trim()
  if (!name) return
  creating.value = true
  createFailure.value = ''
  appliedRooms.value = []
  progress.value = 0
  progressTotal.value = groups.length
  try {
    for (let start = 0; start < groups.length; start += BATCH) {
      const rooms = await sendGroups(name, groups.slice(start, start + BATCH).map(requestOf))
      appliedRooms.value = [...appliedRooms.value, ...rooms]
      progress.value += rooms.length
    }
    // All applied: the changes are done, the file goes, the import is back at the drop area.
    resetEdits()
    file.value = []
  } catch (error) {
    createFailure.value = apiErrorMessage(error)
    // The file stays; the check shows the new state, so "up to date" for everything applied already.
    void preview()
  } finally {
    creating.value = false
    if (progress.value) emit('created')
  }
}

onMounted(async () => {
  loadingTasks.value = true
  try {
    tasks.value = (await taskService.list(0, 100, { visibility: 'published' })).data.items
    // The CSV may be loaded before the tasks are there.
    assignByNumber()
  } catch {
    notifyError('Tasks could not be loaded.')
  } finally {
    loadingTasks.value = false
  }
})
</script>

<style scoped>
.bar-cell {
  padding: 0 !important;
}

/* The hint under the course field in the color of its frame. */
.course--missing :deep(.v-messages) {
  color: rgb(var(--v-theme-warning));
  opacity: 1;
}

.course-hint {
  text-decoration: underline dotted;
  text-underline-offset: 3px;
}

.reset {
  text-decoration: underline dotted;
  text-underline-offset: 3px;
}

/* As in the overview: the × only on hover, without hover always. */
.removable .chip-action {
  opacity: 0;
  cursor: pointer;
  transition: opacity 0.15s;
}

.removable:hover .chip-action,
.removable:focus-within .chip-action,
.edit--gone .chip-action {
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

/* Dashed like in the overview: here something can be added. */
.add {
  border-style: dashed;
}

/* Different from the file: a blue dot; left out: struck through, with the arrow to undo. */
.edit--changed {
  position: relative;
  overflow: visible;
}

.edit--changed::after {
  content: '';
  position: absolute;
  top: -2px;
  right: -2px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: rgb(var(--v-theme-primary));
}

.edit--gone {
  text-decoration: line-through;
  opacity: 0.5;
}

.row--excluded td:not(.keep) {
  opacity: 0.45;
}

.exclude {
  width: 40px;
}

.group-work-import {
  padding: 4px 0;
}

.drop-zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 22px 16px;
  border: 1.5px dashed rgba(var(--v-theme-on-surface), 0.38);
  border-radius: 8px;
  color: rgba(var(--v-theme-on-surface), 0.6);
  text-align: center;
  cursor: pointer;
}

/* Children catch no drag events, or the highlight flickers while moving over them. */
.drop-zone > * {
  pointer-events: none;
}

.drop-zone--over {
  border-color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.08);
  color: rgb(var(--v-theme-primary));
}

.case-study {
  min-width: 96px;
  font-weight: 600;
}

.release {
  max-width: 220px;
}

/* The table lies in the tinted alert and takes its color. */
.skipped {
  background: transparent;
  color: inherit;
}

/* Without a name the login name or email shows; set apart so it doesn't pass for a name. */
.member--nameless {
  font-family: monospace;
}

.member--missing {
  border-style: dashed;
  opacity: 0.6;
}

.login {
  font-family: monospace;
}
</style>
