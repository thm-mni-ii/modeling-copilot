import type { AutonomyMode } from '@/model/Autonomy'
import type { ApiId, ApiIdentity, ApiVersionInfo, JsonObject, ModelVersionReference, TaskVersionReference } from './common'
import type { TaskStartModel, TaskVariant } from './guide'
import type { WorkspaceLanguageReference } from './model'

export type TaskVersionKind = 'checkpoint' | 'release'
export type TaskVisibility = 'private' | 'published'

export interface Task extends ApiIdentity {
  name: string
  parent: TaskVersionReference | null
  latestVersionId: ApiId | null
  latestReleaseId: ApiId | null
  latestReleaseCreatedBy: string | null
  visibility: TaskVisibility
  archivedAt: string | null
}

export interface CreateTask {
  name: string
  parent?: TaskVersionReference | null
}

export interface UpdateTask {
  name?: string
  archived?: boolean
  visibility?: TaskVisibility
}

export interface TaskData {
  contentHtml: string
  contentDocument?: JsonObject | null
  autonomyMode: AutonomyMode
  /** Whether participants may enable Connection Preview. Defaults to true. */
  connectionPreviewAllowed?: boolean
  sampleSolutions: ModelVersionReference[]
  evaluationWorkflows: string[]
  variants?: TaskVariant[]
}

/** What publishing means for work that has already begun. */
export interface TaskRollout {
  text: 'new' | 'offer' | 'enforce'
  evaluation: 'new' | 'all'
}

export interface PublishPart {
  changed: boolean
  affected: number
  blocked: { models: number; reason: string }[]
}

export interface PublishPreview {
  /** Models learners have begun and not completed. */
  started: number
  stations: string[]
  text: PublishPart
  evaluation: PublishPart
  newStartersOnly: string[]
  /** `name`: the variant with its own text, null for the complete task. */
  texts: { name: string | null; before: string; after: string }[]
  hints: string[]
  problems: string[]
}

/** Begun models by the published state their language, start model and steps come from. */
export interface TaskUsage {
  versionId: ApiId
  models: number
  updated: number
}

export interface TaskVersionInfo extends ApiVersionInfo {
  taskId: ApiId
  kind: TaskVersionKind
  releaseName: string | null
  description: string | null
  workspaceLanguages: WorkspaceLanguageReference[]
}

export interface TaskVersion extends TaskVersionInfo {
  data: TaskData
  /** The requested variant; `data` already holds its text. `showText`: learners see the text next to the steps. */
  variant?: { id: string; startModel: TaskStartModel | null; showText: boolean } | null
  /** Learners receive no sample-solution references; this flag says whether one exists. */
  evaluationAvailable: boolean
}

export interface CreateTaskVersion {
  baseVersionId: ApiId | null
  kind: TaskVersionKind
  releaseName?: string | null
  description?: string | null
  rollout?: TaskRollout
  workspaceLanguages: WorkspaceLanguageReference[]
  data: TaskData
}

export type TaskVersionContent = Pick<CreateTaskVersion, 'workspaceLanguages' | 'data'>

/** Check of one guided step against a task version that does not have to be saved. */
export interface StartDraftGuideCheck extends TaskVersionContent {
  variantId: string
  guideStepId: string
  xml: string
  previousIssues: string[]
}

export interface TaskCollection {
  id: string
  name: string
  /** Empty for read-only system collections. */
  ownerId: string
  taskIds: string[]
  createdAt: string
}

export interface TaskFavorites {
  taskIds: string[]
  collectionIds: string[]
}

export interface TaskCollectionOverview {
  collections: TaskCollection[]
  favorites: TaskFavorites
}
