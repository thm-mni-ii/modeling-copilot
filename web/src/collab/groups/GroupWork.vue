<template>
  <div ref="root" class="group-work">
    <!-- Das Archiv ersetzt die Kursliste; die bleibt eingehängt, damit Suche und aufgeklappte Kurse beim Zurück erhalten sind. -->
    <GroupArchive v-if="archive" @back="archive = false" @changed="created" />
    <div v-show="!archive">
      <div class="d-flex align-center flex-wrap ga-3 mb-4">
        <v-text-field v-model="search" data-tour="group-work-search" placeholder="Search rooms, people or models" prepend-inner-icon="mdi-magnify" density="compact" hide-details clearable class="search" />
        <v-btn icon="mdi-information-outline" data-tour="group-work-info" size="small" :variant="info ? 'tonal' : 'text'" :color="info ? 'primary' : undefined" aria-label="About group work" :aria-expanded="info" @click="info = !info" />
        <v-spacer />
        <v-btn v-if="canArchive && archiveOffered()" variant="text" prepend-icon="mdi-archive-outline" @click="archive = true">Archive</v-btn>
        <!-- The dot of the import tour sits on the button it explains; ViewCollab leaves it out of the row at the top. -->
        <span class="import-button">
          <TourBeacon :tour-id="groupWorkImportTour.id" class="tour-corner" />
          <v-btn color="primary" data-tour="group-work-import-button" :variant="importing ? 'tonal' : 'flat'" :prepend-icon="importing ? 'mdi-close' : 'mdi-file-upload-outline'" @click="importing = !importing">{{ importing ? 'Close import' : 'Import CSV' }}</v-btn>
        </span>
      </div>
      <!-- What to know about groups, rooms and the import; opens and closes like the info of collab-kit at the top right. -->
      <v-expand-transition>
        <v-sheet v-show="info" border rounded="lg" class="info pa-4 mb-6">
          <div class="info__grid">
            <div>
              <h4>Groups and rooms</h4>
              <p>Each group in the CSV becomes a group with its members and a room of the same name for its models. The group may see, comment on and edit everything in its room.</p>
              <h4>Course name</h4>
              <p>Always enter one, such as "DBS WS 26". The same course and group name mean the same group. A new semester gets a new course name, and with it new groups.</p>
              <h4>Importing again</h4>
              <p>You can load the same or an updated CSV as often as you like. Only what's missing is added: new people and models for new tasks. Nobody is removed, and existing models stay as they are.</p>
              <h4>Adding a group later</h4>
              <p>"Add group" in the header of a course creates one more group there, with its room, optionally with people and a task. A name that exists already adds to that group instead.</p>
              <h4>Adding tasks and people</h4>
              <p>The "+" in a row adds to that group, the bar above the table to all groups you ticked; also long after the import. A task can be any one with a release, each group gets its own model, groups that already have it are skipped. People are added by login name or email.</p>
            </div>
            <div>
              <h4>The CSV</h4>
              <p>The participant list exported from Moodle with the columns "Anmeldename" (or "E-Mail-Adresse") and "Gruppen", and optionally "Fallstudie". A case study number is matched to the task whose name starts with it, such as F1; any other task can be chosen instead.</p>
              <h4>Changing before applying</h4>
              <p>Change tasks and people in the preview. Download the corrected CSV to keep the changes for the next import.</p>
              <h4>People not in the Feedbacksystem</h4>
              <p>Anyone who has never signed in to the Feedbacksystem can't be added yet. Ask them to sign in once, then import the CSV again.</p>
              <h4>Dashed names</h4>
              <p>The person hasn't opened the Modeling Copilot yet. Until then, their name comes from the CSV.</p>
              <h4>Removing</h4>
              <p>The import never removes anyone. Hover over a person and click × to take them out of the group; what they did stays. A model's archive icon puts it into the archive with its task; you restore it from the Archive.</p>
            </div>
          </div>
        </v-sheet>
      </v-expand-transition>
      <!-- The import stays open as long as it is needed; its rooms show right below it afterwards. -->
      <v-expand-transition>
        <v-sheet v-show="importing" border rounded="lg" class="pa-4 mb-6"><GroupWorkImport :courses="overview?.courses ?? []" @created="created" /></v-sheet>
      </v-expand-transition>
      <!-- Umschließt die Übersicht, damit die Tour sie als Ganzes zeigt; GroupModels hat mehrere Wurzeln. -->
      <div data-tour="group-work-rooms"><GroupModels ref="overview" imported :search="search ?? ''" @archived="emit('created')" @changed="emit('created')" /></div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, shallowRef } from 'vue'
import GroupArchive from './GroupArchive.vue'
import GroupModels from './GroupModels.vue'
import GroupWorkImport from './GroupWorkImport.vue'
import TourBeacon from '@/components/tours/TourBeacon.vue'
import { archiveOffered } from '@/collab/settings/collabSettings'
import { useTours } from '@/composables/useTours'
import { useShownInCk } from '@/composables/useShareTours'
import { groupWorkGroupsTour, groupWorkImportTour, groupWorkOverviewTour } from '@/tours/collabAdmin'

/** `canArchive`: das Archiv zeigt nur, wer überall verwalten darf (wie vorher der Archiv-Reiter von collab-kit). */
defineProps<{ canArchive?: boolean }>()
/** Reports that rooms were created or archived, so <ck-management> reloads too. */
const emit = defineEmits<{ created: [] }>()

const search = ref<string | null>('')
const importing = ref(false)
const info = ref(false)
const archive = ref(false)
const overview = shallowRef<InstanceType<typeof GroupModels>>()

const root = ref<HTMLElement>()
const shown = useShownInCk(root)

// Touren des Reiters; Hinweis, Punkt und Liste zeigt ViewCollab. Der Import öffnet vorher das Formular.
const visible = () => shown.value || 'Open the Group work tab.'
const { register } = useTours()
register({ ...groupWorkOverviewTour, available: visible })
register({ ...groupWorkImportTour, available: visible, prepare: () => void (importing.value = true) })
// Needs a course with a name in the overview, otherwise its targets are missing.
register({ ...groupWorkGroupsTour, available: () => (shown.value ? !!root.value?.querySelector('[data-tour="group-work-row"]') || 'Available once a course is imported.' : visible()) })

const created = () => {
  void overview.value?.reload()
  emit('created')
}
</script>

<style scoped>
.import-button {
  position: relative;
}
/* Inside the right edge and with room above: the tab sits in a scrolling box of collab-kit, which cuts off what sticks out of it. */
.group-work {
  padding-top: 10px;
}
.tour-corner {
  position: absolute;
  top: -6px;
  right: 6px;
}
.search {
  max-width: 320px;
}

.info {
  font-size: 13px;
  line-height: 1.55;
}

.info__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 4px 28px;
}

.info h4 {
  margin: 10px 0 2px;
  font-size: 13px;
  font-weight: 600;
}

.info__grid > div > h4:first-child {
  margin-top: 0;
}

.info p {
  margin: 0;
  color: rgba(var(--v-theme-on-surface), 0.7);
}
</style>
