<template>
  <!-- Das Archiv als eigene Ansicht von Group work, im Stil der Collab settings: Rahmen mit Kopf, links die Auswahl, rechts die Karte. -->
  <div ref="root" class="shell">
    <div class="shell__head">
      <v-icon icon="mdi-archive-outline" size="20" />
      <span class="shell__title">Archive</span>
      <TourBeacon :tour-id="groupArchiveTour.id" />
      <v-spacer />
      <v-btn variant="outlined" prepend-icon="mdi-arrow-left" data-tour="group-archive-back" @click="emit('back')">Group work</v-btn>
    </div>
    <v-progress-linear v-if="loading" indeterminate />
    <div v-else class="shell__main">
      <nav class="side" aria-label="Archive" data-tour="group-archive-list">
        <button v-for="each in kinds" :key="each.kind" type="button" class="item" :class="{ 'item--on': selected === each.kind }" :disabled="!kindEntries(each.kind).length" @click="selected = each.kind">
          <v-icon :icon="each.icon" size="18" />
          <span class="item__name">{{ each.label }}</span>
          <v-chip size="x-small" label>{{ kindEntries(each.kind).length }}</v-chip>
        </button>
        <template v-if="courses.length">
          <div class="side__title" data-tour="group-archive-courses">
            <v-icon icon="mdi-school-outline" size="18" />
            <span class="side__name">Courses</span>
            <v-chip size="x-small" label>{{ courses.length }}</v-chip>
          </div>
          <button v-for="one in courses" :key="one.key" type="button" class="item item--course" :class="{ 'item--on': selected === one.key }" @click="selected = one.key">
            <span class="item__name">
              {{ one.name }}
              <small>{{ day(one.at) }}</small>
            </span>
            <v-chip size="x-small" label>{{ one.entries.length }}</v-chip>
          </button>
        </template>
      </nav>
      <div class="detail" data-tour="group-archive-detail">
        <p v-if="!entries.length" class="text-medium-emphasis mb-0">The archive is empty.</p>
        <div v-else-if="shown" class="card">
          <div class="d-flex align-center flex-wrap ga-2 mb-2">
            <span class="title">{{ shown.title }}</span>
            <v-spacer />
            <v-text-field v-model="search" :placeholder="course ? 'Search this course' : `Search ${shown.title.toLowerCase()}`" prepend-inner-icon="mdi-magnify" density="compact" variant="outlined" hide-details clearable class="search" />
            <v-btn v-if="course" color="primary" variant="flat" data-tour="group-archive-restore-course" :loading="restoring" :disabled="busy !== null || purging" @click="restoreCourse">Restore course</v-btn>
            <v-btn v-if="course && deleteOffered()" color="error" variant="outlined" :disabled="busy !== null || restoring || purging" @click="deletingCourse = course">Delete course</v-btn>
          </div>
          <div class="callout">{{ shown.about }}</div>
          <p v-if="!rows.length" class="text-medium-emphasis mb-0">Nothing matches.</p>
          <v-table v-else density="comfortable">
            <tbody>
              <tr v-for="entry in rows" :key="entry._id">
                <td>
                  <v-chip size="small" label>{{ kindLabel[entry.kind] }}</v-chip>
                </td>
                <td>{{ entry.name }}</td>
                <td class="text-medium-emphasis">{{ day(entry.archivedAt) }}</td>
                <td class="text-right text-no-wrap">
                  <v-btn size="small" variant="text" :loading="busy === entry._id" :disabled="busy !== null || restoring || purging" @click="restore(entry)">Restore</v-btn>
                  <v-btn v-if="deleteOffered()" size="small" variant="text" color="error" :disabled="busy !== null || restoring || purging" @click="deleting = entry">Delete</v-btn>
                </td>
              </tr>
            </tbody>
          </v-table>
        </div>
      </div>
    </div>
  </div>
  <v-dialog :model-value="deleting !== null" width="440" persistent>
    <v-card v-if="deleting" :title="`Delete ${deleting.name} for good?`">
      <v-card-text class="pt-0">It is deleted with everything that hangs on it. This can't be undone.</v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn variant="text" :disabled="busy !== null" @click="deleting = null">Cancel</v-btn>
        <v-btn color="error" variant="text" :loading="busy === deleting._id" @click="remove">Delete</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
  <v-dialog :model-value="deletingCourse !== null" width="440" persistent>
    <v-card v-if="deletingCourse" :title="`Delete ${deletingCourse.name} for good?`">
      <v-card-text class="pt-0">{{ contents(deletingCourse) }} of this course are deleted with everything that hangs on them. This can't be undone.</v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn variant="text" :disabled="purging" @click="deletingCourse = null">Cancel</v-btn>
        <v-btn color="error" variant="text" :loading="purging" @click="removeCourse">Delete course</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { notifyError, notifySuccess } from '@/composables/useNotifications'
import httpClient from '@/services/api/httpClient'
import { apiErrorMessage, collabErrorMessage, loadCollabKit } from '@/collab/kit/collabKit'
import type { ArchiveEntry, ArchiveKind, CollabKitError } from '@/collab/kit/collabKitV1'
import { deleteOffered } from '@/collab/settings/collabSettings'
import TourBeacon from '@/components/tours/TourBeacon.vue'
import { useTours } from '@/composables/useTours'
import { autoStartTour, useShownInCk } from '@/composables/useShareTours'
import { groupArchiveTour } from '@/tours/collabAdmin'
import { sameName } from './groupWork'

/** `back`: zurück zur Kursliste; `changed`: etwas ist wieder da, die Übersicht und <ck-management> laden neu. */
const emit = defineEmits<{ back: []; changed: [] }>()

const kinds: { kind: ArchiveKind; label: string; icon: string }[] = [
  { kind: 'room', label: 'Rooms', icon: 'mdi-door-open' },
  { kind: 'group', label: 'Groups', icon: 'mdi-account-multiple-outline' },
  { kind: 'workpiece', label: 'Workpieces', icon: 'mdi-file-document-outline' }
]
const kindLabel: Record<ArchiveKind, string> = { room: 'Room', group: 'Group', workpiece: 'Workpiece' }

/** Wie das Backend beim Archivieren eines Kurses den Grund schreibt (services/collab_kit/group_work.py). */
const COURSE_REASON = 'course archived: '

interface Course {
  key: string
  name: string
  /** Wann der Kurs archiviert wurde: der späteste Eintrag. */
  at: string
  entries: ArchiveEntry[]
}

const entries = shallowRef<ArchiveEntry[]>([])
const loading = ref(true)
const selected = ref('')
const search = ref<string | null>('')
const busy = ref<string | null>(null)
const restoring = ref(false)
const deleting = shallowRef<ArchiveEntry | null>(null)
const deletingCourse = shallowRef<Course | null>(null)
const purging = ref(false)

const isCourseEntry = (entry: ArchiveEntry) => !!entry.reason?.startsWith(COURSE_REASON)
/** Alles, was nicht mit einem Kurs archiviert wurde, je Art. */
const kindEntries = (kind: ArchiveKind) => entries.value.filter((entry) => entry.kind === kind && !isCourseEntry(entry))

/** Die Kurse nach Archivdatum, der neueste zuerst; derselbe Kurs unter anderer Schreibweise ist einer. */
const courses = computed(() => {
  const byKey = new Map<string, Course>()
  for (const entry of entries.value.filter(isCourseEntry)) {
    const name = entry.reason!.slice(COURSE_REASON.length).trim()
    const key = sameName(name)
    const course = byKey.get(key) ?? { key, name, at: entry.archivedAt, entries: [] }
    course.entries.push(entry)
    if (entry.archivedAt > course.at) course.at = entry.archivedAt
    byKey.set(key, course)
  }
  return [...byKey.values()].sort((a, b) => b.at.localeCompare(a.at))
})
const course = computed(() => courses.value.find((each) => each.key === selected.value) ?? null)

/** Was in einem Kurs liegt, für Hinweis und Rückfrage. */
const contents = ({ entries }: Course) => {
  const count = (kind: ArchiveKind, one: string, many: string) => {
    const n = entries.filter((entry) => entry.kind === kind).length
    return `${n} ${n === 1 ? one : many}`
  }
  return `${count('room', 'room', 'rooms')}, ${count('group', 'group', 'groups')} and ${count('workpiece', 'model or task', 'models and tasks')}`
}

/** Was rechts steht: Titel, Hinweis und die Einträge dazu. */
const shown = computed(() => {
  if (course.value) {
    return {
      title: course.value.name,
      about: `Archived on ${day(course.value.at)}: ${contents(course.value)}. Restoring brings all of it back at once, each into its place.`,
      entries: course.value.entries
    }
  }
  const each = kinds.find((one) => one.kind === selected.value)
  if (!each) return null
  return { title: each.label, about: 'Archived on their own, not with a course. Restoring one brings back what hangs on it.', entries: kindEntries(each.kind) }
})
const rows = computed(() => {
  const text = (search.value ?? '').trim().toLowerCase()
  return (shown.value?.entries ?? []).filter((entry) => !text || entry.name.toLowerCase().includes(text))
})

const day = (iso: string) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })

/** Wählt den neuesten Kurs, sonst die erste Art mit Einträgen; bleibt eine Wahl gültig, bleibt sie. */
const choose = () => {
  const kind = kinds.find((each) => each.kind === selected.value)
  if (kind ? kindEntries(kind.kind).length : course.value) return
  selected.value = courses.value[0]?.key ?? kinds.find((each) => kindEntries(each.kind).length)?.kind ?? ''
}
watch(selected, () => (search.value = ''))

const load = async () => {
  try {
    entries.value = await (await loadCollabKit()).archive.list()
    choose()
  } catch (error) {
    notifyError(`The archive could not be loaded: ${collabErrorMessage(error)}`)
  } finally {
    loading.value = false
  }
}
onMounted(load)

// Die Tour der Ansicht startet beim ersten Öffnen von selbst, sobald die Einträge da sind.
const root = ref<HTMLElement>()
const onScreen = useShownInCk(root)
useTours().register({ ...groupArchiveTour, available: () => (onScreen.value && !loading.value) || 'Open the archive first.' })
autoStartTour(groupArchiveTour.id)

/** Holt einen Eintrag unter seinen alten Schlüsseln zurück; die Übersicht zeigt ihn danach wieder. */
const restore = async (entry: ArchiveEntry) => {
  busy.value = entry._id
  try {
    await (await loadCollabKit()).archive.restore(entry._id)
    notifySuccess(`${entry.name} restored.`)
    emit('changed')
    await load()
  } catch (error) {
    notifyError(`${entry.name} could not be restored: ${collabErrorMessage(error)}`)
  } finally {
    busy.value = null
  }
}

/** Holt einen ganzen Kurs zurück; was CK ablehnt, bleibt im Archiv, ein neuer Versuch holt den Rest. */
const restoreCourse = async () => {
  if (!course.value) return
  const name = course.value.name
  restoring.value = true
  try {
    const { data } = await httpClient.post<{ rooms: number; failed: string[] }>('/v1/group-work/restore', { course: name })
    if (data.failed.length) notifyError(`Not restored: ${data.failed.join(', ')}. Restore the course again to finish.`)
    else notifySuccess(`${name} restored with ${data.rooms} ${data.rooms === 1 ? 'room' : 'rooms'}.`)
    emit('changed')
    await load()
  } catch (error) {
    notifyError(`The course could not be restored: ${apiErrorMessage(error)}`)
  } finally {
    restoring.value = false
  }
}

/** Löscht alle Einträge eines Kurses; was CK ablehnt, bleibt im Archiv, ein neuer Versuch löscht den Rest. */
const removeCourse = async () => {
  const target = deletingCourse.value
  if (!target) return
  purging.value = true
  const failed: string[] = []
  let reason = ''
  try {
    const { archive } = await loadCollabKit()
    for (const entry of target.entries) {
      try {
        await archive.remove(entry._id)
      } catch (error) {
        // 404: inzwischen schon gelöscht oder wiederhergestellt.
        if ((error as CollabKitError).status === 404) continue
        failed.push(entry.name)
        reason = collabErrorMessage(error)
      }
    }
    if (failed.length) notifyError(`Not deleted: ${failed.join(', ')} (${reason}). Delete the course again to finish.`)
    else notifySuccess(`${target.name} deleted.`)
    deletingCourse.value = null
    await load()
  } catch (error) {
    notifyError(`${target.name} could not be deleted: ${collabErrorMessage(error)}`)
  } finally {
    purging.value = false
  }
}

const remove = async () => {
  const entry = deleting.value
  if (!entry) return
  busy.value = entry._id
  try {
    await (await loadCollabKit()).archive.remove(entry._id)
    notifySuccess(`${entry.name} deleted.`)
    deleting.value = null
    await load()
  } catch (error) {
    notifyError(`${entry.name} could not be deleted: ${collabErrorMessage(error)}`)
  } finally {
    busy.value = null
  }
}
</script>

<style scoped>
/* Rahmen, Kopf und Karte wie in den Collab settings. */
.shell {
  overflow: hidden;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  border-radius: 12px;
}

.shell__head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 16px;
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.12);
}

.shell__title {
  font-size: 16px;
  font-weight: 600;
}

.shell__main {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  min-height: 360px;
}

.side {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px;
  border-right: 1px solid rgba(var(--v-theme-on-surface), 0.12);
}

.side__title {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 10px 4px;
  margin-top: 8px;
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  font-weight: 500;
}

.side__name {
  flex: 1;
}

.item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  text-align: left;
  color: rgba(var(--v-theme-on-surface), 0.7);
}

/* Die Kurse stehen unter ihrer Überschrift eingerückt, auf der Höhe von deren Text. */
.item--course {
  padding-left: 36px;
}

/* Der Fokusring des Browsers nur bei Tastaturbedienung, sonst liegt er nach dem Klick um die grüne Fläche. */
.item:focus:not(:focus-visible) {
  outline: none;
}

.item:hover:not(:disabled) {
  background: rgba(var(--v-theme-on-surface), 0.05);
}

.item:disabled {
  opacity: 0.45;
}

.item--on {
  background: rgba(var(--v-theme-primary), 0.12);
  color: rgb(var(--v-theme-primary));
}

.item__name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.item__name small {
  display: block;
  font-size: 11px;
  opacity: 0.7;
}

.detail {
  padding: 16px;
}

.card {
  padding: 12px 14px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  border-radius: 8px;
}

.title {
  font-size: 15px;
  font-weight: 600;
}

.callout {
  margin: 0 0 8px;
  padding: 10px 12px;
  border: 1px solid rgb(var(--v-theme-primary));
  border-radius: 8px;
  background: rgba(var(--v-theme-on-surface), 0.04);
  font-size: 13px;
  color: rgba(var(--v-theme-on-surface), 0.7);
}

.search {
  max-width: 320px;
}

@media (max-width: 760px) {
  .shell__main {
    grid-template-columns: 1fr;
  }

  .side {
    border-right: 0;
    border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  }
}
</style>
