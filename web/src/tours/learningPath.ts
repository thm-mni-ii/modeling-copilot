import type { HelpRequest, HelpTourAnswer } from '@/services/learningPaths'
import type { TourDefinition } from './types'

// Schritt-IDs müssen zum Tour-Register der API passen (services/tours.py).
export const learningPathTour: TourDefinition = {
  id: 'help-feedback',
  theme: 'journey',
  title: 'So bekommst du Feedback',
  description: 'Eine geführte Hilfeanfrage mit Modellprüfung.',
  // Die Lernenden bedienen die Seite selbst; die Tour folgt ihrem Zustand und wird nicht per Tastatur oder Overlay gesteuert.
  options: { allowPageInteraction: true, disableActiveInteraction: false, allowKeyboardControl: false, overlayClickBehavior: 'none', showProgress: false },
  steps: [
    {
      id: 'intro', element: '[data-help-feedback-legend]', title: 'Feedback zu deinem Modell', side: 'left', buttons: ['next', 'close'],
      // driver.js renders the description as HTML.
      description: '<ul>'
        + '<li><strong>Prüfung:</strong> Stand deines ganzen Modells, mit Markierungen direkt im Modell.</li>'
        + '<li><strong>Erklärung:</strong> erklärt den Stand an deiner markierten Problemstelle.</li>'
        + '<li><strong>Nächster Schritt:</strong> Hinweis, wie du weiterarbeiten kannst.</li>'
        + '<li><strong>Beispiel:</strong> Strukturbeispiel zu deiner Problemstelle.</li>'
        + '<li><strong>Lösung:</strong> das passende Element der Musterlösung.</li>'
        + '</ul>Unter den Symbolen steht, wie oft du die Hilfe genutzt hast und wie oft du sie nutzen darfst (∞ = unbegrenzt).'
    },
    { id: 'request-help', element: '[data-help-sign]', title: 'Hilfe anfordern', description: 'So forderst du Feedback an: Klicke auf „Ich brauche Hilfe“. In dieser Tour holst du dir eine Prüfung. Sie zählt als eine Nutzung.', side: 'left', buttons: ['close'] },
    { id: 'describe-problem', element: '.help-flow-card', title: 'Dein Problem beschreiben', description: 'Wähle "Aufgabenstellung/Modell" und klicke dort auf "Weiter".', side: 'left', buttons: ['close'] },
    { id: 'load-questionnaire', element: '.help-flow-card', title: 'Fragebogen laden', description: 'Der nächste Fragebogen wird geladen.', side: 'left', buttons: ['close'] },
    { id: 'estimate-duration', element: '.help-flow-card', title: 'Dauer einschätzen', description: 'Gib an, wie lange du bei deinem Problem feststeckst, und klicke im Fragebogen auf "Weiter".', side: 'left', buttons: ['close'] },
    { id: 'choose-support', element: '[data-help-tour-choice="support_need"]', allowedElements: ['.help-flow-card'], title: 'Unterstützung auswählen', description: 'Wähle für diese Tour die Prüfung deiner bisherigen Lösung. Eine erfolgreiche Auswertung zählt als Nutzung der Feedbackart „Prüfung“.', side: 'left', buttons: ['close'] },
    { id: 'confirm-support', element: '.help-flow-card .sd-navigation__complete-btn', allowedElements: ['.help-flow-card'], title: 'Auswahl bestätigen', description: 'Klicke auf "Weiter", um deine Unterstützungsauswahl zu bestätigen.', side: 'left', buttons: ['close'] },
    { id: 'mark-problem', element: '[data-help-marking-panel]', title: 'Problemstelle markieren', description: 'Für die gewählte Unterstützung kannst du hier ein passendes Modellelement markieren und danach auf "Weiter" klicken.', side: 'left', buttons: ['close'] },
    { id: 'choose-action', element: '[data-help-tour-choice="next_action"]', allowedElements: ['.help-flow-card'], title: 'Modell automatisch prüfen', description: 'Wähle "Automatische Überprüfung des Modells".', side: 'left', buttons: ['close'] },
    { id: 'start-check', element: '.help-flow-card .sd-navigation__complete-btn', allowedElements: ['.help-flow-card'], title: 'Überprüfung starten', description: 'Klicke auf "Hilfe auswählen". Damit startest du eine echte Auswertung.', side: 'left', buttons: ['close'] },
    { id: 'choose-source', element: '.help-flow-card', title: 'Hilfequelle auswählen', description: 'Wähle eine verfügbare Hilfequelle und bestätige deine Auswahl im Fragebogen.', side: 'left', buttons: ['close'] }
  ]
}

/** Ab diesem Schritt (Index) folgt die Tour der Hilfeanfrage; davor sind es reine Erklärschritte. */
export const learningPathHelpStep = 1

/** Schritt-Index, der zum Zustand der laufenden Hilfeanfrage passt. */
export const learningPathStepIndex = (request: HelpRequest, question?: string | null, answer?: HelpTourAnswer | null) =>
  learningPathHelpStep + (request.stage === 'reflection' ? (question === 'stuck_duration' ? 3 : question === 'support_need' ? (answer?.question === 'support_need' && answer.selected ? 5 : 4) : 2) : request.stage === 'action' ? (request.supportKind !== 'help.check' ? 9 : answer?.question === 'next_action' && answer.selected ? 8 : 7) : { topic: 1, marking: 6 }[request.stage as 'topic' | 'marking'])
