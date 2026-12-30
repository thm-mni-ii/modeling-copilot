# Database setup and releases

The API image runs `python -m modeling_api.db.migrations --apply` before starting
Uvicorn. Docker Compose and the k3s deployment therefore use the same setup.
Running Uvicorn directly requires running this command first with `PYTHONPATH=api/src`
and the intended `MONGODB_URI` and `MONGODB_DATABASE` environment variables.

Help requests created with the revised help flow store `flowVersion: 2`. Requests
without this field retain flow version 1, including their earlier step order and
multiple model selections. No backfill of existing requests or survey sessions is
required. New requests publish and pin the current questionnaire release through
the existing content-addressed publisher; earlier releases and collected answers
remain unchanged. The new flow asks about duration and support before marking,
allows at most one model element and any number of task-text ranges, and finishes
with the help-source question. Object-related automatic feedback is offered only
with a selected model element; whole-model feedback needs no selection. The
feedback types and their prioritization remain unchanged.

Learners can cancel a help request at every open step. The request stores
`stage: "cancelled"`, `cancelledAt` and `cancelledStage` (the step that was
left); its survey session receives `cancelledAt` and keeps the partial answers.
Cancelled requests use no feedback quota. Earlier cancelled requests have no
`cancelledStage`; they could only be cancelled at the first question, so no
backfill is required.

Migration `17_help_feedback_quotas` fills missing example and solution limits
with 2 and 1, respectively, without replacing configured limits. It initializes
per-run-step counters from existing delivered help feedback; already initialized
counters and existing requests are retained. The migration also updates path
revisions so stale editor drafts cannot overwrite the new settings. Stop older
API instances and other writers before applying it.
Before confirming the help source, learners can return to the marking step to
add or change their single model selection. Saved text ranges and the help-source
draft are retained. Reopening advances the survey revision so stale action saves
cannot complete the flow while the marking step is being reopened.

Migration `20_remove_user_profiles` removes every field from `submission_users`
except `_id`, `firstSeenAt`, `lastSeenAt` and `isStaff`. IDs, permission references
and application activity remain pseudonymous; names, email addresses and profile
cache metadata are deleted. Stop older API writers before applying it. The new
API never persists FBS profiles. Names are fetched per request using a global
ADMIN's bearer token and the FBS API's authorization; other callers and failed
lookups receive IDs. The submission CSV no longer includes email addresses.
Existing backup archives are not modified and may still contain old profiles;
after restoring an older backup, apply this migration before starting the API.

## Code organization

```text
api/src/modeling_api/db/
  client.py                         MongoDB connection and index creation
  store.py                          Shared persistence helpers
  help_questionnaires.py            Stable questionnaire identities used at runtime
  migrations/
    __main__.py                     Shared CLI entry point (python -m modeling_api.db.migrations)
    registry.py                     Ordered steps, immutable IDs and prerequisites
    state.py                        Execution records, locking and retry handling
    runner.py                       Execution and shared CLI options
    resources.py                    Shared reader for prefix-owned JSON resources
    versions/
      v00_initial_data/
        __main__.py                 Baseline-only CLI entry point
        migration.py                Baseline validation, initialization and adoption
        definitions.py              Reads identities and references from manifest.json
        initial_data.py             Idempotent document writing and revision guards
        manifest.json               Identities, examples and entry-course bindings
        learning_paths.json         Full learning paths, steps and challenges
        example_surveys.json        Example questionnaire and pulse definitions
        entry_pulse_surveys.json    Entry-course pulse definitions
        ...json                     Languages, tasks, sample model and questionnaires
      v01_connection_rule_aliases/
        __main__.py                 Language-upgrade-only CLI entry point
        migration.py                Language upgrade logic
        releases.json               Language/release resource assignments
        erm_v2.json                 ERM 2.0 definition
        serm_v2.json                SERM 2.0 definition
      v05_task_edit_history/
        migration.py                Discards legacy task edits, initializes the new history
```

The API startup check and migration runner share `registry.MIGRATIONS`.
Each migration prefix owns its Python helpers and JSON content in one directory;
there is no separate `seeds` namespace. Initial content, including the previously
Python-generated learning paths, challenges and pulse questions, lives in JSON.
The Python helpers load/validate the data, write documents and retain the existing
revision guards. The shared resource reader is also used by the runtime help
questionnaire service without importing migration implementations.

## Ordered steps

1. `versions/v00_initial_data/migration.py` initializes an empty database. For an existing database,
   it first validates the UML and Order Management baseline shipped on `main`,
   then adds the missing ERM/SERM languages, examples, surveys and learning paths.
   Existing task/model names, ownership, visibility and historical releases are
   preserved. Versioned entry-course/questionnaire upgrades retain the existing
   seed revision guards that protect later admin changes.
2. `versions/v01_connection_rule_aliases/migration.py` publishes ERM/SERM 2.0 for untouched
   initial language tips and normalizes other current language releases when
   necessary. It creates new releases and moves the current language pointer;
   historical language releases, task references and learner models stay pinned.
   Archived languages and newer canonical admin releases are preserved.
3. `versions/v02_seminar_management/migration.py` adds the annotated task
   “Seminarverwaltung – SERM” to “Grafische Datenmodellierung”, directly after
   “Hilfe bei Datenmodellierungsaufgaben”. The task pins SERM 2.0 from
   `01_connection_rule_aliases`.
   Existing steps and personal progress are
   preserved. Preview is read-only; retries reuse fixed task, release and step
   IDs and reject conflicting content.
4. `versions/v03_update_survey/migration.py` publishes shortened task
   completion questionnaires for Bestellabwicklung and Seminarverwaltung with
   simplified support choices. The questions about the help button, pirate
   prompts and study incentives move to a required “Abschluss: Studienteilnahme”
   station directly after Seminarverwaltung. Existing questionnaire releases
   and submitted answers are preserved; new sessions use the new releases.
   The seminar completion also asks whether the task could have been solved
   without support, followed by a ranking of the support sources actually used.
   Learners may instead say that none is dispensable or that they cannot judge.
   Sorting is skipped when fewer than two sources were selected.

5. `versions/v04_maintenance_management/migration.py` adds the annotated task
   “Wartungsverwaltung – SERM” between Seminarverwaltung (station 5) and the
   final study questionnaire (previously station 6). It pins the same SERM 2.0
   release and reuses the integrated seminar completion questionnaire.
   Only object types are annotated; learners determine attributes, keys and
   cardinalities themselves. Multiple executions by the same technician on
   the same maintenance order remain distinct. Preview is read-only; fixed
   identities and conflict checks allow retries without overwriting edits.

6. `versions/v05_task_edit_history/migration.py` discards all earlier task-edit
   data, as the editing mode was never in production use. It removes
   `models.taskEdit`, `models.taskEditBaseSignature`,
   `model_versions.taskEditSnapshot`, any other legacy `taskEdit*` fields, and
   indexes on them. It also drops the collections `task_edit_events`,
   `task_edit_documents` and `task_edit_versions`, and clears embedded
   `submissionSnapshot.taskEditSnapshot` copies in evaluations (the evaluations
   themselves remain). Afterwards `models.taskEditVersionId` is `null`,
   `models.taskEditRevision` is `0`, `model_versions.taskEditVersionId` is `null`
   (no dangling references), and the two `task_edit_versions` indexes exist.
   No empty documents or artificial edits are created. Task texts, models,
   model versions, languages and learning paths are untouched; no
   `contentDocument` backfill is needed because task loading derives it from
   `contentHtml` when absent, so original content and task element/connection
   annotations are preserved. Preview lists affected documents and indexes
   without writing. The completed record prevents later starts from deleting
   new task edits.

7. `versions/v06_private_task_catalog/migration.py` makes all current tasks private
   in the shared catalog without changing task contents or historical releases.

8. `versions/v07_model_activity_tracking/migration.py` creates indexes for editor
   sessions and their related interactions. It does not backfill data or modify model
   and task histories; see [Model activity tracking](model-activity-tracking.md).

9. `versions/v08_public_case_studies/migration.py` publishes the ten case studies
   from pages 5-14 of `02_1_hausübung.pdf` (first database homework, winter semester
   2026/2027): Einzelhandel, Paketversand, Mühle, Ticketverkauf, Pflegedienst,
   Bauunternehmen, Messeverwaltung, Hundeschule, Escaperoom and Abfallwirtschaft.
   Names use `F<number> – <designation>` (F1 through F10). Each public task has an immutable 1.0 release,
   the complete case-study text and control questions, SERM 2.0 as its required
   modeling language, and informative feedback as its default autonomy mode.
   The extracted content and fixed IDs live in
   `versions/v08_public_case_studies/case_studies.json`. Preview is read-only;
   conflicting IDs stop the migration before content is inserted. Retries reuse
   matching documents; completed migrations preserve subsequent administrator
   changes. Existing tasks and learning paths remain unchanged.

   Verification on 2026-11-04 compared all ten extracted texts and 49 control
   questions with the PDF and validated their task/release schemas. An isolated
   MongoDB 4.4.29 run verified the prerequisite chain, read-only preview, missing
   language and conflicting-ID failures, retry after a partially inserted release,
   public access for non-admin users, informative feedback, and preservation of
   existing data and later administrator edits. No live database was changed.

10. `versions/v09_submissions_feedback/migration.py` initializes submission
    collections, indexes and global feedback settings while preserving existing
    settings and user data.

11. `versions/v10_language_syntax_defaults/migration.py` normalizes syntax in
    all stored language versions, including historical releases, checkpoints and
    archived languages. It resets validation texts to the defaults in
    `templates.json`, removes obsolete individual templates and fills missing
    configurations with empty or behavior-preserving defaults. Existing
    constraints, IDs and references remain unchanged; absent cycle rules stay
    absent. New installations run the same chain. Later saves and forks preserve
    custom texts. Preview is read-only; failed runs can resume, concurrent changes
    are rejected and completed runs are skipped.

12. `versions/v11_hotel_chain/migration.py` publishes the public task
    “Vorlesung - Hotelkette” with an immutable 1.0 release and required SERM 2.0.
    The supplied wording is preserved, with line breaks replaced by spaces and
    an H2 heading “Hotelkette” above the paragraph. The task uses the default free autonomy
    mode. Preview is read-only; fixed task/release IDs and conflict checks allow
    retries without overwriting edits. Completed runs preserve later admin edits.
    Existing tasks and learning paths remain unchanged.

13. `versions/v12_laboratory_management/migration.py` adds the private task
    “Laborverwaltung” with an immutable 1.0 release and required SERM 2.0.
    It includes the complete research and laboratory case study, publishes the
    supplied SERM model as its sample solution, uses informative feedback and
    enables `model-evaluation-graph-matching`. Its required station
    is inserted after the existing activities in “Grafische Datenmodellierung”,
    immediately before the final study questionnaire. Sequential unlocking waits
    for all previous required activities. The attached “Aufgabenabschluss
    Laborverwaltung” questionnaire copies the seminar completion questions into
    an independent release. The existing study questionnaire remains last.
    Five separate task-bound models owned by the sample solution's owner exercise
    spelling, typos and abbreviations, German synonyms, mixed languages, and
    incorrect or ambiguous labels. They are not sample solutions. Each model
    and its complete version are stored in a separate `synonym_*.json` resource.
    Preview is read-only; fixed task, survey and step IDs plus conflict checks
    allow retries without overwriting edits. Path updates check the revision;
    personal progress and completed migrations are preserved.

14. `versions/v13_language_comparison_groups/migration.py` adds evaluation
    settings to every stored language version that does not already have them,
    including historical releases, checkpoints and archived languages. Known
    element types are grouped when at least two members are present: SERM
    entity variants, attribute variants and generalization variants; ERM
    entity, relationship and attribute variants; and UML concrete and abstract
    classes. Connection groups cover SERM cardinality variants and UML
    association, directed association, aggregation and composition. Element
    and connection memberships are evaluated separately. UML interfaces and
    ERM connection types remain separate. Unknown types are not inferred,
    so other languages receive an empty group list unless they contain these
    known type identifiers. Existing evaluation settings are never overwritten.
    Preview is read-only; retries preserve completed updates, concurrent changes
    are rejected, and completed migrations are skipped. Version identities and
    references remain unchanged.

`schema_migrations` records each step as `running`, `failed`, or `completed`.
The API refuses startup until all registered steps have completed. Repeated starts skip
completed steps. Concurrent claims fail instead of executing a step twice.
New migrations must be added explicitly to `MIGRATIONS` in
`db/migrations/registry.py`, with their own immutable ID, importable module and
prerequisites. This also adds them to the API startup check; no second list needs
updating. Each module exposes `async migrate(*, apply=False)`. The existing IDs
`00_initial_data` and `01_connection_rule_aliases` have not changed during the
directory reorganization. Changing an already completed step does not apply it
again to an existing database. Freeze existing migration behavior and resources;
ship subsequent data changes as new registered steps.

## Initialize Dashboard (V19)

Migration `19_initialize_dashboard` follows `18_game_development`.
It creates the dashboard query indexes on model creation times, editor session
creation times, evaluations by model/start time and learning-path runs by template.
It also initializes indexed `tour_events` and `analytics_access_log` storage.
Startup uses the same idempotent index helper.

Existing `learning_path_feature_events` for `help-feedback-v1` are copied to
`tour_events` for tour `help-feedback`, version 1: menu openings and the
`help-feedback-walkthrough` starts, completions and skips. Source IDs, user IDs,
event types and timestamps are preserved, so existing learner progress remains
visible. Earlier events have no recorded step and receive `stepId: null`;
historical step-level analytics cannot be reconstructed. Events for other legacy
items or tour versions remain in the original collection and are not mapped to
the walkthrough. The original collection and its indexes are retained.

Preview validates existing target identities without writing. Apply rejects
conflicting events, resumes interrupted copies without duplicates, and skips
completed runs. Stop older API instances and tour writers before applying.
Models, evaluations, submissions, survey answers and learning-path progress are
not rewritten. Historical `firstSeenAt` and `isStaff` values are not inferred:
the dashboard excludes users without `firstSeenAt` from new-user counts and
treats users without `isStaff` as non-staff until their next authenticated
`/auth/me` request updates that flag. For existing user records, that request
preserves an absent `firstSeenAt` rather than inventing a registration date.

Verification on 2026-11-20 used an isolated database on MongoDB 8.0.29.
Ten representative legacy events were transferred with identical source IDs,
user IDs, event types and timestamps. Other legacy items/versions and existing
native events were preserved. Learner completion/skip progress matched the old
queries; tour analytics, timelines and newly recorded events remained valid.
Read-only preview, missing prerequisites, all six indexes, completed reruns,
resume after a partial copy, conflicting identities and recovery were checked.
The complete V00-V19 initialization chain and API startup/shutdown succeeded.
Dashboard response validation covered platform periods/staff filters, learning
paths, feedback/activity and surveys. A response-schema mismatch in the learning
path overview was fixed; the overview now omits the detail-only description.
Readiness and seven dashboard/tour API requests returned HTTP 200. The local
source had no tour events, so transfer checks used representative data rather
than a populated production snapshot. Temporary verification storage was removed;
the application database was not migrated or modified.

## Task feedback limits (V21)

Migration `21_task_help_feedback` follows `20_remove_user_profiles`. Release
`v0.2.1` stored `exampleLimit` and `solutionLimit` in a path's `helpRequests`.
The current schema stores these limits in each task station's `task.helpFeedback`.
The released migration `17_help_feedback_quotas` is already completed in existing
databases and cannot perform this transition on a later startup.

V21 copies each legacy limit to every task station of its path, including archived
stations. Explicit station settings take precedence, including zero and `null`
(unlimited); other feedback settings are preserved. After all stations of a path
are updated, only the two legacy fields are removed from its `helpRequests`.
The path revision advances to invalidate stale editor drafts. Paths without
legacy fields and survey stations remain unchanged. Help-request snapshots,
feedback usage and learner progress are not rewritten.

Preview validates all affected settings without writing. Apply rejects concurrent
changes, resumes partial copies and skips completed runs. Source limits remain on
the path until its stations are copied. Stop path editors and other path writers
before applying. This step also runs on restored development databases where
V18-V20 have already completed; their completion records must not be deleted.

Verification on 2026-11-23 restored a MongoDB 4.4.29 backup with 25,243 documents
into an isolated instance of the same version, then applied V18-V21 and created
all API indexes. All four learning-path responses validated after transferring
the limits to 17 task stations. The local application database was subsequently
recreated from the same backup and migrated successfully; collection counts
matched the rehearsal, and readiness passed directly and through the web proxy.
The production instance and original backup were not modified.

## Help answer labels (V22)

Migration `22_help_choice_labels` follows `21_task_help_feedback`. The answers
of the help question `support_need` now follow the order and names of the help
buttons: check, explanation, next step, example, solution, then “unsure”. The
check and solution answers are shortened and the explanation answer now refers
to one element of the learner's model; the questionnaire adds the button
icon and bolds the help type in the UI. Choice IDs, and with them the requested feedback
type, stay unchanged.

For every path with enabled help requests the migration advances the path
revision and publishes a new questionnaire release, which is required because
releases are unique per path revision. In customized `support_need` answers the
five base answers are reordered; only texts still equal to the previous default
are renamed. Custom texts, added answers, earlier releases, open help requests
and collected answers remain unchanged. Preview is read-only; completed runs are
skipped. Stop older API instances and path editors before applying.

## EPK language, case studies and learning path (V23)

Migration `23_epk` follows `22_help_choice_labels`. It publishes the global
language EPK with release 1.0 (`epk.json`) and then adds four private tasks,
each with its sample solution as release 1.0: “Urlaubsantrag - EPK”,
“Bestellabwicklung - EPK”, “Kfz-Schadensmeldung - EPK” and “Reklamation mit
Ersatzlieferung - EPK”. Every case resource holds one task and its sample
solution. The tasks require EPK 1.0, use validating assistance and disabled
connection preview; without a selected workflow, evaluation uses
`model-evaluation-graph-matching`. The sample solution models belong to user `1`.

Private tasks are usable through the learning path but not offered by “From task”.

The learning path “Ereignisgesteuerte Prozessketten - Grundlagen”
(`learning_path.json`), hidden until V30, starts with the required questionnaire
“Erfahrung und Einschätzung EPK” (`entry_questionnaire.json`) and continues with the four tasks
in sequence. Its help items H1-H11 keep the texts and stored codes of
“Wochenabschluss 1” but are shown as a circle scale. It uses the pulse
questionnaires, seeded pulse gaps and help request settings of the data
modeling path, with up to ten answers per session and five active minutes before
the first pulse. It is skipped if a case study was skipped or the path was already
edited; a missing questionnaire aborts the migration.

Existing content remains unchanged: an existing EPK language is kept, and if a
task or sample solution already exists under its fixed identity without the
release of this migration, both are skipped. Preview is read-only, interrupted
runs can resume and completed runs are skipped.

## Example removal (V24)

Migration `24_remove_examples` follows `23_epk` and permanently deletes the
seeded paths “Order Management”, “Example: Modeling with questionnaires” and
“Example: Modeling with random pulse questions” with their stations, plus the
five “Example” questionnaires with their versions. The baseline still seeds
them because its validation and adoption rely on them. Visible paths, paths with
runs, and questionnaires with responses, pulse events or other references are
kept. Tasks and the built-in help questionnaires remain. Preview is read-only,
interrupted runs can resume and completed runs are skipped.

## Questionnaire titles (V25)

Migration `25_survey_titles` follows `24_remove_examples` and aligns three
questionnaire titles with their stations: “Erfahrung und Einschätzung
Datenmodellierung”, “Wochenabschluss 1” and “Wochenabschluss 2 und 3” (both stations share one
questionnaire). It overwrites only `title`, in the questionnaire, its existing
releases and the entry station. IDs, definitions, versions, revisions, timestamps and answers stay
unchanged and no release is published. Titles changed by an admin are kept.

## Guided EPK introduction (V26)

Migration `26_epk_treasure_hunt` follows `25_survey_titles`. It publishes the
private task “Schatzsuche - EPK” with the pirate's guided steps and inserts the
station “Schatzsuche: Die Elemente der EPK” before “Urlaubsantrag” in the EPK
learning path, raising the path's revision by one. If that station is no longer
listed, the new one follows the first station; a missing path or EPK release is
skipped. Runs, models and the other stations stay unchanged: learners who already
opened a later station keep it, everyone else completes the introduction first.

## System task collections (V27)

Migration `27_task_collections` follows `26_epk_treasure_hunt`. It inserts five
read-only system collections for the shared task catalog, ordered like the
learning paths and task series: the data-modeling path, further data-modeling
tasks, the case studies F1–F10, the EPK path and the UML order-management tasks.
Missing tasks are left out and a collection without tasks is skipped. Tasks,
user collections and favorites stay unchanged.

## Guided first EPK model (V29)

Migration `29_epk_guided_first_model` follows `28_lecture_scenarios`. It publishes
a new release of “Urlaubsantrag - EPK” with the pirate's guided steps
(`steps.json`) and lets the station “Urlaubsantrag” use it. Learners build their
first model sentence by sentence, with marked terms at first and none in the last
checked step. The released sample solution is the reference model of the steps.
The path's revision rises by one. Learners who already opened the station keep
the previous release. A missing station, task or path, or one changed by an admin,
is kept. Preview is read-only and interrupted runs can resume.

## Final EPK questionnaire (V30)

Migration `30_epk_final_survey` follows `29_epk_guided_first_model`. It publishes
the questionnaire “Abschlussbefragung EPK” (`final_survey.json`) and appends it to
the EPK learning path as a required last station, raising the path's revision by
one. The same step publishes the path, which V23 seeds as hidden, so learners can
see and start it. The questionnaire is based on “Wochenabschluss 4” and keeps its
question names, so answers of both paths can be analysed together. Difficulty and
support needs (`T1`, `T2`) are asked separately for the first and the last tasks
(`_start`, `_end`), `PG1` and `PG2` cover the pirate's guidance, and exam bonus
points are not mentioned. `epk-abschlussbefragung.md` lists every difference. A
missing path is skipped. Runs, answers and the other stations stay unchanged;
learners who had already finished the path get the questionnaire as an open
station. Preview is read-only and interrupted runs can resume.

## Task variants (V31)

Migration `31_task_variants` follows `30_epk_final_survey`. It makes the plain text
the task itself, in every task version, releases included:

- The single `data.guide` becomes the variant `guided`. Text, steps and step IDs stay
  the same, so learners keep their progress.
- A text with highlighted terms or links to model elements becomes the variant
  `highlighted`. The task keeps the same text without them; `plain_text.json` lists
  the instructions that only make sense with highlighted terms.
- A guided task without a sample solution gets the model of its last checked step as
  its solution, in a new release. The release learners work on stays without one.
- Converted releases with highlighted text store `defaultVariantId`. Catalog models,
  copies and rooms that name no variant keep the text they had.

Learning-path stations, opened models and their evaluations are assigned the variant
with the text they showed before. The revision of the changed paths rises by one, so
stale editor drafts cannot overwrite the assignment. Stop older API instances before applying it, because they do not
know `variants`. Preview is read-only and interrupted runs can resume.

## Undirected connections (V32)

Migration `32_undirected_connections` follows `31_task_variants`. It marks
associations in UML and ERM and attribute connections in ERM as undirected in the
stored language versions, so that drawing them the other way round is no longer
reported as a wrong direction. Models stay unchanged.

## Examples with a start model (V33)

Migration `33_start_model_examples` follows `32_undirected_connections`. It
publishes new releases of “Urlaubsantrag” (EPK) and “Order Management” (UML) with
four example variants each (`variants.json`). “Order Management” existed as three
tasks with the same content: the plain one is renamed and gets the marked and the
annotated text as variants. The other two are archived unless they were changed,
published or used in a learning path. Stations keep the release they use; an admin selects
a variant in the learning-path editor. Missing or changed tasks are skipped.

## Stations follow their task (V34)

Migration `34_current_task_releases` follows `33_start_model_examples`. Learning-path
stations now always start with the current release of their task, so stations that
still name an older one are moved to it. A station whose variant, minimum score or
automatic feedback the current release cannot serve keeps its release and is
reported. Opened models, their versions and evaluations stay on the release they
started with. New starters of “Schatzsuche” and “Urlaubsantrag” in the EPK path get
the releases published by V31 and V33. Preview is read-only and repeated runs change
nothing.

## Preview

Migration `18_game_development` renames the shared graphical modeling
path to “Datenmodellierung – ERM, SERM”. Its first station becomes “Erfahrung und
Einschätzung”, stations 4, 7 and 9 become “Wochenabschluss 1”, “Wochenabschluss 2”
and “Wochenabschluss 3”, and the laboratory station becomes “Laborverwaltung –
SERM”. All corrections are maintained together in its `labels.json` resource.
Fixed station IDs identify the records; the migration does not depend on their
current titles or positions. Existing learner runs use these live definitions.
The same migration appends station 10, “Entwicklerstudio – SERM”, and station 11,
“Wochenabschluss 4”. `game_development.json` contains the full task wording
and one combined task/weekly questionnaire in station 11. Station 10 has no
after-task questionnaire; the laboratory station keeps its separate completion
questionnaire. The combined questionnaire covers the task, feedback usage,
remaining support needs and study participation. Each of the five feedback types
has its own six-question page, shown only when selected in `N3`; “Keines” is
exclusive. Overall feedback questions use the same usage filter. Help-button
and pulse usage conditions retain their run-based context. Support-source ranking
and help-button effort (`F3`) appear on the support page. The general feedback
page follows the five feedback-type pages, before remaining support needs.
Eight bundled screenshots illustrate the help button, feedback selection and
each feedback type. The check page pairs its results with highlighted diagram
elements. Feedback pages follow the platform order: check, explanation, next
step, example, solution. Their question-level `exampleImages` metadata includes alt
text and a caption; images follow question visibility and open at full size.
The laboratory screenshots are examples, including the pictured 50-percent
threshold; the game development completion threshold remains 60 percent.
`T3`, `H1`, `F1` and `F4` are omitted; `C3` and `G19` are optional. `sample_solution.json`
stores the supplied first solution proposal as a dedicated model release, assigned
through the task's `sampleSolutions`. Its diagram is retained without a content
review; dedicated seed identities preserve the original authoring model and history.
The task uses required SERM 2.0, informative assistance, disabled connection
preview and the `model-evaluation-graph-matching` workflow, matching the laboratory
configuration. Existing path help and pulse settings also apply to the new task.
The sample solution supplies the reference for automatic evaluation. Like the
laboratory station, completion requires a minimum score in every category;
the game development station requires 60 percent. Path help settings and default
feedback limits match the laboratory station.
Both new stations use sequential unlocking. New documents are validated before
insertion; conflicting fixed identities are rejected without overwriting edits.
Existing task and questionnaire releases, collected answers, model names and
progress remain unchanged. The path revision advances to invalidate stale editor drafts.
Stop path editors and other path writers before applying. Preview is read-only;
missing or archived target stations fail before any content write, interrupted
runs can resume, and completed migrations are skipped. Extend this migration
only while it has not yet been applied; later corrections require a new step.

Without `--apply`, all scripts are read-only:

```sh
docker compose run --rm --no-deps api python -m modeling_api.db.migrations
```

Build the new API image first and start MongoDB if necessary. Overriding the
container command as above bypasses automatic application. Before baseline
adoption, the combined preview validates the old baseline and reports the
subsequent step as pending. A detailed language preview is available after
`python -m modeling_api.db.migrations --migration 00_initial_data --apply`.
All CLI entry points live inside the migration package. Individual steps can be
run as version modules, for example
`python -m modeling_api.db.migrations.versions.v01_connection_rule_aliases`,
or selected through the shared entry point. For local commands below, set
`PYTHONPATH=api/src` first:

```sh
python -m modeling_api.db.migrations --migration 01_connection_rule_aliases
python -m modeling_api.db.migrations --migration 01_connection_rule_aliases --language-id b20cd790-923c-4c79-b308-e154cdad331b
```

Do not execute the preview against a database while another migration is running.

## Production release from main

Deploy the new API image together with the updated `k3s-portainer.yaml`. Its
`Recreate` strategy stops the old API before the new pod's `database-backup`
init container exports the `MONGODB_DATABASE` database. Only a successful backup
allows the API container to start its existing migrations and then Uvicorn.
This introduces a maintenance interval. Keep other direct database writers
stopped throughout backup and migration. Do not use manual pod deletion or
additional API replicas for releases: those do not provide the same write stop
as a Deployment update with `Recreate`.

Select immutable release tags or image digests for API and web in Portainer,
and record the previous image digests before deploying. The manifest defaults
to `latest`; pulling it is not enough to identify a rollback image or to trigger
a new Deployment rollout. Explicitly redeploy when using an unchanged image
reference. Do not override the image's startup command with direct Uvicorn.

### Automatic pre-migration backup in Portainer / k3s

The backup script and its settings are included in the manifest's
`modeling-copilot-backup` ConfigMap, so Portainer needs no host checkout or
separate command. Set `BACKUP_RELEASE_VERSION` there to the intended release
tag for readable archive names. It is only a label, never a backup reuse key.
Changing this ConfigMap alone does not trigger an API rollout.

Each new API pod creates a backup, even when the version was not updated:

```text
/backups/pod-<pod-uid>/
  modeling_v1.2.3_20261104T143015Z.archive.gz
  SHA256SUMS
  metadata.txt
```

Names contain the configured version and the actual UTC date and time. The
pod UID distinguishes backups even within the same second. An unset/empty
version is labeled `unversioned`; the shipped default is `latest`.

The dump includes all collections, indexes and migration records of the
application database. The script checks the dump exit status, archive size,
gzip integrity and SHA-256 checksum before publishing its staging directory
atomically. Authentication, storage or verification failures block API startup
and therefore migration. Kubernetes retries the failed init container.

If the init container runs again for the same pod, it verifies and reuses that
pod's completed backup. An invalid existing backup blocks startup. A new pod
always creates another backup and retains all earlier ones, including the
original backup from before a failed migration. After a failure, use logs and
timestamps to identify that original backup: a later pod may have backed up
partially migrated data. Hidden `.partial-*` directories are incomplete attempts
and must not be used for recovery.

Archives persist on the separate `modeling-copilot-backups` PVC (initial request:
10 GiB). Only the init container mounts it; the API container cannot modify it.
There is no automatic deletion. Monitor actual free disk space, export backups
and remove obsolete archives/incomplete attempts deliberately. A full disk
blocks the release. The `local-path` storage is node-local and does not protect
against losing that node; copy successful archives to independent storage for
that protection. Do not delete the backup PVC or its namespace during recovery.

Inspect the backup step before investigating migration startup:

```sh
kubectl -n modeling-copilot logs <api-pod> -c database-backup
kubectl -n modeling-copilot describe pod <api-pod>
```

This safeguard applies to the API deployment in `k3s-portainer.yaml`. Direct
migration CLI calls and local Docker Compose still require a manual backup
with application writes stopped. `collab_kit` is a separate database and is not
included; a complete application rollback needs its own coordinated backup and
write stop if Collab-Kit data must also be restored. No automatic restore occurs.

The first start adopts the old baseline, adds missing seeds, publishes language
releases, and then serves requests. Verify migration logs and `/health/ready`
before reopening access. Keep other direct database writers stopped during the
upgrade. For local Compose upgrades, stop the old API before `up --build` as well.

If a release must be rolled back, stop the API and restore the pre-release
database backup together with its matching previous image. Reverting only the
image does not revert newly published language releases.

### Manual database restore

Before the first production release, rehearse backup and restore against an
isolated database. Archive integrity checks alone do not prove restorability.

For recovery, scale the API to zero in Portainer and pause any deployment
automation and other database writers. Select the original pre-migration
backup and the matching previous API/web images. For access to the backup PVC,
create a temporary recovery pod in the same namespace using this specification
(it is deliberately not part of the normal release manifest):

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: database-recovery
  namespace: modeling-copilot
spec:
  restartPolicy: Never
  containers:
    - name: tools
      image: mongo:4.4.29
      command: ["sleep", "infinity"]
      envFrom:
        - secretRef:
            name: modeling-copilot-api-secrets
        - configMapRef:
            name: modeling-copilot-config
      volumeMounts:
        - name: backups
          mountPath: /backups
          readOnly: true
  volumes:
    - name: backups
      persistentVolumeClaim:
        claimName: modeling-copilot-backups
```

Open a shell with `kubectl -n modeling-copilot exec -it database-recovery -- sh`.
Choose the backup directory, inspect its metadata and verify it:

```sh
cd /backups/pod-<original-pod-uid>
cat metadata.txt
sha256sum -c SHA256SUMS && gzip -t ./*.archive.gz
```

Stop if either verification fails. After confirming the database name and that
all writers are stopped, restore with the following commands **inside that
shell**. This explicitly deletes the current application database first, so
collections introduced by the failed migration cannot survive the restore.
The original backup remains read-only. Restore into an isolated database first
if the backup has not yet been rehearsed.

```sh
set -eu
: "${MONGODB_DATABASE:?}" "${DB_USER:?}" "${DB_PASSWORD:?}"
mongo --host mongo:27017 --username "$DB_USER" --password "$DB_PASSWORD" \
  --authenticationDatabase admin "$MONGODB_DATABASE" \
  --eval 'if (!db.dropDatabase().ok) quit(1)'
mongorestore --host mongo:27017 --username "$DB_USER" --password "$DB_PASSWORD" \
  --authenticationDatabase admin --archive="$(find . -name '*.archive.gz')" \
  --gzip --stopOnError
```

Verify the restore completed successfully. Configure the recorded previous
images while API replicas remain at zero, then remove the recovery pod
(`kubectl -n modeling-copilot delete pod database-recovery`) to release the
backup volume. Scale the API back to one and check migration logs and
`/health/ready` before reopening access. Never delete the PVC as cleanup.

Backup verification on 2026-11-04 used the manifest's actual script with an
isolated MongoDB 4.4.29 container. It covered same-pod reuse, a fresh backup for
a new pod with the same version, an empty database, an unset version, invalid
credentials, read-only storage and a corrupted existing backup. Restoring the
original archive recovered documents, a unique index and migration records,
and removed a collection introduced after the backup. Temporary containers,
volumes and the network were removed. No live cluster rollout was performed.

## Failures and recovery

An incompatible or incomplete old baseline stops the upgrade before adding seed
data. Conflicting fixed language releases are never overwritten. A caught error
marks the step `failed`; after correcting the reported cause, rerun the runner
or restart the container. Completed steps are skipped, failed idempotent steps
resume. An interrupted empty-database initialization retains its initialization
mode so that partial seeds can be completed.

A process killed without exception handling can leave `running` behind. Stop
all migration/API processes, inspect the recorded ID and the underlying data,
then explicitly mark only that abandoned record `failed` before retrying. Never
delete all migration records or reset a database to recover a production upgrade.
For example, in a MongoDB shell connected to the intended database, after
confirming that the baseline worker has stopped:

```javascript
db.schema_migrations.updateOne(
  {_id: "00_initial_data", status: "running"},
  {$set: {status: "failed"}}
)
```

This retains the initialization mode needed for a safe retry. No automatic
timeout steals a potentially active migration's lock.

## Verification (2026-11-03)

Runtime checks used disposable MongoDB 8.0 and 4.4.29 containers without
production data or shared volumes. The upgrade source was the actual seed code
and JSON files from `main` at `9cb1fac3a3bd0f55318ca431976ffa81ebb1a580`.
All ten scenarios passed against both MongoDB versions:

| Scenario | Verified result |
| --- | --- |
| Empty database | Preview writes nothing; setup completes; repeat changes nothing |
| Main baseline with admin edits and learner data | Existing records/releases remain intact; new seeds/releases are added |
| Unrecorded branch baseline | Adoption works; archived languages and newer canonical admin tips survive |
| Incompatible populated database | Baseline fails; language migration and API startup are blocked |
| Interrupted initialization | Failed initialization retains mode and resumes successfully |
| Conflicting fixed language release | Conflicting content survives; retry succeeds after correcting the conflict |
| Concurrent claims | Only one action executes; completed action is skipped |
| API startup prerequisites | Startup fails before migration and succeeds after completion |
| Interrupted main adoption | Partial additions can be resumed without duplicate seeds |
| Interrupted language upgrade and abandoned lock | ERM publication survives retry; running lock requires explicit recovery |

These scenarios were rerun successfully after the directory reorganization.
Additional checks confirmed compatibility of the numbered CLI wrappers,
single-step selection, filtered read-only previews, and the module entry point.
All 13 moved JSON resources matched their original contents. AST comparisons
confirmed unchanged execution/locking logic and unchanged seed-writing actions
apart from reader names and the previously documented metadata-preservation fix.

After grouping resources by prefix and extracting generated content into JSON,
all 70 initial documents were compared with the previous implementation. IDs,
references, content and revisions matched exactly; only runtime timestamps were
normalized for comparison. The scenario and container checks were repeated for
the prefix-specific layout.

The built Python 3.13 API image also initialized an empty MongoDB 8.0 database
and upgraded a main baseline on MongoDB 4.4.29 using its default container
command. Both returned HTTP 200 from `/health/ready`, including after restart;
completed migration records stayed unchanged. An incompatible database caused
the container to exit with code 1 before Uvicorn started. The k3s manifest was
parsed and its API `Recreate` strategy verified; no live cluster rollout was
performed. The isolated test containers were removed after verification.
