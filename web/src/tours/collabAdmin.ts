import type { TourDefinition, TourOptions } from './types'

const target = (name: string) => `[data-tour="${name}"]`
// Nur anschauen: das hervorgehobene Element ist gesperrt, ein Klick neben das Popover beendet die Tour nicht.
const lookAround: TourOptions = { disableActiveInteraction: true, showProgress: true, overlayClickBehavior: 'none', overlayOpacity: 0.55 }

/**
 * Touren der Reiter des Copilots in /collab. Tour- und Schritt-IDs müssen zum Tour-Register der API passen (services/tours.py).
 * Die Rundgänge öffnen sich einmal von selbst; für eine erneute Anzeige dort die Version erhöhen.
 */

/** Rundgang im Reiter „Group work“. */
export const groupWorkOverviewTour: TourDefinition = {
  id: 'group-work-overview',
  number: 1,
  title: 'Overview',
  description: 'What this tab shows and where to start.',
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  steps: [
    { id: 'search', element: target('group-work-search'), title: 'Find a room', description: 'Search rooms, people or models of all imported courses.', side: 'bottom' },
    { id: 'info', element: target('group-work-info'), title: 'The rules in short', description: 'Groups and rooms, course names, importing again, adding by hand, renaming and people who are not in the Feedbacksystem yet.', side: 'bottom' },
    { id: 'new', element: target('group-work-new'), title: 'A course by hand', description: 'Opens a bar for the name of a new course, without a CSV. It stays a draft until you add its first group.', side: 'bottom' },
    { id: 'select', element: target('group-work-select'), title: 'Several groups at once', description: '<b>Select</b> shows a box in front of each group and course, in all courses at once. Tick some; a bar at the top then adds a task or people to all of them. <b>Done</b> hides the boxes again.', side: 'bottom' },
    { id: 'import', element: target('group-work-import-button'), title: 'Import a participant list', description: 'The CSV from Moodle gives each group a room of the same name, with a model for each of its case studies, if the CSV has them.', side: 'left' },
    // Ohne Archiv (ausgeschaltet oder ohne „manage everywhere“) gibt es den Knopf nicht; dann zeigt der Schritt den Import.
    { id: 'archive', element: () => document.querySelector(target('group-work-archive')) ?? document.querySelector(target('group-work-import-button')), title: 'Archive', description: 'Finished courses and removed models go to the archive. Open it to bring them back. It shows only where the archive is on and you may manage everywhere.', side: 'bottom' },
    { id: 'rooms', element: target('group-work-rooms'), title: 'The courses', description: 'One box per course, the latest import first. Only that one is open; the arrow opens and folds the others. Dashed names have not opened the Modeling Copilot yet. The tour <b>Groups after the import</b> shows what you can change there.', side: 'top' }
  ]
}

/** Der Import bis zur Datei; Zuordnung, Prüfung und „Apply“ erscheinen erst mit einer Datei und werden nur beschrieben. */
export const groupWorkImportTour: TourDefinition = {
  id: 'group-work-import',
  number: 2,
  title: 'Import a participant list',
  description: 'Course, CSV and what comes after loading it.',
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  steps: [
    { id: 'course', element: target('group-work-course'), title: 'The course', description: 'Enter the course, such as "DBS WS 26", or click one used before. The same course and group name always mean the same room.', side: 'bottom' },
    { id: 'file', element: target('group-work-file'), title: 'The participant list', description: 'Drop the CSV exported from Moodle here, with the columns "Anmeldename" (or "E-Mail-Adresse") and "Gruppen". "Fallstudie" is optional.', side: 'bottom' },
    { id: 'example', element: target('group-work-example'), title: 'What the file looks like', description: '<b>CSV format</b> explains the columns and rules and shows an example file.', side: 'bottom' },
    { id: 'after', title: 'After loading the file', description: 'The chips on top sum up the file. You match each case study, if there are any, to a task, look at <b>To clarify</b>, fix groups in the table if needed and click <b>Apply</b>.' }
  ]
}

/** Was sich nach dem Import an den Gruppen ändern lässt; zeigt den ersten offenen Kurs mit Namen und seine erste Zeile (GroupModels.vue). */
export const groupWorkGroupsTour: TourDefinition = {
  id: 'group-work-groups',
  number: 3,
  title: 'Groups after the import',
  description: 'Add groups, tasks and people, rename them and remove them again.',
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  steps: [
    { id: 'course', element: target('group-work-course-box'), title: 'A course', description: 'Its groups and the last import. <b>Add group</b> works on the whole course, and so does <b>Archive course</b>, where the archive is on: it takes all its rooms, groups and models into the archive at once.', side: 'bottom' },
    { id: 'rename', element: target('group-work-rename'), title: 'Rename', description: 'The pencil next to a name, shown when you hover it, renames the course; every group name has one too. Enter saves, Escape cancels. A name that is taken is refused.', side: 'bottom' },
    { id: 'newgroup', element: target('group-work-add-group'), title: 'Add a group', description: 'Opens a bar for the name of a new group in this course; it gets its own room. Add people and tasks afterwards with the plus in its row.', side: 'bottom' },
    { id: 'task', element: target('group-work-add-task'), title: 'A task for one group', description: 'Opens a bar below the row for the task and its release, also long after the import. The group gets its own model; a group that has the task already is skipped.', side: 'bottom' },
    { id: 'member', element: target('group-work-add-member'), title: 'A person for one group', description: 'Opens a bar below the row for login names or emails, several separated by commas. Only people who have signed in to the Feedbacksystem once can be added.', side: 'left' },
    { id: 'remove', element: target('group-work-row'), title: 'Remove again', description: 'Hover a name for <b>×</b>: the person leaves the group, their work stays. Hover a model for the archive icon: it goes to the Archive with its task.', side: 'top' }
  ]
}

/** Rundgang in der Archiv-Ansicht von Group work (GroupArchive.vue); was gerade fehlt, ersetzt das umgebende Element. */
export const groupArchiveTour: TourDefinition = {
  id: 'group-work-archive',
  number: 4,
  title: 'Archive',
  description: 'What is in the archive and how to bring it back.',
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  steps: [
    { id: 'kinds', element: target('group-archive-list'), title: 'What was archived', description: '<b>Rooms</b>, <b>Groups</b> and <b>Workpieces</b> hold what was archived on its own.', side: 'right' },
    { id: 'courses', element: () => document.querySelector(target('group-archive-courses')) ?? document.querySelector(target('group-archive-list')), title: 'Archived courses', description: 'A course that was archived as a whole stands here, the latest first.', side: 'right' },
    { id: 'course', element: () => document.querySelector(target('group-archive-restore-course')) ?? document.querySelector(target('group-archive-detail')), title: 'Restore a course', description: 'With a course chosen, <b>Restore course</b> brings back its rooms, groups and models at once.', side: 'bottom' },
    { id: 'entries', element: target('group-archive-detail'), title: 'Single entries', description: '<b>Restore</b> brings back one entry. <b>Delete</b> removes it for good; it shows only where this is switched on.', side: 'top' },
    { id: 'back', element: target('group-archive-back'), title: 'Back to the courses', description: 'What you restored shows there again.', side: 'left' }
  ]
}

/** Rundgang im Reiter „Collab settings“; `prepare` stellt Reiter „Sharing“ und Filter „All“ ein, dort gibt es jedes Ziel. */
export const collabSettingsTour: TourDefinition = {
  id: 'collab-settings',
  number: 1,
  title: 'Overview',
  description: 'How the collab settings are organized and saved.',
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  steps: [
    { id: 'about', element: target('collab-settings-about'), title: 'For every share and group room', description: 'These settings apply to all shared models and group rooms. A saved change reaches everyone connected at once.', side: 'bottom' },
    { id: 'tabs', element: target('collab-settings-tabs'), title: 'Four areas', description: 'Sharing, People, Activity and hints, and Archive. A dot on a tab shows unsaved changes there.', side: 'bottom' },
    { id: 'card', element: target('collab-settings-card'), title: 'One card per area', description: 'The blue note says what the area does. Previews and diagrams show the effect of the values.', side: 'top' },
    { id: 'advanced', element: target('collab-settings-advanced'), title: 'Advanced settings', description: 'Technical values, folded away. Changed ones are counted next to the button.', side: 'top' },
    { id: 'reset', element: target('collab-settings-reset'), title: 'Reset to defaults', description: 'Puts all values of this area back to the defaults, <b>at once</b> and for everyone.', side: 'top' },
    { id: 'filter', element: target('collab-settings-filter'), title: 'All or changed', description: '<b>Changed</b> lists the values of all areas that differ from the default or are not saved yet.', side: 'bottom' },
    { id: 'save', element: target('collab-settings-save'), title: 'Save to take effect', description: 'Changes count only after <b>Save all</b>. <b>Discard</b> drops them; the chip counts what is not saved yet.', side: 'bottom' }
  ]
}

/** Der offene Reiter von <ck-management> (Beschriftung) und was er gerade zeigt; das Element meldet keinen Wechsel, also wird gelesen. */
export const readCollabState = () => ({ tab: document.querySelector('ck-management')?.shadowRoot?.querySelector('[role="tab"][aria-selected="true"]')?.textContent?.trim() ?? '' })

/** Touren je Reiter in der Reihenfolge der Nummern; die erste ist die, auf die der Hinweis zeigt. */
export const collabTabTours: Record<string, string[]> = {
  'Group work': ['group-work-overview', 'group-work-import', 'group-work-groups', 'group-work-archive'],
  'Collab settings': ['collab-settings']
}

/** Touren, deren Punkt an ihrem Ziel sitzt und nicht in der Zeile neben dem „i“. */
export const beaconAtTarget = ['group-work-overview', 'group-work-import', 'group-work-groups', 'group-work-archive']
