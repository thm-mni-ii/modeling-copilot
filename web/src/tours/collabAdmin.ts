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
    { id: 'info', element: target('group-work-info'), title: 'The rules in short', description: 'Groups and rooms, course names, importing again and people who are not in the Feedbacksystem yet.', side: 'bottom' },
    { id: 'import', element: target('group-work-import-button'), title: 'Import a participant list', description: 'The CSV from Moodle gives each group a room of the same name, with a model for each of its tasks.', side: 'left' },
    { id: 'rooms', element: target('group-work-rooms'), title: 'The imported rooms', description: 'One table per course with its rooms, tasks and members. Dashed names have not opened the Modeling Copilot yet.', side: 'top' }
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
    { id: 'file', element: target('group-work-file'), title: 'The participant list', description: 'Drop the CSV exported from Moodle here, with the columns "Anmeldename", "Gruppen" and "Fallstudie".', side: 'bottom' },
    { id: 'example', element: target('group-work-example'), title: 'What the file looks like', description: '<b>CSV format</b> explains the columns and rules and shows an example file.', side: 'bottom' },
    { id: 'after', title: 'After loading the file', description: 'You match each case study to a task and its release, check the groups and click <b>Apply</b>. Importing again only adds what is missing and never removes anyone.' }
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
