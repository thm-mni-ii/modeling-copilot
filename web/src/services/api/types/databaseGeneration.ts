import type { ApiId, ModelVersionReference } from './common'
import type { Evaluation, EvaluationStep } from './evaluation'

export interface DatabaseGeneration { id: ApiId; submission: ModelVersionReference; startedAt: string; state: Evaluation['state'] | 'waiting'; reusedFrom?: string | null; steps: EvaluationStep[] }

export const COLUMN_TYPES = ['varchar', 'char', 'integer', 'decimal', 'boolean', 'date', 'time', 'datetime'] as const
export type ColumnType = typeof COLUMN_TYPES[number]
/** `name` is the derived name and identifies the column or table; `newName` is the name in the database. */
export interface ReviewedColumn { name: string; newName: string; type: ColumnType; length: number | null; precision: number | null; scale: number | null; nullable: boolean; key: boolean; check: boolean }
export interface ReviewedTable { name: string; newName: string; columns: ReviewedColumn[] }
export interface ColumnDraft extends ReviewedColumn { label: string; elementId: string; typeSource: 'diagram' | 'reference' | 'technical' | 'suggested' }
export interface TableDraft extends ReviewedTable { label: string; elementId: string; columns: ColumnDraft[] }
export interface ColumnSuggestion { table: string; column: string; type: ColumnType; length?: number | null; check: boolean }

/** Values are text as PostgreSQL writes them, null for no value. */
export interface DatabaseResult { columns: string[]; rows: (string | null)[][]; rowCount: number | null; truncated: boolean; command: string | null }
/** A table as it is in the database now; `type` is one of COLUMN_TYPES or a PostgreSQL type of an own table. */
export interface DatabaseColumn { name: string; type: string; length: number | null; precision: number | null; scale: number | null; nullable: boolean; hasDefault: boolean }
export type DatabaseColumnType = Pick<DatabaseColumn, 'name' | 'type' | 'length' | 'precision' | 'scale'>
/** `rowCount` is null when a statement such as CREATE TABLE has no rows. */
export interface DatabaseLogEntry { id: ApiId; at: string; source: 'ui' | 'sql' | 'log' | 'model' | 'reset' | 'generated'; sql: string; error: string | null; rowCount: number | null }
export interface DatabaseForeignKey { columns: string[]; references: { table: string; columns: string[] } }
export interface DatabaseTable { name: string; view: boolean; columns: DatabaseColumn[]; primaryKey: string[]; uniques: string[][]; foreignKeys: DatabaseForeignKey[] }
/** Without `model` the local model writes the rows. */
export interface TestDataRequest { wishes: string; rows: number; task: string; model: string | null }
export interface TestDataModels { models: string[]; message: string | null }
/** Rejected rows are kept: a realistic row that does not fit says something about the model. */
export interface TestDataRun { id: ApiId; startedAt: string; finishedAt: string | null; state: 'running' | 'succeeded' | 'failed'; request: TestDataRequest; model: string | null; message: string | null; inserted: Record<string, number>; rejected: { table: string; values: Record<string, string | number | boolean | null>; error: string }[] }

/** `id` stays the same in both stages, so a suspicion of the structure can be followed into the data. */
export interface DesignFinding {
  id: string; test: 'store_two_things' | 'split_field' | 'add_value' | 'change_fact' | 'store_alone' | 'delete_one'; origin: 'structure' | 'data'
  status: 'suspected' | 'confirmed' | 'not_observed'; table: string; columns: string[]; elementIds: string[]; observation: string; situation: string
  evidence: { message: string; rows: Record<string, string | null>[]; rejected: number[] } | null
  /** Names rule and method; hide it from people who are to find the weakness themselves. */
  basis: { kind: 'normal_form' | 'database' | 'heuristic'; violates: string; reason: string; method: string } | null
}
export interface NormalFormViolation { id: string; form: '1NF' | '2NF' | '3NF' | 'BCNF'; determinant: string[]; dependents: string[]; elementIds: string[]; reason: string; method: string; rows: Record<string, string | null>[] }
/** For the same audience as `basis`. */
export interface NormalForm {
  table: string; highest: 'none' | NormalFormViolation['form'] | null; candidateKeys: string[][]; undecided: number; violations: NormalFormViolation[]
  dependencies: { determinant: string[]; dependents: string[]; origin: 'schema' | 'rows' }[]
}
export type DesignRejection = TestDataRun['rejected'][number] & { cause: 'duplicate' | 'missing' | 'reference' | 'format' | 'other'; findingId: string | null; followsFrom: number | null }
export interface DesignCheck { id: ApiId; stage: 'structure' | 'data'; startedAt: string; rowCount: number; findings: DesignFinding[]; rejections: DesignRejection[]; normalForms: NormalForm[] }

/** One round of the guided test. `outcome` only exists after the prediction has been carried out. */
export interface UserTest {
  id: ApiId; generationId: ApiId; startedAt: string; round: number; state: 'waiting' | 'running' | 'succeeded' | 'failed'
  phase: 'structure' | 'preparing' | 'predict' | 'try' | 'explain' | 'revise' | 'clear' | 'failed'
  stage: 'structure' | 'data' | 'check' | 'task' | null; message: string | null
  data: { model: string; rowCount: number } | null
  retest: { status: 'solved' | 'open' | 'unclear'; event: string; statement: string } | null
  notObserved: number | null
  /** `wordedBy` is null for the plain texts of the case. */
  task: { table: string; kind: 'insert' | 'update' | 'delete' | 'search' | 'full'; situation: string; question: string; wordedBy: string | null; entry: string | null; fields: { label: string; value: string; means: string | null }[] } | null
  prediction: { expectation: 'works' | 'fails' | 'unsure'; text: string } | null
  outcome: { occurred: boolean; statement: string; answer: string | null; rowCount: number | null; reflection: string; table: string; columns: string[]; rows: Record<string, string | null>[]; elementIds: string[] } | null
  explanation: string | null
}

/** The parts of relational-schema/v1 that are displayed. */
export interface RelationalColumn { name: string; type: string; length?: number | null; precision?: number | null; scale?: number | null; nullable: boolean; technical: boolean; elementId: string }
export interface RelationalTable { name: string; label: string; elementId: string; columns: RelationalColumn[]; primaryKey: string[]; foreignKeys: (DatabaseForeignKey & { elementId: string })[]; uniques: string[][] }
export interface RelationalSchema { tables: RelationalTable[]; notTransferred: { elementId: string; label: string; code: string; reason: string }[]; notes: { code: string; elementIds: string[]; message: string }[] }
