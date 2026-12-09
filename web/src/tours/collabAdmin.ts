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

/** Sucht in allen Shadow-Roots unterhalb von `root` das erste Element zum Selektor; nur so erreicht man die Teile von <ck-management>. */
const deep = (root: ParentNode | null | undefined, selector: string): Element | null => {
  if (!root) return null
  const hit = root.querySelector(selector)
  if (hit) return hit
  for (const node of root.querySelectorAll('*')) {
    const found = node.shadowRoot && deep(node.shadowRoot, selector)
    if (found) return found
  }
  return null
}
const roomDetail = () => document.querySelector('ck-management')?.shadowRoot?.querySelector('ck-room-detail') ?? null
const inRoom = (selector: string) => () => deep(roomDetail()?.shadowRoot, selector)
const inCard = (selector: string) => () => deep(inRoom('ck-access-card')()?.shadowRoot, selector)

/** Ob die Detailseite eines Raums mit Gruppenzugriff offen ist; die Tour braucht manage dort, sonst fehlen ihre Ziele. */
export const roomPageReady = () => {
  const room = roomDetail() as (Element & { manages?: boolean; grants?: unknown }) | null
  return !!room?.manages && room.grants !== undefined
}

/** Rundgang auf der Detailseite eines Raums in <ck-management>; die Ziele liegen im Shadow-DOM und kommen als Funktionen. */
export const collabRoomTour: TourDefinition = {
  id: 'collab-room',
  number: 2,
  title: 'A room',
  description: 'Workpieces, groups and what each group may do.',
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  available: () => roomPageReady() || 'Open a room you manage first.',
  steps: [
    { id: 'workpieces', element: inRoom('ck-fold, .empty'), title: 'What lies in this room', description: 'The workpieces of the room. A click on a name or <b>Open</b> opens it; the cross takes it out of the room again.', side: 'bottom' },
    { id: 'create', element: inRoom('button.link'), title: 'Create a workpiece', description: 'Adds a new class diagram to this room.', side: 'top' },
    { id: 'access', element: inRoom('.section'), title: 'Which group may do what', description: 'Every group with access has a card. <b>Rights explained</b> says what each right means.', side: 'bottom' },
    { id: 'rights', element: inCard('.chips'), title: 'Six rights', description: 'Switch a right on or off with a click: See, Comment, Edit, Plan, Decide and Manage. The count shows how many are on.', side: 'bottom' },
    { id: 'shown', element: inCard('.shown'), title: 'How the members appear', description: 'With their names, or as pseudonyms. The sentence below the switches sums up what the group may do here.', side: 'top' },
    { id: 'give', element: () => inRoom('form.form')() ?? inRoom('.section')(), title: 'Give another group access', description: 'Pick a group and click <b>Give access</b>. New access starts with “See”; switch on more rights afterwards. The form shows while a group has no access yet.', side: 'top' }
  ]
}

/** Der offene Reiter von <ck-management> (Beschriftung) und was er gerade zeigt; das Element meldet keinen Wechsel, also wird gelesen. */
export const readCollabState = () => {
  const shadow = document.querySelector('ck-management')?.shadowRoot
  return {
    tab: shadow?.querySelector('[role="tab"][aria-selected="true"]')?.textContent?.trim() ?? '',
    table: !!deep(shadow, 'ck-table'),
    room: roomPageReady()
  }
}

/** Touren je Reiter in der Reihenfolge der Nummern; die erste ist die, auf die der Hinweis zeigt. */
export const collabTabTours: Record<string, string[]> = {
  Rooms: ['collab-rooms', 'collab-room'],
  Groups: ['collab-groups'],
  Workpieces: ['collab-workpieces'],
  Archive: ['collab-archive'],
  'Group work': ['group-work-overview', 'group-work-import'],
  'Collab settings': ['collab-settings']
}

const inManagement = (selector: string) => () => deep(document.querySelector('ck-management')?.shadowRoot, selector)
const inTable = (selector: string) => () => deep(inManagement('ck-table')()?.shadowRoot, selector)

/** Rundgang durch einen Reiter mit Tabelle (Rooms, Groups, Workpieces, Archive); alle gleich aufgebaut. */
const tableTour = (tab: string, id: string, what: string, create: string | null, open: string): TourDefinition => ({
  id,
  number: 1,
  title: 'Overview',
  description: `What the ${tab} tab shows.`,
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  available: () => readCollabState().table || `Open the ${tab} tab and go back to its list.`,
  steps: [
    { id: 'list', element: inManagement('ck-table'), title: tab, description: what, side: 'top' },
    { id: 'search', element: inTable('input.search'), title: 'Find an entry', description: 'Type to narrow the list.', side: 'bottom' },
    { id: 'columns', element: inTable('thead'), title: 'Sort and filter', description: 'Click a heading to sort. A funnel filters by that column.', side: 'bottom' },
    ...(create ? [{ id: 'create', element: () => inManagement('.create')() ?? inManagement('ck-table')(), title: 'Create', description: create, side: 'bottom' as const }] : []),
    { id: 'open', element: inTable('tr.entry'), title: 'Open an entry', description: open, side: 'top' }
  ]
})

export const collabRoomsTour = tableTour('Rooms', 'collab-rooms', 'A room holds workpieces and says which group may do what there.', 'Create room adds an empty room. Only people who may create rooms see this.', 'Opens the page of the room. The <b>A room</b> tour explains that page.')
export const collabGroupsTour = tableTour('Groups', 'collab-groups', 'A group is a set of people. Groups get access to rooms.', 'Create group adds an empty group. Only people who may create groups see this.', 'Opens the page of the group with its members and the rooms it has access to.')
export const collabWorkpiecesTour = tableTour('Workpieces', 'collab-workpieces', 'Every workpiece of the rooms you may see, such as models and tasks.', 'Create workpiece adds one to a room you choose.', 'Shows the workpiece and the rooms it lies in.')
export const collabArchiveTour = tableTour('Archive', 'collab-archive', 'Rooms, groups and workpieces that were archived.', null, 'Opens the entry. There it can be restored, and deleted for good if that is switched on.')
