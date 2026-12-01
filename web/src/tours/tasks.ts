import type { TaskTourContext } from './taskTourContext'
import type { TourDefinition, TourOptions, TourStep } from './types'

// Look around: the highlighted element is locked, so nothing is published, archived or saved by accident.
// A stray click next to the popover does not end the tour; × and Escape still do.
const options: TourOptions = { disableActiveInteraction: true, showProgress: true, overlayClickBehavior: 'none', overlayOpacity: 0.55 }
// Learning by doing: the whole page stays usable. Keys belong to the page, so that typing never moves or ends the tour.
const handsOn: TourOptions = { allowPageInteraction: true, disableActiveInteraction: false, allowKeyboardControl: false, overlayClickBehavior: 'none', overlayOpacity: 0.3, focus: 'none', showProgress: true, waitForRemovedElement: 600 }

const target = (name: string) => `[data-tour="${name}"]`

/**
 * Tour and step IDs must match the tour registry of the API (services/tours.py).
 * To point users to changed content again, bump that tour's version there: its hint dot returns.
 * Keep the version of "tasks-overview" unless the overview should open by itself again.
 */
export const taskTourDefinitions = (context: TaskTourContext): TourDefinition[] => {
  const tour = (id: string, title: string, description: string, steps: TourStep[], extra: Partial<TourDefinition> = {}): TourDefinition => ({
    id,
    title,
    description,
    steps,
    options,
    locale: 'en',
    // Leaving the page is not a decision: only closing or finishing a tour counts.
    keepPendingOnLeave: true,
    ...extra
  })
  // Steps that wait for an action have no way back: the action is already done.
  const forward = (steps: TourStep[]): TourStep[] => steps.map((step) => ({ buttons: ['next', 'close'], ...step }))

  /** Both creation tours start the same way: new task, name, modeling language. */
  const createSteps = (exampleName: string): TourStep[] => [
    { id: 'new', element: target('task-new'), title: 'Create a task', description: 'Click <b>New task</b>.', side: 'left', done: () => context.createDialogOpen() || context.hasNewTask(), auto: true },
    { id: 'name', element: target('task-create-dialog'), title: 'Name it', description: 'Type a name, then press <b>Create</b>.', side: 'bottom', done: context.hasNewTask, auto: true, preset: { label: 'Fill example name', apply: () => context.fillName(exampleName) } },
    { id: 'language', element: target('task-setting-languages'), title: 'Modeling language', description: '<b>Choose a language</b> – it provides the elements to model with.', side: 'bottom', done: context.hasLanguage, preset: { label: 'Pick an example language', apply: context.pickLanguage } }
  ]

  const definitions = [
    tour('tasks-overview', 'Overview', 'The areas of this page at a glance.', [
      {
        id: 'welcome',
        title: 'Welcome to Tasks',
        description: 'A one-minute look around. Just keep clicking – nothing gets changed.<br><small>Know your way around? Close with ×.</small>',
        nextLabel: 'Show me around →'
      },
      { id: 'sidebar', element: target('task-sidebar'), title: 'Task navigation', description: '<b>All Tasks</b> shows the active tasks shared by administrators.', side: 'right' },
      { id: 'views', element: target('task-tabs'), title: 'Find the right view', description: 'Use <b>Favorites</b> for quick access, <b>Collections</b> to group tasks and <b>Archive</b> to restore them.', side: 'right' },
      { id: 'owners', element: target('task-filters'), title: 'Filter by column', description: 'Use the filter next to a column name to narrow the list by owner, visibility or collection.', side: 'bottom' },
      { id: 'editor', element: target('task-editor'), title: 'Task list and editor', description: 'Choose a task to open it. <b>Back to tasks</b> returns you to this list.', side: 'left' },
      { id: 'new-task', element: target('task-new'), title: 'New task', description: 'Start <b>your own</b> here.', side: 'left' },
      { id: 'learn-more', element: target('task-tour-button'), title: 'Want more?', description: 'Follow the pulsing <b>numbers</b>, lowest first – or open all tours <b>here</b>.', side: 'left' }
    ]),
    tour(
      'tasks-static',
      'Your first static task',
      'Create it yourself: name, language, text and links.',
      forward([
        ...createSteps('Library – my first task'),
        { id: 'solution', element: target('task-settings-tab'), title: 'Sample solution (optional)', description: 'You can add a <b>released model</b> later in <b>Settings</b> to compare learner models with it.', side: 'bottom' },
        { id: 'write', element: target('task-text'), title: 'Write the task', description: 'Type what participants should model.', side: 'top', done: context.hasText, preset: { label: 'Insert example text', apply: context.fillText } },
        { id: 'format', element: target('task-text'), title: 'Format it', description: '<b>Select text</b> and use the toolbar, e.g. bold or highlight.', side: 'top' },
        { id: 'link', element: target('task-text'), title: 'Link text to the model', description: '<b>Select a word</b> → <b>link button</b> in the toolbar → choose an element or connection → apply.', side: 'top', done: context.hasLink, preset: { label: 'Link example words for me', apply: context.linkExample } },
        { id: 'save', element: target('task-checkpoint'), title: 'Save your task', description: 'Click <b>Save changes</b>.', side: 'bottom', done: context.saved, auto: true },
        { id: 'release', element: target('task-release'), title: 'Done – your first task!', description: 'When it is ready, <b>create a release</b>. To make it visible in the task catalog, choose <b>Publish to task catalog</b> in Settings.', side: 'bottom' }
      ]),
      { options: handsOn, prepare: context.beginNewTask }
    ),
    tour(
      'tasks-guided',
      'Your first guided task',
      'Build a task that leads step by step.',
      forward([
        ...createSteps('Library – my first guided task'),
        { id: 'open', element: target('task-guided'), title: 'Guided steps', description: 'Click <b>Add guided steps</b>.', side: 'bottom', done: context.guideOpen, auto: true },
        { id: 'add-step', element: target('guide-add-first'), title: 'Your first step', description: 'Click <b>Add first step</b>.', side: 'right', done: () => context.stepCount() >= 1, auto: true },
        {
          id: 'look-around',
          title: 'A quick look around',
          description: '<b>1</b> your steps · <b>2</b> what the model should look like · <b>3</b> what the step says and checks.<br>Save at the top right.',
          markers: [
            { element: target('guide-steps'), label: '1 · Steps' },
            { element: target('guide-canvas'), label: '2 · Expected drawing' },
            { element: target('guide-settings'), label: '3 · Step settings' }
          ]
        },
        { id: 'bubble', element: target('guide-text'), title: 'What should be done?', description: 'Write the <b>speech bubble</b> of this step.', side: 'left', done: () => context.hasBubble(0), preset: { label: 'Fill example text', apply: () => context.writeBubble(0) } },
        { id: 'draw', element: target('guide-canvas'), title: 'Show the solution', description: '<b>Drag one element</b> onto the canvas. The step is passed when the learner’s model matches.', side: 'right', done: () => context.hasDrawing(0) },
        { id: 'second-step', element: target('guide-insert'), title: 'Next step', description: 'Click <b>+</b> to add a second step.', side: 'right', done: () => context.stepCount() >= 2, auto: true },
        { id: 'second-draw', element: target('guide-canvas'), title: 'Build on it', description: 'Add <b>one more element</b>, and give the step its text on the right.', side: 'right', done: () => context.hasBubble(1) && context.hasDrawing(1), preset: { label: 'Fill example text', apply: () => context.writeBubble(1) } },
        { id: 'save', element: target('guide-save'), title: 'Save your steps', description: 'Click <b>Save checkpoint</b>.', side: 'bottom', done: context.saved, auto: true },
        { id: 'back', element: target('guide-back'), title: 'Done – your first guided task!', description: 'Click <b>Back to task</b>. Release and publish it there as usual.', side: 'bottom', done: () => !context.guideOpen() }
      ]),
      { options: handsOn, prepare: context.beginNewTask }
    ),
    tour(
      'tasks-guided-advanced',
      'Guided tasks: advanced',
      'All functions of the step editor.',
      [
        { id: 'manage', element: target('guide-steps'), title: 'Manage steps', description: 'Insert, <b>drag</b> to reorder, move, duplicate or delete. Icons mark incomplete steps.', side: 'right' },
        { id: 'texts', element: target('guide-text'), title: 'Three texts', description: '<b>Speech bubble</b>: the instruction.<br><b>Hint</b>: help on demand.<br><b>Praise</b>: shown after success.<br><small>Linked words can be dragged into the model.</small>', side: 'left' },
        { id: 'tone', element: target('guide-tone'), title: 'Kind of message', description: 'Plain, note, tip, important or attention.', side: 'left' },
        { id: 'continue', element: target('guide-continue'), title: 'When to continue', description: 'When the <b>drawing matches</b>, or after a <b>button</b> for pure explanations.', side: 'left' },
        { id: 'expected', element: target('guide-continue'), title: 'Fine-tune the check', description: '<b>Any name</b> accepts every label.<br>Switch off <b>additional elements</b> if something must be removed.', side: 'left' },
        { id: 'syntax', element: target('guide-syntax'), title: 'Syntax check', description: 'Choose the feedback behaviour <b>per step</b>, optionally reporting missing connections.', side: 'left' },
        { id: 'canvas', element: target('guide-canvas'), title: 'One drawing, all steps', description: 'New and removed elements <b>carry over to later steps</b>. The left sidebar can import a model.', side: 'right' },
        { id: 'preview', element: target('guide-preview'), title: 'Preview', description: 'See each step <b>as learners do</b>.', side: 'bottom' },
        { id: 'keep', element: target('guide-save'), title: 'Save and release', description: 'Incomplete steps block saving. <b>Learning paths</b> use the released steps.', side: 'bottom' }
      ],
      {
        options: handsOn,
        prepare: context.openGuide,
        available: () => context.guideOpen() || context.stepCount() > 0 || ('Open a task with guided steps first – tour 3 creates one.' as const)
      }
    )
  ]
  return definitions.map((definition, index) => ({ ...definition, number: index + 1 }))
}
