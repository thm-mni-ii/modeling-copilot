import type { TourDefinition, TourOptions } from './types'

const target = (name: string) => `[data-tour="${name}"]`
// Nur anschauen: das hervorgehobene Element ist gesperrt, ein Klick neben das Popover beendet die Tour nicht.
const lookAround: TourOptions = { disableActiveInteraction: true, showProgress: true, overlayClickBehavior: 'none', overlayOpacity: 0.55 }

/**
 * Tour- und Schritt-IDs müssen zum Tour-Register der API passen (services/tours.py).
 * Beide Touren öffnen sich einmal von selbst; für eine erneute Anzeige dort die Version erhöhen.
 */

/** Rundgang im Editor eines Gruppenmodells. */
export const groupRoomTour: TourDefinition = {
  id: 'group-room',
  number: 1,
  title: 'Working in a group room',
  description: 'What a group model is and who sees what.',
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  steps: [
    { id: 'mode', element: target('share-mode'), title: 'A group model', description: 'This model belongs to the room of your group. Everyone in the group sees changes live.', side: 'bottom' },
    { id: 'rights', element: target('share-mode-edit'), title: 'Everyone may edit', description: 'In a group room all members may see and edit everything, at the same time.', side: 'bottom' },
    { id: 'authors', element: target('share-mode-authors'), title: 'Who did what', description: 'Shows who added and last edited each element. Only you see this view, and it stays on in this browser.', side: 'bottom' },
    { id: 'room', element: target('group-room-name'), title: 'Your room', description: 'The room of your group. All its models are under <b>My Models</b> → <b>Group Models</b>.', side: 'left' },
    { id: 'people', element: target('share-people'), title: 'People', description: 'Who of your group is in the model right now.', side: 'left' },
    { id: 'log', element: target('share-log'), title: 'Event log', description: 'What happened in this model recently.', side: 'left' }
  ]
}

/** Rundgang in My Models → Group Models, sobald es einen Raum gibt. */
export const groupModelsTour: TourDefinition = {
  id: 'group-models',
  number: 2,
  title: 'Your group models',
  description: 'Where the models of your groups are.',
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  steps: [
    { id: 'room', element: target('group-models-room'), title: 'Your group room', description: 'Each card is the room of one of your groups, with its members.', side: 'bottom' },
    { id: 'models', element: target('group-models-table'), title: 'The models of the room', description: 'One model per task. <b>Working now</b> shows who has it open at the moment.', side: 'top' },
    { id: 'open', element: target('group-models-open'), title: 'Open a model', description: 'Click <b>Open</b> to work on it together with your group.', side: 'left' }
  ]
}

/** Alle Touren zu Gruppen, z. B. für die Tour-Liste im Collab-Tab. */
export const groupTourIds = [groupRoomTour.id, groupModelsTour.id]
