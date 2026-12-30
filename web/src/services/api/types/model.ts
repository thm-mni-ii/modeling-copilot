import type { ApiId, ApiIdentity, ApiVersionInfo, JsonObject, LanguageVersionReference, TaskVersionReference } from './common'
import type { JsonPatch } from '@/utils/jsonPatches'

export type ModelVersionKind = 'checkpoint' | 'release'
export type ModelSortField = 'updatedAt' | 'createdAt' | 'name'
export type SortOrder = 'asc' | 'desc'

export interface ModelListOptions {
  q?: string
  archived?: boolean
  taskBound?: boolean
  /** Nur Hüllen eines Werkstücks in collab-kit (true) oder nur eigene Modelle (false); ohne Angabe beide. */
  linked?: boolean
  sort?: ModelSortField
  order?: SortOrder
}

export interface WorkspaceLanguageReference extends LanguageVersionReference {
  source: 'required' | 'additional'
}

export interface TaskEditDocument {
  schemaVersion: 1
  versionId?: ApiId | null
  revision: number
  updatedAt: string
  document: JsonObject
}

export interface UpdateTaskEdit {
  baseRevision: number
  patches: TaskEditPatch[]
}

export interface TaskEditPatch {
  id: ApiId
  createdAt: string
  document: JsonObject
  operations: JsonPatch[]
}

export interface TaskEditChange {
  kind: 'create' | 'remove' | 'update'
  editId: ApiId
  editType: string
  text: string
}

export interface TaskEditVersionInfo {
  id: ApiId
  revision: number
  createdAt: string
  savedAt: string
  changes: TaskEditChange[]
}

/** A change of the task this model can (offer) or will (enforce) take over. The texts are null if only the evaluation changes. */
export interface ModelTaskUpdate {
  fromVersionId: ApiId
  mode: 'offer' | 'enforce'
  text: boolean
  evaluation: boolean
  before: string | null
  after: string | null
}

export interface Model extends ApiIdentity {
  name: string
  latestVersionId: ApiId | null
  taskVersion: TaskVersionReference | null
  taskVariantId?: string | null
  taskEdit: TaskEditDocument | null
  /** Only when a single model is loaded. */
  taskUpdate?: ModelTaskUpdate | null
  preferences: JsonObject
  updatedAt: string
  archivedAt: string | null
}

export interface CreateModel {
  name: string
  taskVersion?: TaskVersionReference | null
  /** Null is the complete task; omitted, the release decides. */
  taskVariantId?: string | null
}

export interface UpdateModel {
  name?: string
  archived?: boolean
  preferences?: JsonObject
}

export interface ModelVersionInfo extends ApiVersionInfo {
  modelId: ApiId
  baseReleaseId: ApiId | null
  patches: ModelPatch[]
  workspaceLanguages: WorkspaceLanguageReference[]
  taskVersion: TaskVersionReference | null
  kind: ModelVersionKind
  releaseName: string | null
  description: string | null
}

export interface ModelPatch {
  createdAt: string
  xml: string
}

export interface ModelVersion extends ModelVersionInfo {
  data: JsonObject
  taskEditSnapshot: TaskEditDocument | null
}

export interface CreateModelVersion {
  baseVersionId: ApiId | null
  taskEditVersionId?: ApiId | null
  baseReleaseId?: ApiId | null
  workspaceLanguages?: WorkspaceLanguageReference[]
  taskVersion?: TaskVersionReference | null
  data: JsonObject
  patches?: ModelPatch[]
  kind?: ModelVersionKind
  releaseName?: string | null
  description?: string | null
}
