import { COMMENTS_ENABLED, shareDialog } from '@/collab/sharing/shareModel'
import type { TourDefinition, TourOptions } from './types'

const target = (name: string) => `[data-tour="${name}"]`
// Nur anschauen: das hervorgehobene Element ist gesperrt, ein Klick neben das Popover beendet die Tour nicht.
const lookAround: TourOptions = { disableActiveInteraction: true, showProgress: true, overlayClickBehavior: 'none', overlayOpacity: 0.55 }
// Liste der ModeBar-Symbole mit denselben MDI-Icons wie in ModeBar.vue; bei zwei Icons zuerst „an“, dann „aus“.
const iconList = (rows: [string[], string][]) => '<ul style="list-style: none; padding: 0; margin: 6px 0 0">' + rows.map(([icons, text]) => `<li>${icons.map((icon) => `<i class="mdi ${icon}"></i>`).join(' ')} ${text}</li>`).join('') + '</ul>'

/**
 * Tour- und Schritt-IDs müssen zum Tour-Register der API passen (services/tours.py).
 * Der Rundgang öffnet sich von selbst, bis er geschlossen oder beendet wurde; für eine erneute Anzeige dort die Version erhöhen.
 */
export const shareOverviewTour: TourDefinition = {
  id: 'share-overview',
  number: 1,
  title: 'Overview',
  description: 'Where sharing lives and how to start it.',
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  steps: [
    { id: 'collab-tab', element: target('sidebar-tab-sync'), title: 'Working together', description: 'The <b>Collab</b> tab is where you share this model and see who is working on it.', side: 'left' },
    { id: 'status', element: target('share-status'), title: 'Sharing status', description: '<b>not shared</b> means only you work on this model. While you share, it says <b>live</b>.', side: 'left' },
    { id: 'share', element: target('share-button'), title: 'Share your model', description: 'Click <b>Share</b> to invite others through a link or a four-character code.', side: 'left' },
    { id: 'tours', element: target('share-tours'), title: 'Want more?', description: 'All sharing tours are <b>here</b>, for example sharing your model step by step.', side: 'left' }
  ]
}

/**
 * Selbst teilen bis zum Klick auf „Share“. Danach baut sich der Editor für das Raum-Modell neu auf;
 * useShareTours zählt die Tour dann als abgeschlossen. Den Link erklärt die Tour während des Teilens.
 */
export const shareStartTour: TourDefinition = {
  id: 'share-start',
  number: 2,
  title: 'Share your model',
  description: 'Share it yourself: what visitors may do and see.',
  locale: 'en',
  // Selbermachen: die ganze Seite bleibt bedienbar, Tasten gehören der Seite.
  options: { allowPageInteraction: true, disableActiveInteraction: false, allowKeyboardControl: false, overlayClickBehavior: 'none', overlayOpacity: 0.3, focus: 'none', showProgress: true, waitForRemovedElement: 600 },
  keepPendingOnLeave: true,
  steps: [
    { id: 'open', element: target('share-button'), title: 'Start sharing', description: 'Click <b>Share</b>.', side: 'left', buttons: ['next', 'close'], done: () => shareDialog.value === 'ask', auto: true },
    { id: 'visitors', element: target('share-visitors'), title: 'What visitors may do', description: 'Turn on what you want to allow, for example <b>May edit</b> to change the model together. You can change this later while sharing.', side: 'right', buttons: ['next', 'close'] },
    { id: 'history', element: target('share-history'), title: 'How much history', description: 'Choose what visitors see of the past: only the <b>current state</b>, the <b>versions</b> or <b>every change</b>.', side: 'right', buttons: ['next', 'close'] },
    { id: 'share', element: target('share-confirm'), title: 'Share it', description: 'Click <b>Share</b>. Then you get the link and a four-character code to give to others.', side: 'top', buttons: ['close'] }
  ]
}

/** Rundgang während des Teilens, nur für den Host. Öffnet sich einmal von selbst, wenn der Link-Dialog geschlossen wird. */
export const shareHostTour: TourDefinition = {
  id: 'share-host',
  number: 3,
  title: 'While you share',
  description: 'The sharing bar, the link, settings and how to quit.',
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  steps: [
    { id: 'mode', element: target('share-mode'), title: 'Your model is live', description: 'This bar shows everyone that the model is shared. While you present, it says <b>Presenting</b>.', side: 'bottom' },
    {
      id: 'mode-buttons',
      element: target('share-mode-bar'),
      title: 'Quick switches',
      description:
        'Switch what visitors may do with one click:' +
        iconList([
          [['mdi-pencil', 'mdi-pencil-off'], '<b>Editing</b>: visitors may change the model'],
          ...(COMMENTS_ENABLED ? ([[['mdi-comment-outline', 'mdi-comment-off-outline'], '<b>Comments</b>: visitors may comment']] as [string[], string][]) : []),
          [['mdi-incognito', 'mdi-account-outline'], '<b>Anonymous</b>: visitors see pseudonyms instead of names'],
          [['mdi-cursor-default-outline'], '<b>Presenting</b>: others only see your cursor'],
          [['mdi-logout'], '<b>Quit sharing</b>']
        ]),
      side: 'bottom'
    },
    // Ohne Code (die Freigabe hat keinen) zeigt der Schritt den Link.
    { id: 'code', element: () => document.querySelector(target('share-code')) ?? document.querySelector(target('share-link')), title: 'The code', description: 'Visitors without the link type this code under <b>My Models</b>, <b>Join Model</b>, or on the start page. Read it out or show it on screen; click the card to copy it.', side: 'left' },
    { id: 'link', element: target('share-link'), title: 'The link again', description: 'Copy the link here whenever you want to invite more people.', side: 'left' },
    { id: 'settings', element: target('share-settings'), title: 'Settings', description: 'The same switches as in the bar, plus <b>New visitors</b>: turn it off, and nobody else can join.', side: 'left' },
    { id: 'people', element: target('share-people'), title: 'People', description: 'Who is in the model right now.', side: 'left' },
    { id: 'log', element: target('share-log'), title: 'Event log', description: 'What happened while sharing, for example who joined or left.', side: 'left' },
    { id: 'quit', element: target('share-quit'), title: 'Quit sharing', description: 'When you are done, click <b>Quit sharing</b>. You decide whether the result becomes a <b>new version</b> of your model, a <b>new model</b>, or is not saved.', side: 'left' }
  ]
}

/** Rundgang für Besucher eines geteilten Modells. Öffnet sich einmal von selbst nach dem Beitreten. */
export const shareVisitTour: TourDefinition = {
  id: 'share-visit',
  number: 5,
  title: 'Visiting a shared model',
  description: 'What you may do and how to leave.',
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  steps: [
    { id: 'mode', element: target('share-mode'), title: 'You joined a shared model', description: 'This bar shows that you work in a model someone else shares with you.', side: 'bottom' },
    {
      id: 'rights',
      element: target('share-mode-bar'),
      title: 'What you may do',
      description:
        'The icons show what the host allows you. They change as soon as the host changes them.' +
        iconList([[['mdi-pencil'], 'You can <b>edit</b>'], ...(COMMENTS_ENABLED ? ([[['mdi-comment-outline'], 'You can <b>comment</b>']] as [string[], string][]) : []), [['mdi-incognito'], 'You appear <b>anonymous</b>'], [['mdi-eye-outline'], 'You can only <b>view</b>'], [['mdi-logout'], '<b>Leave sharing</b>']]),
      side: 'bottom'
    },
    { id: 'people', element: target('share-people'), title: 'People', description: 'Who is in the model right now.', side: 'left' },
    { id: 'leave', element: target('share-leave'), title: 'Leave sharing', description: 'When you are done, click <b>Leave sharing</b>. You can keep the current state as a model of your own.', side: 'left' }
  ]
}

/** Erklärt dem Host den Präsentiermodus. Öffnet sich einmal von selbst, wenn er zum ersten Mal präsentiert. */
export const sharePresentTour: TourDefinition = {
  id: 'share-present',
  number: 4,
  title: 'Presenting',
  description: 'What changes for everyone while you present.',
  locale: 'en',
  options: lookAround,
  keepPendingOnLeave: true,
  steps: [
    { id: 'presenting', element: target('share-mode'), title: 'You are presenting', description: 'Everyone now only sees <b>your</b> cursor and selection. Those of the others are hidden, also for you. Your own selection is framed as the others see it.', side: 'bottom' },
    { id: 'rights', element: target('share-mode-edit'), title: 'Rights stay the same', description: 'Presenting does not change what visitors may do. With <b>Editing</b> on, they can still change the model. To only show, turn Editing off as well.', side: 'bottom' },
    { id: 'stop', element: target('share-mode-present'), title: 'Stop presenting', description: 'Click here again to stop. Then everyone sees all cursors again.', side: 'bottom' }
  ]
}
