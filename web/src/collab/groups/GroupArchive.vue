<template>
  <!-- Das Archiv als eigene Ansicht von Group work: ersetzt die Kursliste, „Back“ führt zurück. -->
  <div class="group-archive">
    <div class="d-flex align-center flex-wrap ga-3 mb-4">
      <v-btn variant="text" prepend-icon="mdi-arrow-left" @click="emit('back')">Group work</v-btn>
      <span class="text-medium-emphasis">›</span>
      <strong>Archive</strong>
      <v-spacer />
      <v-text-field v-model="search" placeholder="Search the archive" prepend-inner-icon="mdi-magnify" density="compact" hide-details clearable class="search" />
      <v-btn-toggle v-model="kind" mandatory density="compact" variant="outlined" divided>
        <v-btn v-for="each in kinds" :key="each.value" :value="each.value" size="small">{{ each.label }}</v-btn>
      </v-btn-toggle>
    </div>
    <v-progress-linear v-if="loading" indeterminate />
    <p v-else-if="!shown.length" class="text-medium-emphasis">{{ entries.length ? 'Nothing matches.' : 'The archive is empty.' }}</p>
    <v-table v-else density="comfortable">
      <thead>
        <tr>
          <th>Type</th>
          <th>Name</th>
          <th>Archived</th>
          <th>Reason</th>
          <th />
        </tr>
      </thead>
      <tbody>
        <tr v-for="entry in shown" :key="entry._id">
          <td>
            <v-chip size="small" label>{{ kindLabel[entry.kind] }}</v-chip>
          </td>
          <td>{{ entry.name }}</td>
          <td>{{ day(entry.archivedAt) }}</td>
          <td class="text-medium-emphasis">{{ entry.reason || '–' }}</td>
          <td class="text-right text-no-wrap">
            <v-btn size="small" variant="text" :loading="busy === entry._id" :disabled="busy !== null" @click="restore(entry)">Restore</v-btn>
            <v-btn v-if="deleteOffered()" size="small" variant="text" color="error" :disabled="busy !== null" @click="deleting = entry">Delete</v-btn>
          </td>
        </tr>
      </tbody>
    </v-table>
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
</template>

<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { notifyError, notifySuccess } from '@/composables/useNotifications'
import { collabErrorMessage, loadCollabKit } from '@/collab/kit/collabKit'
import type { ArchiveEntry, ArchiveKind } from '@/collab/kit/collabKitV1'
import { deleteOffered } from '@/collab/settings/collabSettings'

/** `back`: zurück zur Kursliste; `changed`: etwas ist wieder da, die Übersicht und <ck-management> laden neu. */
const emit = defineEmits<{ back: []; changed: [] }>()

const kinds: { value: ArchiveKind | 'all'; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'room', label: 'Room' },
  { value: 'group', label: 'Group' },
  { value: 'workpiece', label: 'Workpiece' }
]
const kindLabel: Record<ArchiveKind, string> = { room: 'Room', group: 'Group', workpiece: 'Workpiece' }

const entries = shallowRef<ArchiveEntry[]>([])
const loading = ref(true)
const search = ref<string | null>('')
const kind = ref<ArchiveKind | 'all'>('all')
const busy = ref<string | null>(null)
const deleting = shallowRef<ArchiveEntry | null>(null)

const shown = computed(() => {
  const text = (search.value ?? '').trim().toLowerCase()
  return entries.value.filter((entry) => (kind.value === 'all' || entry.kind === kind.value) && (!text || entry.name.toLowerCase().includes(text)))
})

const day = (iso: string) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })

const load = async () => {
  loading.value = true
  try {
    entries.value = await (await loadCollabKit()).archive.list()
  } catch (error) {
    notifyError(`The archive could not be loaded: ${collabErrorMessage(error)}`)
  } finally {
    loading.value = false
  }
}
onMounted(load)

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
.search {
  max-width: 280px;
}
</style>
